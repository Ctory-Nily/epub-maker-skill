"""XHTML/OPF/NCX/SVG text-node conversion with byte-preserving markup."""
from __future__ import annotations

from .common import Callable, ConvertError, SKIP_TAGS, TRANSLATABLE_ATTRS, VOID_TAGS, _ATTR_RE, _TAG_NAME_RE, _TOKEN_RE, _local_name, _record_change, codecs, html, re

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
