"""User-confirmation, naming and output-path gates."""
from __future__ import annotations

from .common import FONT_HELP_TEXT, FRONT_LABEL_TOKENS, IMAGE_EXTS, MESSAGE_TITLES, OPTIONAL_CONFIRMATION_TOPICS, POSTSCRIPT_RE, Path, PlanError, SUMMARY_TITLES, USER_CONFIRMATION_TOPICS, WORKDIR_MARKER_NAME, XHTML_LANG, _CTRL, _user_reply, empty_confirmations, hashlib, json, re, resolve_against, unicodedata

def is_front_label(label, path):
    lab = (label or "").strip().lower()
    if lab:
        for tok in FRONT_LABEL_TOKENS:
            if tok in lab:
                return True
    stem = Path(path).stem.lower()
    for tok in ("copyright", "titlepage", "title-page", "credits", "toc", "nav", "cover"):
        if stem == tok or stem.startswith(tok + "_") or stem.startswith(tok + "-"):
            return True
    return False

def is_postscript_label(label):
    return bool(POSTSCRIPT_RE.match((label or "").strip()))

def _front_title_key(value):
    """Normalize a short page title for summary / colophon recognition."""
    s = re.sub(r"\s+", "", str(value or "")).lower()
    return s.strip("【】[]「」『』《》〈〉()（）:：-—_·•")

def front_doc_role(label, blocks):
    """Return 'summary' or 'message' for a source preface page, by its actual wording.

    File names are unreliable, so the TOC label and the first few non-image
    blocks (usually the page heading) are checked.  A whole chapter whose
    first paragraph merely mentions one of these words is not matched.
    """
    seen = []
    if label:
        seen.append(label)
    for b in blocks:
        if b.get("kind") != "image":
            seen.append(b.get("text", ""))
        if len(seen) >= 4:
            break
    for raw in seen:
        key = _front_title_key(raw)
        if key in SUMMARY_TITLES:
            return "summary"
        if key in MESSAGE_TITLES:
            return "message"
    return None

def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def write_workdir_marker(workdir):
    """Mark a directory created by inspect-*, so cleanup can never target arbitrary folders."""
    write_json(Path(workdir) / WORKDIR_MARKER_NAME,
               {"format": "epub-maker-workdir", "version": 1, "plan": "plan.json"})

def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _with_font_help(lines):
    """Put the user-provided font and embedding guidance below each font reminder."""
    result = []
    for line in lines:
        result.append(line)
        if line.startswith("6. 所有字体由用户提供") or line.startswith("- **字体**："):
            result.append("   " + FONT_HELP_TEXT)
    return result

def record_user_confirmations(plan_path, topics, user_said):
    """Record the user's verbatim reply for the topics that reply actually covered."""
    plan_path = Path(plan_path).resolve()
    reply = _user_reply(user_said)
    allowed_topics = set(USER_CONFIRMATION_TOPICS) | set(OPTIONAL_CONFIRMATION_TOPICS)
    unknown = [topic for topic in topics if topic not in allowed_topics]
    if unknown or not topics:
        raise PlanError("confirmation topics must be one or more of: "
                        + ", ".join(allowed_topics))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    records = plan.setdefault("confirmations", empty_confirmations())
    if not isinstance(records, dict):
        raise PlanError("plan.confirmations must be an object")
    for topic in topics:
        records[topic] = {"user_said": reply}
    write_json(plan_path, plan)
    print("USER CONFIRMATION RECORDED: " + ", ".join(topics))


def record_directory_choice(plan_path, page, include, user_said):
    """Record the per-page answer for an auxiliary page absent from the source TOC."""
    if page not in ("postscript", "ebook"):
        raise PlanError("directory choice must be postscript or ebook")
    reply = _user_reply(user_said)
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan.setdefault("directory_choices", {})[page] = {
        "include": bool(include), "user_said": reply}
    write_json(plan_path, plan)
    print("DIRECTORY CHOICE RECORDED: %s -> %s" % (page, "include" if include else "exclude"))

def record_separator_style(plan_path, class_name, user_said):
    """Record the single separator style chosen by the user for this book."""
    reply = _user_reply(user_said)
    if class_name not in ("biaoti1", "biaoti2", "none"):
        raise PlanError("separator style must be biaoti1, biaoti2 or none")
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    records = plan.setdefault("confirmations", empty_confirmations())
    if not isinstance(records, dict):
        raise PlanError("plan.confirmations must be an object")
    records["separator_style"] = {"user_said": reply}
    plan["separator_style"] = {"class": class_name, "user_said": reply}
    write_json(plan_path, plan)
    print("SEPARATOR STYLE RECORDED: " + class_name)

def _strip_wrapping_brackets(value):
    s = str(value or "").strip()
    for left, right in (("[", "]"), ("【", "】")):
        if s.startswith(left) and s.endswith(right) and left not in s[1:-1] and right not in s[1:-1]:
            s = s[1:-1].strip()
    return s

def _filename_part(value, field):
    s = _CTRL.sub("", str(value or "")).strip()
    s = re.sub(r'[<>:"/\\|?*]', "_", s)
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = s.strip().rstrip(". ")
    if not s:
        raise PlanError("naming.%s is empty after removing characters not allowed in filenames" % field)
    return s

_CUSTOM_DIVIDER_XHTML_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.xhtml")
_RESERVED_DIVIDER_FILES = {"cover.xhtml", "title.xhtml", "message.xhtml", "summary.xhtml",
                           "contents.xhtml", "Postscript.xhtml", "Ebook.xhtml"}


def _check_divider_names(d, slot, total):
    """Validate confirmed custom names for a non-chapter-start divider."""
    image_name = d.get("image_name")
    file_name = d.get("file")
    if not isinstance(image_name, str) or not image_name or Path(image_name).name != image_name or "/" in image_name or "\\" in image_name:
        raise PlanError("divider needs a plain image_name (no folders): %r" % (image_name,))
    if any(ord(c) < 32 for c in image_name) or ".." in image_name or not image_name.lower().endswith(tuple(e.lower() for e in IMAGE_EXTS)):
        raise PlanError("divider image_name must keep a supported image extension and be a safe basename: %r" % image_name)
    if (not isinstance(file_name, str) or not _CUSTOM_DIVIDER_XHTML_RE.fullmatch(file_name)
            or ".." in file_name or file_name in _RESERVED_DIVIDER_FILES
            or re.fullmatch(r"(?:illus\d+|Section\d+|Divider\d+|contents-illus\d*)\.xhtml", file_name)):
        raise PlanError("divider needs a safe, non-reserved .xhtml basename for --xhtml-name: %r" % (file_name,))
    record = d.get("naming_confirmation")
    if (not isinstance(record, dict) or not str(record.get("user_said") or "").strip()
            or record.get("image_name") != image_name or record.get("file") != file_name
            or record.get("before_section") != slot):
        raise PlanError(
            "divider at index needs user-confirmed placement, image_name and xhtml name. Ask the user "
            "where to put this non-chapter-start divider (before_section), what image filename it should have, "
            "and what its XHTML filename should be; then run: confirm-divider <plan> <index> "
            "--before-section N --image-name NAME --xhtml-name NAME.xhtml --user-said \"<actual reply>\". "
            "For a non-chapter-start divider at before_section %d the names must not be guessed." % slot)
    return {"before_section": slot, "image_name": image_name, "file": file_name}


def validate_divider_naming(plan):
    """Each non-chapter-start divider must carry a recorded custom naming decision."""
    ds = plan.get("dividers") or []
    if not isinstance(ds, list):
        raise PlanError("dividers must be a list")
    total = sum(1 for s in (plan.get("sections") or []) if isinstance(s, dict) and not s.get("omit"))
    seen_files, seen_images = set(), set()
    for i, d in enumerate(ds):
        if not isinstance(d, dict):
            raise PlanError("dividers[%d] must be an object" % i)
        starts = d.get("starts_chapter", False)
        if starts is True:
            continue
        slot = d.get("before_section")
        if isinstance(slot, bool) or not isinstance(slot, int) or not 0 <= slot <= total:
            raise PlanError("dividers[%d].before_section must be an integer in 0..%d" % (i, total))
        names = _check_divider_names(d, slot, total)
        if names["file"] in seen_files:
            raise PlanError("divider XHTML filenames must be unique: %s" % names["file"])
        if names["image_name"].lower() in seen_images:
            raise PlanError("divider image filenames must be unique: %s" % names["image_name"])
        seen_files.add(names["file"])
        seen_images.add(names["image_name"].lower())
    return True


def record_divider_naming(plan_path, index, image_name, xhtml_name, before_section, user_said):
    reply = _user_reply(user_said)
    p = Path(plan_path)
    plan = json.loads(p.read_text(encoding="utf-8"))
    ds = plan.get("dividers") or []
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(ds):
        raise PlanError("divider index is out of range")
    d = ds[index]
    if not isinstance(d, dict):
        raise PlanError("dividers[%d] must be an object" % index)
    if d.get("starts_chapter", False) is True:
        raise PlanError("chapter-start divider keeps automatic DividerNNN naming; only non-chapter-start dividers need confirm-divider")
    total = sum(1 for s in (plan.get("sections") or []) if isinstance(s, dict) and not s.get("omit"))
    if before_section is None:
        before_section = d.get("before_section")
    if isinstance(before_section, bool) or not isinstance(before_section, int) or not 0 <= before_section <= total:
        raise PlanError("--before-section must be an integer in 0..%d" % total)
    d["before_section"] = before_section
    d["image_name"] = image_name
    d["file"] = xhtml_name
    d["naming_confirmation"] = {"before_section": before_section, "image_name": image_name,
                                "file": xhtml_name, "user_said": reply}
    _check_divider_names(d, before_section, total)
    p.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("DIVIDER CONFIRMED #%d: before_section=%d image=%s xhtml=%s" % (
        index, before_section, image_name, xhtml_name))
    return True

def format_volume(value):
    """Return the padded Arabic / canonical Roman volume marker."""
    raw = unicodedata.normalize("NFKC", str(value or "").strip())
    if re.fullmatch(r"\d{1,4}", raw):
        n = int(raw)
        return "%02d" % n if n < 100 else str(n)
    if re.fullmatch(r"[IVXLCDM]+", raw, re.I):
        return raw.upper()
    raise PlanError("naming.volume must be digits or a Roman numeral, e.g. 03 or IV")


def _title_with_volume(naming, title, volume):
    """Join title and volume; after sentence punctuation no extra space is inserted."""
    if not volume:
        return title
    compact = naming.get("compact_volume")
    if compact is None:
        compact = title.endswith(("！", "!", "？", "?", "。", "」", "』", "）", ")"))
    return title + volume if compact else title + " " + volume

def compose_epub_filename(naming):
    """Compose the confirmed naming pattern and append the -DSH制作 suffix."""
    if not isinstance(naming, dict):
        raise PlanError("naming must be an object")
    missing = [k for k in ("author", "title", "volume", "edition", "script")
               if naming.get(k) is None or not str(naming.get(k)).strip()]
    if missing:
        raise PlanError("naming is missing: " + ", ".join(missing))
    if not isinstance(naming.get("self_made"), bool) or not isinstance(naming.get("bonus"), bool):
        raise PlanError("naming.self_made and naming.bonus must be booleans")
    edition = str(naming["edition"]).strip()
    script = str(naming["script"]).strip()
    if edition not in ("日翻", "台版"):
        raise PlanError("naming.edition must be 日翻 or 台版")
    if script not in ("简", "繁"):
        raise PlanError("naming.script must be 简 or 繁")
    volume = format_volume(naming["volume"])
    label_raw = str(naming.get("label") or "").strip()
    self_made = naming["self_made"]
    if not self_made and label_raw:
        raise PlanError("naming.label must be empty when self_made is false")
    author = _filename_part(_strip_wrapping_brackets(naming["author"]), "author")
    title = _filename_part(naming["title"], "title")
    subtitle = str(naming.get("subtitle") or "").strip()
    subtitle = " " + _filename_part(subtitle, "subtitle") if subtitle else ""
    # A title ending in punctuation places the volume directly after it
    # (for example "大騷動！13"); compact_volume can override either way.
    title_volume = _title_with_volume(naming, title, volume)
    bonus = "[追加特典]" if naming["bonus"] else ""
    # v12: 文件名固定为 [作者] 大标题 序号 小标题 [自制] [简/繁] (版源) [追加特典] -DSH制作.epub。
    # label 仍保留在命名记录里供参考，但不再拼在版源后（旧技能会生成 "(台版~天使)"）。
    if self_made:
        result = "[%s] %s%s [自制] [%s] (%s) %s" % (author, title_volume, subtitle, script, edition, bonus)
    else:
        result = "[%s] %s%s [%s] (%s) %s" % (author, title_volume, subtitle, script, edition, bonus)
    return re.sub(r" +", " ", result).strip() + " -DSH制作.epub"

def propose_naming(title, creators):
    """Prefill naming fields for the agent to confirm with the user."""
    author = _strip_wrapping_brackets(creators[0]) if creators else ""
    clean_title = re.sub(r"\s+", " ", str(title or "")).strip()
    volume = ""
    m = re.search(r"(?:\s+|[-_—–]\s*)(?:第\s*)?([0-9０-９]{1,3})\s*(?:卷|册|冊|集)?\s*$", clean_title)
    if m:
        volume = unicodedata.normalize("NFKC", m.group(1)).zfill(2)
        clean_title = clean_title[:m.start()].rstrip(" -_—–")
    return {"author": author, "title": clean_title, "volume": volume,
            "edition": "", "script": "", "self_made": False, "label": "", "bonus": False}

def display_title_from_naming(naming):
    """The one book title shared by dc:title, NCX docTitle and the filename."""
    title = str((naming or {}).get("title") or "").strip()
    volume_raw = str((naming or {}).get("volume") or "").strip()
    volume = format_volume(volume_raw) if volume_raw else ""
    subtitle = str((naming or {}).get("subtitle") or "").strip()
    return " ".join(x for x in (_title_with_volume(naming or {}, title, volume), subtitle) if x)


def display_title_unpadded(naming):
    """Title-page text: volume is 1, 2, 3 (no leading zero)."""
    title = str((naming or {}).get("title") or "").strip()
    raw = unicodedata.normalize("NFKC", str((naming or {}).get("volume") or "").strip())
    volume = str(int(raw)) if re.fullmatch(r"\d{1,4}", raw) else raw.upper()
    subtitle = str((naming or {}).get("subtitle") or "").strip()
    return " ".join(x for x in (_title_with_volume(naming or {}, title, volume), subtitle) if x)

def sync_metadata_from_naming(plan):
    """Keep OPF title/creator and the template metadata aligned with naming."""
    naming = plan.get("naming") or {}
    md = plan.setdefault("metadata", {})
    if naming.get("title"):
        md["title"] = display_title_from_naming(naming)
    if naming.get("author"):
        md["creator"] = naming["author"]
        md["creators"] = [naming["author"]]
    md["language"] = "zh-TW" if naming.get("script") == "繁" else XHTML_LANG
    # Source metadata for the actual book outranks template carrier defaults.
    # Only fill missing fields; never replace confirmed subjects or rights.
    if not md.get("subjects"):
        md["subjects"] = ["轻小说"]
    if not md.get("rights"):
        md["rights"] = "制作者：DSH"
    return md

def validate_naming(plan):
    naming = plan.get("naming")
    compose_epub_filename(naming)
    ebook_present = plan.get("ebook") not in (None, "omit")
    if naming["bonus"] != ebook_present:
        raise PlanError("naming.bonus must be %s because the Ebook page is %s"
                        % (str(ebook_present).lower(), "present" if ebook_present else "absent"))
    return naming

def set_output_name(plan_path, output_dir=None, user_said=None):
    """Preview the filename, or record the user's reply for a path already previewed.

    Showing a newly composed path and confirming it cannot happen in one call:
    the user must see FILENAME/OUTPUT before replying.
    """
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if output_dir and user_said is not None:
        raise PlanError("preview the filename first: run name --dir without --user-said, "
                        "show FILENAME/OUTPUT to the user, stop and wait for their reply; "
                        "then run name --user-said \"<their actual reply>\" without --dir")
    if user_said is not None:
        reply = _user_reply(user_said)
        if not plan.get("output") or not plan.get("output_dir"):
            raise PlanError("no filename preview exists: run name --dir first, "
                            "show FILENAME/OUTPUT to the user, wait for their reply, "
                            "then run name --user-said \"<their actual reply>\"")
    validate_naming(plan)
    sync_metadata_from_naming(plan)
    # With no --dir, suggest the invocation directory's Dists folder.  This
    # remains an unconfirmed suggestion: only the explicit --user-said call
    # below sets output_confirmed.
    chosen_dir = output_dir or plan.get("output_dir")
    if not chosen_dir and user_said is None:
        chosen_dir = str((Path.cwd() / "Dists").resolve())
    if not chosen_dir:
        raise PlanError("no output directory: pass --dir <directory chosen by the user>")
    if output_dir:
        out_dir = Path(output_dir).expanduser().resolve()
    else:
        out_dir = Path(resolve_against(chosen_dir, plan_path.parent)).resolve()
    if out_dir.exists() and not out_dir.is_dir():
        raise PlanError("output_dir exists but is not a directory: %s" % out_dir)
    name = compose_epub_filename(plan["naming"])
    out_path = (out_dir / name).resolve()
    if user_said is not None:
        if Path(resolve_against(plan["output"], plan_path.parent)).resolve() != out_path:
            plan["output_confirmed"] = False
            plan.pop("output_confirmation", None)
            write_json(plan_path, plan)
            raise PlanError("the filename changed since the preview; "
                            "run name --dir to show the new path and wait for a new user confirmation")
        plan["output_dir"] = str(out_dir)
        plan["output"] = str(out_path)
        plan["output_confirmed"] = True
        plan["output_confirmation"] = {"user_said": reply, "output": str(out_path), "filename": name}
        write_json(plan_path, plan)
        print("FILENAME: " + name)
        print("OUTPUT: " + plan["output"])
        print("OUTPUT CONFIRMED: yes (user reply recorded)")
        return plan
    plan["output_dir"] = str(out_dir)
    plan["output"] = str(out_path.resolve())
    plan["output_confirmed"] = False
    plan.pop("output_confirmation", None)
    write_json(plan_path, plan)
    print("FILENAME: " + name)
    print("OUTPUT: " + plan["output"])
    print("OUTPUT CONFIRMED: no -- show FILENAME and OUTPUT to the user, STOP and wait for their reply; "
          "then run name plan.json --user-said \"<their actual reply>\"")
    return plan
