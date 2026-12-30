"""Command-line parser and dispatch."""
from __future__ import annotations

from .common import OPTIONAL_CONFIRMATION_TOPICS, Path, PlanError, USER_CONFIRMATION_TOPICS, argparse, default_workdir, sys
from .confirm import record_directory_choice, record_divider_naming, record_separator_style, record_user_confirmations, set_output_name
from .inspect import inspect_epub, inspect_loose
from .build import build_from_plan
from .verify import verify_from_plan
from .cleanup import cleanup_workdir

def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] in ("use-template", "template-title", "template-font", "template-css", "template-conflict"):
        from .template import main as template_main
        return template_main(raw_argv)
    ap = argparse.ArgumentParser(
        description="epub-maker helper (Python stdlib only)",
        epilog="template commands: use-template, template-title, template-font, template-css, template-conflict (see SKILL.md; pass --help after use-template works)",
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

    p = sub.add_parser("confirm-separator", help="record the ONE book separator style chosen by the user")
    p.add_argument("plan")
    p.add_argument("style", choices=["biaoti1", "biaoti2", "none"])
    p.add_argument("--user-said", required=True, metavar="REPLY")

    p = sub.add_parser("toc-page", help="record whether an auxiliary page absent from the source TOC enters the generated TOC")
    p.add_argument("plan")
    p.add_argument("page", choices=["postscript", "ebook"])
    p.add_argument("choice", choices=["include", "exclude"])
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

    args = ap.parse_args(argv)
    if args.cmd == "inspect-epub":
        args.out = args.out or str(default_workdir("epub", Path(args.source).stem))
        inspect_epub(args.source, args.out)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and show the picture previews inline in the current conversation, then ask the user "
              "to confirm pages/images/extras/naming/publisher and any applicable optional topics. "
              "Do NOT edit plan.json, run name --user-said, or build "
              "until the user replies." % (Path(args.out) / "report.md"))
    elif args.cmd == "inspect-loose":
        args.out = args.out or str(default_workdir("epub", args.title))
        inspect_loose(args.title, args.author, args.text, args.images, args.fonts, args.out, summary=args.summary)
        print("INSPECT OK. STOP BEFORE EDITING: read %s and inspect the candidates inline in the current conversation, then ask the user "
              "to confirm pages/images/extras/naming/publisher and any applicable optional topics. "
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
    elif args.cmd == "confirm-separator":
        try:
            record_separator_style(args.plan, args.style, args.user_said)
        except PlanError as e:
            print("SEPARATOR CONFIRM ERROR: " + str(e), file=sys.stderr)
            return 2
    elif args.cmd == "toc-page":
        try:
            record_directory_choice(args.plan, args.page, args.choice == "include", args.user_said)
        except PlanError as e:
            print("TOC CHOICE ERROR: " + str(e), file=sys.stderr)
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
    return 0
