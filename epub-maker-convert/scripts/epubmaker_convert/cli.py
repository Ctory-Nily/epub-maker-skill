"""Command-line interface for epub-maker-convert."""
from __future__ import annotations

from .common import ConvertError, Iterable, Path, SAMPLE_LIMIT, _same_path, argparse, json, sys
from .convert import convert_epub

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
