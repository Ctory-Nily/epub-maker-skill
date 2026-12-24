"""Original font requirements, validation and opt-in subsetting."""
from __future__ import annotations

from .common import ConvertError, Path, PurePosixPath, subprocess, sys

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
