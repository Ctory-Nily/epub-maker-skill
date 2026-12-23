#!/usr/bin/env python3
"""Convert simplified/traditional Chinese text in an EPUB without rewriting its layout.

Uses OpenCC for the character conversion. The input EPUB is opened read-only; a
 converted copy is written only when --out is supplied. Markup, CSS and images
 are carried over byte-for-byte except for changed human-facing text in
 XHTML/NCX/OPF/SVG entries. An actual conversion requires the user's original
 fonts (--fonts-dir); embedded fonts are then subset with pyftsubset to the
 characters used by the converted book.
"""
from __future__ import annotations

import argparse
import codecs
import copy
import hashlib
import html
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

TOOL_NAME = "epub-maker-convert"
REPORT_SCHEMA = 1
OPENCC_DISTRIBUTION = "opencc-python-reimplemented"
KNOWN_CONFIGS = (
    "s2t", "s2tw", "s2twp", "s2hk",
    "t2s", "tw2s", "tw2sp", "hk2s",
    "t2tw", "t2hk",
)
MARKUP_SUFFIXES = frozenset({".xhtml", ".html", ".htm", ".xht", ".ncx", ".opf", ".svg"})
FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".woff", ".woff2"})
SKIP_TAGS = frozenset({"script", "style"})
VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
TRANSLATABLE_ATTRS = frozenset({"alt", "title", "aria-label", "placeholder"})
MAX_SAMPLES_PER_FILE = 3
MAX_SAMPLE_CHARS = 120
SAMPLE_LIMIT = 5


class ConvertError(Exception):
    """A user-facing conversion error."""


# XML comments, PIs, declarations and normal tags. XML requires attributes to
# escape '>' so a plain [^>]* body is safe for well-formed EPUB markup.
_TOKEN_RE = re.compile(
    r"<!--.*?-->|<\?.*?\?>|<!\[CDATA\[.*?\]\]>|<![^>]*>|</?[A-Za-z_][^>]*>",
    re.DOTALL,
)
_TAG_NAME_RE = re.compile(r"^<\s*(/?)\s*([^\s/>]+)")
_ATTR_RE = re.compile(
    r"(?P<lead>\s+)(?P<name>[A-Za-z_][\w:.-]*)(?P<eq>\s*=\s*)(?P<q>[\"'])(?P<value>.*?)(?P=q)",
    re.DOTALL,
)


def _local_name(name: str) -> str:
    return name.rsplit(":", 1)[-1].lower()


def _clean_sample(value: str) -> str:
    value = " ".join(value.split())
    if len(value) > MAX_SAMPLE_CHARS:
        return value[: MAX_SAMPLE_CHARS - 1] + "…"
    return value


def _record_change(stats: dict, kind: str, before: str, after: str) -> None:
    if len(stats["samples"]) >= MAX_SAMPLES_PER_FILE:
        return
    before = _clean_sample(before)
    after = _clean_sample(after)
    if before == after or not before:
        return
    stats["samples"].append({"kind": kind, "before": before, "after": after})


def _convert_text(raw: str, convert: Callable[[str], str], stats: dict,
                  characters: set[str] | None = None) -> str:
    if not raw or raw.isspace():
        return raw
    decoded = html.unescape(raw)
    converted = convert(decoded)
    if characters is not None:
        characters.update(ch for ch in converted if not ch.isspace())
    if converted == decoded:
        return raw
    stats["text_nodes_converted"] += 1
    _record_change(stats, "text", decoded, converted)
    return html.escape(converted, quote=False)


def _convert_attrs(token: str, convert: Callable[[str], str], stats: dict,
                   characters: set[str] | None = None) -> str:
    def repl(match: re.Match[str]) -> str:
        if _local_name(match.group("name")) not in TRANSLATABLE_ATTRS:
            return match.group(0)
        raw_value = match.group("value")
        decoded = html.unescape(raw_value)
        converted = convert(decoded)
        if characters is not None:
            characters.update(ch for ch in converted if not ch.isspace())
        if converted == decoded:
            return match.group(0)
        stats["attributes_converted"] += 1
        _record_change(stats, "attribute", decoded, converted)
        escaped = html.escape(converted, quote=True)
        return (
            f"{match.group('lead')}{match.group('name')}{match.group('eq')}"
            f"{match.group('q')}{escaped}{match.group('q')}"
        )

    return _ATTR_RE.sub(repl, token)


def convert_markup(markup: str, convert: Callable[[str], str], entry_name: str,
                   characters: set[str] | None = None) -> tuple[str, dict]:
    """Convert human-facing text in XML markup while keeping every other byte intact."""
    stats = {
        "path": entry_name,
        "text_nodes_converted": 0,
        "attributes_converted": 0,
        "samples": [],
    }
    stack: list[str] = []
    out: list[str] = []
    pos = 0
    for match in _TOKEN_RE.finditer(markup):
        before = markup[pos : match.start()]
        if before and not any(name in SKIP_TAGS for name in stack):
            out.append(_convert_text(before, convert, stats, characters))
        else:
            out.append(before)
        token = match.group(0)
        pos = match.end()

        if token.startswith(("<!--", "<?", "<![CDATA[", "<!")):
            out.append(token)
            continue

        tag_match = _TAG_NAME_RE.match(token)
        if not tag_match:
            out.append(token)
            continue
        closing = bool(tag_match.group(1))
        name = _local_name(tag_match.group(2))

        if closing:
            out.append(token)
            for index in range(len(stack) - 1, -1, -1):
                if stack[index] == name:
                    del stack[index:]
                    break
            continue

        if not any(item in SKIP_TAGS for item in stack):
            token = _convert_attrs(token, convert, stats, characters)
        out.append(token)
        if not token.endswith("/>") and name not in VOID_TAGS:
            stack.append(name)

    tail = markup[pos:]
    if tail and not any(name in SKIP_TAGS for name in stack):
        out.append(_convert_text(tail, convert, stats, characters))
    else:
        out.append(tail)
    return "".join(out), stats


def _decode_markup(raw: bytes, entry_name: str) -> tuple[str, str, bytes]:
    """Return decoded text, encoding name and any original BOM."""
    try:
        if raw.startswith(codecs.BOM_UTF8):
            return raw[len(codecs.BOM_UTF8):].decode("utf-8"), "utf-8", codecs.BOM_UTF8
        if raw.startswith(codecs.BOM_UTF16_LE):
            return raw[2:].decode("utf-16-le"), "utf-16-le", raw[:2]
        if raw.startswith(codecs.BOM_UTF16_BE):
            return raw[2:].decode("utf-16-be"), "utf-16-be", raw[:2]
        declaration = re.match(
            rb'^\s*<\?xml[^>]*\bencoding\s*=\s*["\']([^"\']+)["\']', raw, re.IGNORECASE
        )
        encoding = declaration.group(1).decode("ascii") if declaration else "utf-8"
        if encoding.lower() == "utf-16":
            # No BOM: let Python detect endianness and record a portable encoder name.
            text = raw.decode("utf-16")
            return text, "utf-16", b""
        return raw.decode(encoding), encoding, b""
    except (UnicodeDecodeError, LookupError, ValueError) as exc:
        raise ConvertError(f"cannot decode {entry_name} as XML text: {exc}") from exc


def _encode_markup(text: str, encoding: str, bom: bytes) -> bytes:
    return bom + text.encode(encoding)


def _opencc_version() -> str:
    try:
        return importlib.metadata.version(OPENCC_DISTRIBUTION)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _make_converter(config: str) -> Callable[[str], str]:
    try:
        from opencc import OpenCC
    except ImportError as exc:
        raise ConvertError(
            "OpenCC is not installed. Run: "
            "python -m pip install opencc-python-reimplemented"
        ) from exc
    try:
        return OpenCC(config).convert
    except Exception as exc:
        available = ", ".join(KNOWN_CONFIGS)
        raise ConvertError(
            f"unknown OpenCC config {config!r}: {exc}; common configs: {available}"
        ) from exc


def _same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _validate_paths(input_path: Path, output_path: Path | None) -> None:
    if not input_path.is_file():
        raise ConvertError(f"input EPUB not found: {input_path}")
    if output_path is not None:
        if _same_path(input_path, output_path):
            raise ConvertError("output path is the same as the input; choose a separate output path")
        if output_path.exists():
            raise ConvertError(
                f"output already exists: {output_path}; choose a new path (existing files are never overwritten)"
            )


def _original_font_for(fonts_dir: Path, entry_name: str) -> Path:
    """Find the user-supplied original font matching an embedded font entry."""
    relative = Path(*PurePosixPath(entry_name).parts)
    by_path = fonts_dir / relative
    if by_path.is_file():
        return by_path
    by_name = sorted(p for p in fonts_dir.rglob(relative.name) if p.is_file())
    if len(by_name) == 1:
        return by_name[0]
    if not by_name:
        raise ConvertError(
            f"missing original font {relative.name!r} for {entry_name}; ask the user "
            f"for the original font (or a font covering the text) and put it in "
            f"--fonts-dir {fonts_dir}"
        )
    raise ConvertError(
        f"multiple original fonts named {relative.name!r} in {fonts_dir}; "
        "keep only the intended original in that directory"
    )


def _subset_font(original: Path, text: str, destination: Path, entry_name: str) -> bytes:
    """Subset one user-supplied font to the book's actual converted characters."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError as exc:
        raise ConvertError(
            "fontTools/pyftsubset is not installed. Run: python -m pip install fonttools"
        ) from exc
    try:
        font = TTFont(str(original), fontNumber=0, lazy=True)
        cmap = font.getBestCmap() or {}
        font.close()
    except Exception as exc:
        raise ConvertError(
            f"could not read original font {original} for {entry_name}: {exc}"
        ) from exc
    missing = sorted({ch for ch in text if not ch.isspace() and ord(ch) not in cmap})
    if missing:
        raise ConvertError(
            f"original font {original} lacks {len(missing)} converted character(s): "
            f"{''.join(missing[:40])}; ask the user for a complete original font covering "
            "the converted text, then rebuild the destination"
        )
    try:
        result = subprocess.run(
            [sys.executable, "-m", "fontTools.subset", str(original),
             "--text=" + text, "--output-file=" + str(destination)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except OSError as exc:
        raise ConvertError(f"could not run pyftsubset for {original}: {exc}") from exc
    if result.returncode != 0 or not destination.is_file():
        detail = (result.stderr or result.stdout or "").strip()
        raise ConvertError(
            f"pyftsubset failed for {original} ({entry_name}): {detail or 'no error output'}"
        )
    data = destination.read_bytes()
    if not data:
        raise ConvertError(f"pyftsubset produced an empty font for {original}")
    return data


def _write_epub(source: zipfile.ZipFile, output_path: Path, replacements: dict[int, bytes]) -> None:
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConvertError(f"cannot create output directory for {output_path}: {exc}") from exc
    temp_path = output_path.with_name(
        f".{output_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    )
    try:
        with zipfile.ZipFile(temp_path, "x") as target:
            target.comment = source.comment
            for index, info in enumerate(source.infolist()):
                data = replacements.get(index)
                if data is None:
                    data = source.read(info)
                target.writestr(copy.copy(info), data)
        os.replace(temp_path, output_path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def convert_epub(input_path: Path, config: str, output_path: Path | None = None,
                 fonts_dir: Path | None = None, subset_fonts: bool = False) -> dict:
    """Analyze an EPUB and, if output_path is given, write a converted copy."""
    _validate_paths(input_path, output_path)
    if output_path is not None:
        if fonts_dir is None:
            raise ConvertError(
                "conversion needs the user's original fonts: pass --fonts-dir <directory>. "
                "Ask the user to provide the original font files, then run the conversion again."
            )
        if not fonts_dir.is_dir():
            raise ConvertError(f"original fonts directory not found: {fonts_dir}")
    convert = _make_converter(config)

    if not zipfile.is_zipfile(input_path):
        raise ConvertError(f"not a valid EPUB/ZIP file: {input_path}")

    report = {
        "tool": TOOL_NAME,
        "schema": REPORT_SCHEMA,
        "opencc_version": _opencc_version(),
        "config": config,
        "mode": "convert" if output_path is not None else "preview",
        "input": str(input_path.resolve()),
        "output": str(output_path.resolve()) if output_path is not None else None,
        "markup_files_scanned": 0,
        "changed_files": 0,
        "text_nodes_converted": 0,
        "attributes_converted": 0,
        "files": [],
        "fonts_dir": str(fonts_dir.resolve()) if fonts_dir is not None else None,
        "fonts": [],
        "font_mode": "subset" if subset_fonts else "full",
        "fonts_embedded": 0,
        "fonts_subsetted": 0,
        "warnings": [],
    }
    replacements: dict[int, bytes] = {}
    fonts_dir = fonts_dir.resolve() if fonts_dir is not None else None
    used_characters: set[str] = set()
    font_entries: list[tuple[int, str]] = []

    try:
        with zipfile.ZipFile(input_path, "r") as source:
            infos = source.infolist()
            names = [info.filename for info in infos]
            if not names or names[0] != "mimetype":
                raise ConvertError("not a valid EPUB: missing mimetype entry as the first ZIP member")
            try:
                mimetype = source.read(names[0])
            except (KeyError, zipfile.BadZipFile) as exc:
                raise ConvertError(f"cannot read EPUB mimetype: {exc}") from exc
            if mimetype != b"application/epub+zip":
                raise ConvertError("not a valid EPUB: mimetype must be application/epub+zip")

            for index, info in enumerate(infos):
                if info.is_dir():
                    continue
                suffix = PurePosixPath(info.filename).suffix.lower()
                if suffix in FONT_SUFFIXES:
                    font_entries.append((index, info.filename))
                    continue
                if suffix not in MARKUP_SUFFIXES:
                    continue
                report["markup_files_scanned"] += 1
                try:
                    raw = source.read(info)
                except zipfile.BadZipFile as exc:
                    raise ConvertError(f"cannot read ZIP entry {info.filename}: {exc}") from exc
                text, encoding, bom = _decode_markup(raw, info.filename)
                converted, stats = convert_markup(text, convert, info.filename, used_characters)
                report["text_nodes_converted"] += stats["text_nodes_converted"]
                report["attributes_converted"] += stats["attributes_converted"]
                if stats["text_nodes_converted"] or stats["attributes_converted"]:
                    report["files"].append(stats)
                    replacements[index] = _encode_markup(converted, encoding, bom)

            report["changed_files"] = len(report["files"])
            if report["changed_files"] == 0:
                report["warnings"].append("No text changed for this OpenCC config.")
            if output_path is not None and not font_entries:
                report["warnings"].append(
                    "No embedded fonts were found in the EPUB; the supplied fonts directory was not used."
                )

            if output_path is not None:
                if font_entries:
                    subset_text = "".join(sorted(used_characters))
                    try:
                        output_path.parent.mkdir(parents=True, exist_ok=True)
                    except OSError as exc:
                        raise ConvertError(
                            f"cannot create output directory for {output_path}: {exc}"
                        ) from exc
                    tmp_path = output_path.parent / (
                        f".{output_path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.fonts"
                    )
                    try:
                        tmp_path.mkdir()
                        for index, name in font_entries:
                            original = _original_font_for(fonts_dir, name)
                            try:
                                original_data = original.read_bytes()
                            except OSError as exc:
                                raise ConvertError(
                                    f"could not read original font {original} for {name}: {exc}"
                                ) from exc
                            if not original_data:
                                raise ConvertError(f"original font is empty: {original}")
                            entry = {
                                "path": name,
                                "original": str(original),
                                "original_bytes": len(original_data),
                                "characters": len(used_characters),
                            }
                            if subset_fonts:
                                destination = tmp_path / f"font-{len(report['fonts'])}{original.suffix}"
                                embedded = _subset_font(original, subset_text, destination, name)
                                entry.update({
                                    "subset_bytes": len(embedded),
                                    "embedded_bytes": len(embedded),
                                })
                                report["fonts_subsetted"] += 1
                            else:
                                embedded = original_data
                                entry.update({
                                    "embedded_bytes": len(embedded),
                                    "embedded_sha256": hashlib.sha256(embedded).hexdigest(),
                                })
                                report["fonts_embedded"] += 1
                            replacements[index] = embedded
                            report["fonts"].append(entry)
                    except OSError as exc:
                        raise ConvertError(
                            f"cannot subset fonts for {output_path}: {exc}"
                        ) from exc
                    finally:
                        shutil.rmtree(tmp_path, ignore_errors=True)
                try:
                    _write_epub(source, output_path, replacements)
                except ConvertError:
                    raise
                except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                    raise ConvertError(f"could not write output EPUB {output_path}: {exc}") from exc
    except ConvertError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise ConvertError(f"could not read input EPUB {input_path}: {exc}") from exc

    return report


def _print_report(report: dict, stream=sys.stdout) -> None:
    status = "CONVERTED" if report["mode"] == "convert" else "PREVIEW"
    print(f"{status} OpenCC[{report['config']}]: {report['input']}", file=stream)
    if report["output"]:
        print(f"output: {report['output']}", file=stream)
    print(
        f"files scanned: {report['markup_files_scanned']} | changed files: {report['changed_files']} | "
        f"text nodes: {report['text_nodes_converted']} | attributes: {report['attributes_converted']}",
        file=stream,
    )
    if report["fonts"]:
        print(
            f"fonts subsetted: {report['fonts_subsetted']}; full embedded: {report['fonts_embedded']}",
            file=stream,
        )
        for font in report["fonts"]:
            print(
                f"- {font['path']}: {font['original_bytes']} -> {font['embedded_bytes']} bytes, "
                f"{font['characters']} used characters (source: {font['original']})",
                file=stream,
            )
    for item in report["files"]:
        print(
            f"- {item['path']}: text={item['text_nodes_converted']}, "
            f"attributes={item['attributes_converted']}",
            file=stream,
        )
    samples = [sample for item in report["files"] for sample in item["samples"]]
    if samples:
        print("樣本 / samples:", file=stream)
        for sample in samples[:SAMPLE_LIMIT]:
            print(f"  [{sample['kind']}] {sample['before']}  =>  {sample['after']}", file=stream)
    for warning in report["warnings"]:
        print(f"warning: {warning}", file=stream)
    if report["mode"] == "preview":
        print("PREVIEW only — no EPUB written. 沒有寫入成品；要輸出請加 --out <新檔.epub>。", file=stream)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epub_convert.py",
        description=(
            "Convert simplified/traditional Chinese text in an EPUB with OpenCC. "
            "Without --out this is a preview; the source file is always read-only."
        ),
    )
    parser.add_argument("input", help="path to the source EPUB (never modified)")
    parser.add_argument(
        "--config", "-c", required=True,
        help="OpenCC config: s2t (简→繁), t2s (繁→简), s2tw, s2twp, s2hk, tw2s, tw2sp, hk2s, t2tw, t2hk",
    )
    parser.add_argument("--out", "-o", metavar="EPUB", help="write converted copy here; must be a new file")
    parser.add_argument(
        "--fonts-dir", metavar="DIR",
        help="directory containing the user's original font files; required with --out. "
             "The complete user-supplied font is embedded unchanged by default.",
    )
    parser.add_argument(
        "--subset-fonts", action="store_true",
        help="explicit opt-in: subset embedded fonts to converted characters with pyftsubset",
    )
    parser.add_argument("--report", metavar="JSON", help="optional path for a JSON report")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
    args = build_parser().parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.out) if args.out else None
    report_path = Path(args.report) if args.report else None
    try:
        if report_path is not None:
            if _same_path(report_path, input_path) or (output_path is not None and _same_path(report_path, output_path)):
                raise ConvertError("report path must be different from the input and output EPUB paths")
        report = convert_epub(input_path, args.config, output_path,
                              Path(args.fonts_dir) if args.fonts_dir else None,
                              subset_fonts=args.subset_fonts)
        _print_report(report)
        if report_path is not None:
            try:
                report_path.parent.mkdir(parents=True, exist_ok=True)
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                raise ConvertError(f"could not write report {report_path}: {exc}") from exc
        return 0
    except ConvertError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
