#!/usr/bin/env python3
"""Add user-confirmed spans around Japanese text in selected EPUB pages.

Standard library only. Boundaries are proposals; never treat them as an
automatic language classifier. `approve` records the user's actual reply for
the exact reviewed proposal before `apply` is allowed to write a new EPUB.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
import datetime as _dt
from dataclasses import dataclass
from pathlib import Path

KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff65-\uff9f]")
HAN_RE = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]+$")
ALLOWED = re.compile(r"(?:^|/)Text/(?:Section\d+|Postscript)\.xhtml$")
ALLOWED_JAPANESE = ALLOWED
DATA_ROOT_NAME = "_epub-maker-data"

def default_workdir(hint=""):
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", str(hint or "task")).strip("._")[:48] or "task"
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    return Path.cwd() / DATA_ROOT_NAME / "jp-span" / (stamp + "-" + slug)
CLASS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
TOKEN_RE = re.compile(r"<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<![^>]*>|</?[^>]+>", re.S)
TERMINATORS = set("。！？!?\n")
STOP_PUNCT = set("，,；;：:")
CLOSING = set("」』）】》”’")
SKIP_TAGS = {"head", "script", "style"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class SpanError(ValueError):
    pass


def user_reply(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise SpanError("--user-said must contain the user's actual reply")
    return text


def check_class(cls: str) -> str:
    if not cls or not CLASS_RE.fullmatch(cls):
        raise SpanError("--class must be a class name confirmed by the user (letters, digits, _ or -)")
    return cls


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Node:
    index: int
    start: int
    end: int
    text: str
    in_body: bool
    skipped: bool
    in_target: bool


def tag_info(token: str):
    if token.startswith("</"):
        m = re.match(r"</\s*([\w:.-]+)", token)
        return ("close", m.group(1).lower() if m else "", set(), False)
    if token.startswith("<![CDATA["):
        return ("cdata", "", set(), False)
    m = re.match(r"<\s*([\w:.-]+)", token)
    if not m:
        return ("other", "", set(), False)
    name = m.group(1).lower()
    closing = bool(re.search(r"/\s*>$", token))
    cm = re.search(r"\bclass\s*=\s*([\"'])(.*?)\1", token, re.S)
    classes = set((cm.group(2) if cm else "").split())
    return ("open", name, classes, closing)


def iter_nodes(raw: str):
    """Yield raw-offset text nodes with a simple XHTML element stack."""
    stack: list[tuple[str, set[str]]] = []
    pos = 0
    node_index = 0
    for tok in TOKEN_RE.finditer(raw):
        if tok.start() > pos:
            text = raw[pos:tok.start()]
            in_body = any(n == "body" for n, _ in stack)
            skipped = any(n in SKIP_TAGS for n, _ in stack)
            yield Node(node_index, pos, tok.start(), text, in_body, skipped, False)
            node_index += 1
        token = tok.group(0)
        kind, name, classes, selfclose = tag_info(token)
        if kind == "open":
            in_target = any(cls in c for _, c in stack for cls in c)  # stack has sets below
            # store classes for target-class checks at yield time instead
            if not selfclose and name not in VOID and not token.rstrip().endswith("/>"):
                stack.append((name, classes))
        elif kind == "close":
            for j in range(len(stack) - 1, -1, -1):
                if stack[j][0] == name:
                    del stack[j:]
                    break
        pos = tok.end()
    if pos < len(raw):
        stack_now = list(stack)
        yield Node(node_index, pos, len(raw), raw[pos:], any(n == "body" for n, _ in stack_now),
                   any(n in SKIP_TAGS for n, _ in stack_now), False)


def iter_nodes_target(raw: str, cls: str):
    """Same walk as iter_nodes, marking nodes inside an existing target class."""
    stack: list[tuple[str, set[str]]] = []
    pos = 0
    node_index = 0
    for tok in TOKEN_RE.finditer(raw):
        if tok.start() > pos:
            text = raw[pos:tok.start()]
            in_body = any(n == "body" for n, _ in stack)
            skipped = any(n in SKIP_TAGS for n, _ in stack)
            in_target = any(cls in classes for _, classes in stack)
            yield Node(node_index, pos, tok.start(), text, in_body, skipped, in_target)
            node_index += 1
        token = tok.group(0)
        kind, name, classes, selfclose = tag_info(token)
        if kind == "open":
            if not selfclose and name not in VOID and not token.rstrip().endswith("/>"):
                stack.append((name, classes))
        elif kind == "close":
            for j in range(len(stack) - 1, -1, -1):
                if stack[j][0] == name:
                    del stack[j:]
                    break
        pos = tok.end()
    if pos < len(raw):
        yield Node(node_index, pos, len(raw), raw[pos:], any(n == "body" for n, _ in stack),
                   any(n in SKIP_TAGS for n, _ in stack), any(cls in classes for _, classes in stack))


def suggest_spans(text: str):
    """Conservative proposals matching the documented examples.

    Only creates proposals; scan/review is mandatory before any write. Spans
    never alter text. Title-adjacent short Han prefixes are kept; long mixed
    prefixes, digits/Latin prefixes and Chinese commas stop the proposal.
    Users can adjust proposals in proposal.json and must re-approve.
    """
    spans = []
    for m in re.finditer(r"[^。！？!?\n：:；;]+[。！？!?]?", text):
        s, e = m.start(), m.end()
        if e > s and text[e - 1] in TERMINATORS:
            e -= 1
        kt = KANA_RE.search(text, s, e)
        if not kt:
            continue
        k = kt.start()
        work_start = s
        while work_start < k and text[work_start].isspace():
            work_start += 1
        prefix = text[work_start:k]
        if HAN_RE.fullmatch(prefix) and len(prefix) <= 2:
            start = work_start
        else:
            start = k
        j = start
        while j < e:
            ch = text[j]
            if ch in STOP_PUNCT:
                break
            if ch in CLOSING and not (j + 1 < e and KANA_RE.match(text[j + 1])):
                break
            j += 1
        if j > start:
            spans.append((start, j))
    return spans


def read_epub(path: Path):
    if not path.is_file():
        raise SpanError("input EPUB not found: %s" % path)
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise SpanError("not a ZIP/EPUB: %s (%s)" % (path, exc))
    with z:
        names = z.namelist()
        if "mimetype" not in names or not any(n.endswith("content.opf") for n in names):
            raise SpanError("missing mimetype or content.opf: not an EPUB")
        docs = [n for n in names if ALLOWED.search(n)]
        if not docs:
            raise SpanError("no OEBPS/Text/Section*.xhtml or Postscript.xhtml found")
        data = {n: z.read(n) for n in names}
        infos = z.infolist()
    return infos, data, docs


def add_spans(raw: str, spans, cls: str) -> str:
    for start, end in sorted(spans, reverse=True):
        if not (0 <= start < end <= len(raw)):
            raise SpanError("invalid span offsets %s:%s" % (start, end))
        raw = raw[:start] + '<span class="%s">' % cls + raw[start:end] + "</span>" + raw[end:]
    return raw


def scan_doc(raw: str, cls: str):
    out = []
    for n in iter_nodes_target(raw, cls):
        if not n.in_body or n.skipped or n.in_target:
            continue
        for s, e in suggest_spans(n.text):
            out.append({"node": n.index, "start": s, "end": e, "text": n.text[s:e]})
    return out


def write_json(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SpanError("cannot read %s: %s" % (path, exc))


def render_review(proposal):
    lines = [
        "# 日语 span 修改提案（尚未应用）", "",
        "- 源 EPUB：`%s`" % proposal["source"],
        "- 目标 class：`%s`（用户确认的 class）" % proposal["class_name"],
        "- 处理范围：仅 `OEBPS/Text/Section*.xhtml`、`OEBPS/Text/Postscript.xhtml` 的正文可见文本",
        "- 待确认修改数：%d" % sum(len(x["spans"]) for x in proposal["documents"]), "",
        "> 这是修改前的完整对照。应用前请用户确认这些范围与 class；有建议时先修改提案再重新确认。", ""]
    for d in proposal["documents"]:
        lines += ["## `%s`" % d["path"], ""]
        if not d["spans"]:
            lines += ["（未建议修改）", ""]
            continue
        nodes = {n["node"]: n["text"] for n in d["nodes"]}
        grouped = {}
        for item in d["spans"]:
            grouped.setdefault(item["node"], []).append((item["start"], item["end"]))
        for i, (ni, spans) in enumerate(sorted(grouped.items()), 1):
            before = nodes[ni]
            after = add_spans(before, spans, proposal["class_name"])
            lines += ["### 提案 %d（文本节点 %d）" % (i, ni), "", "```html", before, "```", "",
                      "改为：", "", "```html", after, "```", ""]
    lines += ["## 无法自动判断、需问用户的情况", "",
              "- 仅汉字的日文、中文中单独借用的假名、无法确定中日边界的片段：脚本不会静默决定；如发现请人工列入提案并重新确认。",
              "- `Ebook.xhtml`、封面、title、message、summary、contents、CSS、图片、字体不处理。", ""]
    return "\n".join(lines)


def scan(args):
    cls = check_class(args.cls)
    src = Path(args.epub).resolve()
    wd = Path(args.work or default_workdir(src.stem)).resolve()
    wd.mkdir(parents=True, exist_ok=True)
    infos, data, docs = read_epub(src)
    documents = []
    for name in docs:
        raw = data[name].decode("utf-8")
        flat_spans = scan_doc(raw, cls)
        used = {s["node"] for s in flat_spans}
        nodes = [{"node": n.index, "text": n.text}
                 for n in iter_nodes_target(raw, cls)
                 if n.index in used and n.in_body and not n.skipped and not n.in_target]
        documents.append({"path": name, "nodes": nodes, "spans": flat_spans})
    proposal = {"version": 1, "source": str(src), "class_name": cls, "documents": documents,
                "rules": "Only Text/Section*.xhtml and Text/Postscript.xhtml. Insert spans only; user must approve."
                }
    write_json(wd / "proposal.json", proposal)
    (wd / "review.md").write_text(render_review(proposal), encoding="utf-8")
    count = sum(len(d["spans"]) for d in documents)
    print("SCAN OK. %d proposed spans across %d pages." % (sum(len(d["spans"]) for d in documents), len(documents)))
    print("REVIEW:", wd / "review.md")
    print("STOP: send the proposed before/after changes and class to the user. Do NOT run approve/apply until the user actually replies.")
    print("After review, `approve %s --user-said \"<user reply>\"` then `apply %s --out <new.epub>`." % (wd, wd))


def proposal_hash(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def approve(args):
    reply = user_reply(args.user_said)
    wd = Path(args.work).resolve()
    pp = wd / "proposal.json"
    if not pp.is_file():
        raise SpanError("proposal.json missing; run scan first")
    prop = load_json(pp)
    if not CLASS_RE.fullmatch(prop.get("class_name", "")):
        raise SpanError("proposal class_name invalid")
    write_json(wd / "approval.json", {"user_said": reply, "proposal_sha256": proposal_hash(pp),
                                       "class_name": prop["class_name"]})
    print("USER CONFIRMATION RECORDED for proposal", pp)
    print("USER SAID:", reply)


def normalized(prop):
    if not isinstance(prop, dict):
        raise SpanError("proposal is not an object")
    cls = check_class(prop.get("class_name", ""))
    docs = prop.get("documents")
    if not isinstance(docs, list):
        raise SpanError("proposal.documents must be a list")
    source = Path(prop.get("source", "")).resolve()
    infos, data, allowed_docs = read_epub(source)
    allowed = set(allowed_docs)
    grouped = {}
    all_node_map = {}
    for d in docs:
        name = d.get("path", "")
        if name not in allowed:
            raise SpanError("proposal path outside allowed scope: %s" % name)
        raw = data[name].decode("utf-8")
        node_map = {n.index: n for n in iter_nodes_target(raw, cls) if n.in_body and not n.skipped}
        spans_by_node = {}
        for sp in d.get("spans", []):
            try:
                ni = int(sp["node"]); s = int(sp["start"]); e = int(sp["end"])
            except (KeyError, TypeError, ValueError):
                raise SpanError("invalid proposal offsets")
            if ni not in node_map:
                raise SpanError("node %s not in %s" % (ni, name))
            nd = node_map[ni]
            if nd.in_target:
                raise SpanError("refusing nested span: %s node %d already inside target class" % (name, ni))
            if not (0 <= s < e <= len(nd.text)):
                raise SpanError("invalid offsets for %s node %d" % (name, ni))
            if not KANA_RE.search(nd.text[s:e]):
                raise SpanError("span without kana at %s node %d %s:%s" % (name, ni, s, e))
            spans_by_node.setdefault(ni, []).append((s, e))
        cleaned = {}
        for ni, arr in spans_by_node.items():
            for s, e in sorted(arr):
                pass
            ordered = sorted(arr)
            for a, b in zip(ordered, ordered[1:]):
                if a[1] > b[0]:
                    raise SpanError("overlapping spans in %s node %d" % (name, ni))
            cleaned[ni] = ordered
        if cleaned:
            grouped[name] = cleaned
        all_node_map[name] = node_map
    return infos, data, grouped, cls, source


def make_output(source, infos, data, grouped, cls):
    """Return dict filename->new bytes with only span insertions."""
    out = {}
    for name, spans_by_node in grouped.items():
        raw = data[name].decode("utf-8")
        original_nodes = {n.index: n for n in iter_nodes_target(raw, cls) if n.in_body and not n.skipped}
        # Insert from highest raw offset first so earlier offsets remain valid
        # even though inserting span tags creates new text nodes.
        for ni in sorted(spans_by_node, key=lambda i: original_nodes[i].start, reverse=True):
            nd = original_nodes[ni]
            raw = raw[:nd.start] + add_spans(nd.text, spans_by_node[ni], cls) + raw[nd.end:]
        out[name] = raw.encode("utf-8")
    return out


def apply(args):
    wd = Path(args.work).resolve()
    pp = wd / "proposal.json"
    ap = wd / "approval.json"
    if not ap.is_file():
        raise SpanError("approval.json missing: show review.md to the user and wait for their real reply; then run approve --user-said")
    approval = load_json(ap)
    if approval.get("proposal_sha256") != proposal_hash(pp):
        raise SpanError("proposal changed after approval: show the updated review to the user and get confirmation again")
    prop = load_json(pp)
    infos, data, grouped, cls, source = normalized(prop)
    out = Path(args.out).resolve()
    if out == source:
        raise SpanError("output must not overwrite the source EPUB")
    if out.exists() and not args.force:
        raise SpanError("output exists (pass --force to replace it): %s" % out)
    out.parent.mkdir(parents=True, exist_ok=True)
    replacement = make_output(source, infos, data, grouped, cls)
    tmp = out.with_name(out.name + ".tmp-jp-span")
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(tmp, "w") as dst:
        for info in infos:
            payload = replacement.get(info.filename, data[info.filename])
            dst.writestr(info, payload)
    tmp.replace(out)
    write_json(wd / "applied.json", {"source": str(source), "output": str(out), "class_name": cls,
                                      "proposal_sha256": approval["proposal_sha256"], "user_said": approval["user_said"]})
    counts = sum(len(v) for sn in grouped.values() for v in sn.values())
    print("APPLIED: %d spans in %d pages -> %s" % (counts, len(grouped), out))
    print("NOW run verify %s" % wd)


def verify(args):
    wd = Path(args.work).resolve()
    prop = load_json(wd / "proposal.json")
    app = load_json(wd / "applied.json")
    approval = load_json(wd / "approval.json")
    if approval.get("proposal_sha256") != proposal_hash(wd / "proposal.json"):
        raise SpanError("proposal changed after approval")
    infos, data, grouped, cls, source = normalized(prop)
    out = Path(app["output"])
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        if names != [i.filename for i in infos]:
            raise SpanError("zip member order/names changed")
        if z.namelist()[0] != "mimetype" or z.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
            raise SpanError("EPUB mimetype entry changed")
    # Rebuild expected bytes from original using the approved operations and compare precisely.
    rep = make_output(source, infos, data, grouped, cls)
    with zipfile.ZipFile(out) as z:
        for info in infos:
            actual = z.read(info.filename)
            expected = rep.get(info.filename, data[info.filename])
            if actual != expected:
                raise SpanError("changed content does not match approved insertion: %s" % info.filename)
            if info.filename not in rep and actual != data[info.filename]:
                raise SpanError("non-target or non-proposed file changed: %s" % info.filename)
    # No suggested span remains inside newly added class descendants; re-scan should add none.
    with zipfile.ZipFile(out) as z:
        for name in z.namelist():
            if ALLOWED.search(name) and scan_doc(z.read(name).decode("utf-8"), cls):
                raise SpanError("idempotence failed: more candidate spans remain in %s" % name)
    counts = sum(len(v) for sn in grouped.values() for v in sn.values())
    print("VERIFY: PASS — %d inserted spans; all text from original preserved byte-for-byte outside those tags" % counts)
    print("OUTPUT:", out)


def make_parser():
    p = argparse.ArgumentParser(description="Add user-confirmed spans around Japanese text in Section*.xhtml and Postscript.xhtml")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scan")
    s.add_argument("epub")
    s.add_argument("--work", default=None, help="work directory (default: <cwd>/_epub-maker-data/jp-span/<task>)")
    s.add_argument("--class", dest="cls", required=True)
    s.set_defaults(func=scan)
    a = sub.add_parser("approve")
    a.add_argument("work")
    a.add_argument("--user-said", required=True)
    a.set_defaults(func=approve)
    ap = sub.add_parser("apply")
    ap.add_argument("work")
    ap.add_argument("--out", required=True)
    ap.add_argument("--force", action="store_true")
    ap.set_defaults(func=apply)
    v = sub.add_parser("verify")
    v.add_argument("work")
    v.set_defaults(func=verify)
    return p


def main(argv=None):
    parser = make_parser()
    ns = parser.parse_args(argv)
    try:
        ns.func(ns)
        return 0
    except SpanError as exc:
        print("JP-SPAN ERROR:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
