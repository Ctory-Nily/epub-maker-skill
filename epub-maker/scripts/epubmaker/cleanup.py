"""Guarded cleanup of a verified work directory."""
from __future__ import annotations

from .common import Path, PlanError, VERIFY_REPORT_NAME, WORKDIR_MARKER_NAME, _user_reply, json, resolve_against, shutil
from .confirm import _sha256_file

def cleanup_workdir(plan_path, user_said=None, dry_run=False):
    """Remove only a verified epub-maker working directory after explicit user consent."""
    plan_path = Path(plan_path).resolve()
    workdir = plan_path.parent.resolve()
    marker_path = workdir / WORKDIR_MARKER_NAME
    if not marker_path.is_file():
        raise PlanError("refusing cleanup: %s is not a work directory created by inspect-* "
                        "(missing %s)" % (workdir, WORKDIR_MARKER_NAME))
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PlanError("refusing cleanup: invalid work-directory marker: %s" % e)
    if (marker.get("format") != "epub-maker-workdir" or marker.get("version") != 1
            or marker.get("plan") != plan_path.name):
        raise PlanError("refusing cleanup: work-directory marker does not match this plan")

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    out_path = Path(resolve_against(plan["output"], workdir)).resolve()
    try:
        out_path.relative_to(workdir)
        output_inside = True
    except ValueError:
        output_inside = False
    if output_inside:
        raise PlanError("refusing cleanup: the output EPUB is inside the work directory; "
                        "cleanup never deletes the delivered book")

    proof_path = workdir / VERIFY_REPORT_NAME
    if not proof_path.is_file():
        raise PlanError("refusing cleanup: no passing verification record (%s); run verify first" % proof_path)
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PlanError("refusing cleanup: invalid verification record: %s" % e)
    if proof.get("status") != "PASS":
        raise PlanError("refusing cleanup: the last verification did not pass")
    if not out_path.is_file():
        raise PlanError("refusing cleanup: output EPUB does not exist: %s" % out_path)
    if proof.get("output") != str(out_path) or proof.get("sha256") != _sha256_file(out_path):
        raise PlanError("refusing cleanup: the output EPUB changed or differs from the verified file; "
                        "run verify again")

    files = sorted((p.resolve() for p in workdir.rglob("*") if p.is_file()),
                   key=lambda p: str(p).casefold())
    file_count = len(files)
    total_bytes = sum(p.stat().st_size for p in files)
    if dry_run:
        print("CLEANUP DRY RUN: would remove %s (%d files, %d bytes)" %
              (workdir, file_count, total_bytes))
        print("CLEANUP IMPACT: 删除后无法回溯本目录里的中间产物（plan.json、blocks、候选图、报告、临时字体/CSS 等）；"
              "如需改版、重建或核对中间步骤，必须重新 inspect 并重新生成。"
              "已交付的成品 EPUB、原书、用户原字体及其他目录不会被删除。")
        # The wildcard is a display shorthand for the whole marked work folder,
        # not a glob expansion.  rmtree below still removes only this folder.
        print("CLEANUP TARGET: %s" % (workdir / "*"))
        return
    reply = _user_reply(user_said)
    print("CLEANUP TARGET (deleting): %s" % workdir)
    try:
        shutil.rmtree(workdir)
    except OSError as e:
        raise PlanError("cleanup failed: %s" % e)
    if workdir.exists():
        raise PlanError("cleanup failed: directory still exists: %s" % workdir)
    print("CLEANED: %s (user-said: %s)" % (workdir, reply))
