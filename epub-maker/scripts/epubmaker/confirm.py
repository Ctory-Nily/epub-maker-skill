"""User-confirmation, naming and output-path gates."""
from __future__ import annotations

from .common import FONT_HELP_TEXT, FRONT_LABEL_TOKENS, MESSAGE_TITLES, OPTIONAL_CONFIRMATION_TOPICS, POSTSCRIPT_RE, Path, PlanError, SUMMARY_TITLES, USER_CONFIRMATION_TOPICS, WORKDIR_MARKER_NAME, XHTML_LANG, _CTRL, _user_reply, empty_confirmations, hashlib, json, re, resolve_against, unicodedata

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
    """Put the two user-provided font lookup hints right below each font reminder."""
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
    if "japanese" in topics:
        raise PlanError("use the dedicated japanese command to record the answer and any source path: "
                        "japanese <plan> --user-said \"<the user's actual reply>\" "
                        "(add --path <Japanese EPUB> only if the user gave one); "
                        "the generic confirm cannot record the Japanese-original decision")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    records = plan.setdefault("confirmations", empty_confirmations())
    if not isinstance(records, dict):
        raise PlanError("plan.confirmations must be an object")
    for topic in topics:
        records[topic] = {"user_said": reply}
    write_json(plan_path, plan)
    print("USER CONFIRMATION RECORDED: " + ", ".join(topics))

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
    volume_raw = unicodedata.normalize("NFKC", str(naming["volume"]).strip())
    if not re.fullmatch(r"\d{1,4}", volume_raw):
        raise PlanError("naming.volume must be digits, e.g. 03")
    volume = "%02d" % int(volume_raw) if int(volume_raw) < 100 else str(int(volume_raw))
    label_raw = str(naming.get("label") or "").strip()
    self_made = naming["self_made"]
    if not self_made and label_raw:
        raise PlanError("naming.label must be empty when self_made is false")
    author = _filename_part(_strip_wrapping_brackets(naming["author"]), "author")
    title = _filename_part(naming["title"], "title")
    bonus = "[追加特典]" if naming["bonus"] else ""
    if self_made:
        if label_raw:
            label = _filename_part(label_raw, "label")
            result = "[%s] %s %s [自制] [%s] (%s~%s) %s" % (author, title, volume, script, edition, label, bonus)
        else:
            # The user may ask for the [自制] mark without a source label.
            result = "[%s] %s %s [自制] [%s] (%s) %s" % (author, title, volume, script, edition, bonus)
    else:
        result = "[%s] %s %s [%s] (%s) %s" % (author, title, volume, script, edition, bonus)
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
    volume = str((naming or {}).get("volume") or "").strip()
    return " ".join(x for x in (title, volume) if x)

def sync_metadata_from_naming(plan):
    """Keep OPF title/creator and the template metadata aligned with naming."""
    naming = plan.get("naming") or {}
    md = plan.setdefault("metadata", {})
    if naming.get("title"):
        md["title"] = display_title_from_naming(naming)
    if naming.get("author"):
        md["creator"] = naming["author"]
        md["creators"] = [naming["author"]]
    md["language"] = XHTML_LANG
    md["subjects"] = ["轻小说"]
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
    chosen_dir = output_dir or plan.get("output_dir")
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
