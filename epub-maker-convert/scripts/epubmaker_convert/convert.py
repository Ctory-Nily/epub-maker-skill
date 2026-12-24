"""EPUB archive conversion and report data."""
from __future__ import annotations

from .common import Callable, ConvertError, FONT_SUFFIXES, KNOWN_CONFIGS, MARKUP_SUFFIXES, OPENCC_DISTRIBUTION, Path, PurePosixPath, REPORT_SCHEMA, TOOL_NAME, _validate_paths, copy, hashlib, importlib, os, shutil, uuid, zipfile
from .markup import _decode_markup, _encode_markup, convert_markup
from .fonts import _original_font_for, _subset_font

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
