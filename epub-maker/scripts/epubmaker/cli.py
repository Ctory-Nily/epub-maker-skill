"""Command-line parser and dispatch."""
from __future__ import annotations

from .common import OPTIONAL_CONFIRMATION_TOPICS, Path, PlanError, USER_CONFIRMATION_TOPICS, argparse, default_workdir, sys
from .confirm import record_divider_naming, record_user_confirmations, set_output_name
from .japanese import configure_japanese, confirm_style_edits, inspect_japanese, propose_style_edits
from .inspect import inspect_epub, inspect_loose
from .build import build_from_plan
from .verify import verify_from_plan
from .cleanup import cleanup_workdir

def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] in ("use-template", "template-title", "template-font", "template-css"):
        from .template import main as template_main
        return template_main(raw_argv)
    ap = argparse.ArgumentParser(
        description="epub-maker helper (Python stdlib only)",
        epilog="template commands: use-template, template-title, template-font, template-css (see SKILL.md; pass --help after use-template works)",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("inspect-epub", help="inspect a Chinese source EPUB -> plan.json + report.md")
    p.add_argument("source")
    p.add_argument("--out", default=None, help="working directory (default: <cwd>/_epub-maker-data/epub/<task>)")

    p = sub.add_parser("inspect-loose", help="inspect loose title/author/txt/images -> plan.json")
    p.add_argument("--title", required=True)
    p.add_argument("--author", default="")
    p.add_argument("--text", nargs="+", required=True)
    p.add_argument("--images", default="")
    p.add_argument("--fonts", default="")
    p.add_argument("--summary", default=None, help="optional summary text (otherwise blank skeleton)")
    p.add_argument("--out", default=None, help="working directory (default: <cwd>/_epub-maker-data/epub/<task>)")

    p = sub.add_parser("confirm", help="record the user's actual reply for the topics it covers")
    p.add_argument("plan")
    p.add_argument("topics", nargs="+",
                   choices=list(USER_CONFIRMATION_TOPICS) + list(OPTIONAL_CONFIRMATION_TOPICS))
    p.add_argument("--user-said", required=True, metavar="REPLY",
                   help="the user's actual reply (not your question or a guess)")

    p = sub.add_parser("name", help="preview the filename, then record the user's reply for it")
    p.add_argument("plan")
    p.add_argument("--dir", dest="output_dir", default=None,
                   help="output directory chosen by the user")
    p.add_argument("--user-said", default=None, metavar="REPLY",
                   help="the user's actual reply after seeing the FILENAME/OUTPUT preview; "
                        "use alone, without --dir")

    p = sub.add_parser("confirm-divider", help="record user-confirmed placement, image name and XHTML name for a non-chapter-start divider")
    p.add_argument("plan")
    p.add_argument("index", type=int, help="0-based index of the entry in plan.dividers")
    p.add_argument("--before-section", type=int, default=None, help="confirmed position: 0=body start, N=after last section")
    p.add_argument("--image-name", required=True, help="confirmed output image basename, e.g. map.jpg")
    p.add_argument("--xhtml-name", required=True, help="confirmed output XHTML basename, e.g. Map.xhtml")
    p.add_argument("--user-said", required=True, metavar="REPLY")

    p = sub.add_parser("build", help="build the templated EPUB from a confirmed plan.json")
    p.add_argument("plan")
    p.add_argument("--subset-fonts", action="store_true",
                   help="explicit opt-in: remove unused glyphs from output fonts (requires fontTools); "
                        "the default embeds the user's complete font files unchanged")

    p = sub.add_parser("verify", help="verify output against plan.json")
    p.add_argument("plan")

    p = sub.add_parser("cleanup", help="after a passing verify and user consent, delete the marked work directory")
    p.add_argument("plan")
    p.add_argument("--dry-run", action="store_true", help="only show what would be deleted")
    p.add_argument("--user-said", default=None, metavar="REPLY",
                   help="the user's actual reply agreeing to delete this specific work directory")

    p = sub.add_parser("japanese", help="record whether the user has a Japanese original and its path, if given")
    p.add_argument("plan")
    p.add_argument("--path", default=None, help="Japanese original EPUB path given by the user; omit if none")
    p.add_argument("--user-said", required=True, metavar="REPLY",
                   help="the user's actual answer about having a Japanese original")

    p = sub.add_parser("inspect-japanese", help="scan only the Japanese body and report linebreak/bold/sup/uppercase evidence")
    p.add_argument("plan")

    p = sub.add_parser("style-edits", help="propose pending style-only edits to Chinese paragraphs")
    p.add_argument("plan")
    p.add_argument("edits_file")

    p = sub.add_parser("confirm-style", help="record the user's actual reply for proposed style edits")
    p.add_argument("plan")
    p.add_argument("edit_ids", nargs="+", metavar="EDIT_ID", help="E001 E002 ... or all pending edits")
    p.add_argument("--decision", choices=("approve", "reject"), required=True)
    p.add_argument("--user-said", required=True, metavar="REPLY")

    args = ap.parse_args(argv)
    if args.cmd == "inspect-epub":
        args.out = args.out or str(default_workdir("epub", Path(args.source).stem))
        inspect_epub(args.source, args.out)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and open the picture previews, then ask the user "
              "to confirm pages/images/extras/naming, and ask whether the user has a Japanese original "
              "(record the actual reply with the japanese command; --path only if they give one). "
              "Do NOT edit plan.json, run name --user-said, or build "
              "until the user replies." % (Path(args.out) / "report.md"))
    elif args.cmd == "inspect-loose":
        args.out = args.out or str(default_workdir("epub", args.title))
        inspect_loose(args.title, args.author, args.text, args.images, args.fonts, args.out, summary=args.summary)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and inspect the candidates, then ask the user "
              "to confirm pages/images/extras/naming, and ask whether the user has a Japanese original "
              "(record the actual reply with the japanese command; --path only if they give one). "
              "Do NOT edit plan.json, run name --user-said, or build "
              "until the user replies." % (Path(args.out) / "report.md"))
    elif args.cmd == "confirm":
        try:
            record_user_confirmations(args.plan, args.topics, args.user_said)
        except PlanError as e:
            print("CONFIRM ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "name":
        try:
            set_output_name(args.plan, output_dir=args.output_dir, user_said=args.user_said)
        except PlanError as e:
            print("NAME ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "confirm-divider":
        try:
            record_divider_naming(args.plan, args.index, args.image_name, args.xhtml_name,
                                  args.before_section, args.user_said)
        except PlanError as e:
            print("DIVIDER CONFIRM ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "build":
        try:
            build_from_plan(args.plan, subset_fonts=args.subset_fonts)
        except PlanError as e:
            print("BUILD REFUSED: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "verify":
        return verify_from_plan(args.plan)
    elif args.cmd == "cleanup":
        try:
            cleanup_workdir(args.plan, user_said=args.user_said, dry_run=args.dry_run)
        except PlanError as e:
            print("CLEANUP REFUSED: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "japanese":
        try:
            configure_japanese(args.plan, source=args.path, user_said=args.user_said)
        except PlanError as e:
            print("JAPANESE ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "inspect-japanese":
        try:
            inspect_japanese(args.plan)
        except PlanError as e:
            print("JAPANESE INSPECT ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "style-edits":
        try:
            propose_style_edits(args.plan, args.edits_file)
        except (PlanError, FileNotFoundError, ValueError) as e:
            print("STYLE EDITS ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "confirm-style":
        try:
            confirm_style_edits(args.plan, args.edit_ids, args.decision, args.user_said)
        except PlanError as e:
            print("CONFIRM STYLE ERROR: " + str(e), file=sys.stderr)
            return 2
    return 0
