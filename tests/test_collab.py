"""End-to-end test of the Human <-> AI Collaborative CAD Engine (`antigravity_cad.collab`).

Simulates a real collaborative session:
  1. Agent builds an initial parametric bracket (`collab_part.sc`).
  2. Human edits the file directly in SolidCraft (changes `plate_len` 44 -> 52 mm and adds
     a raised tab `Human_Tab_Ext` on top of the bracket).
  3. Verifies `collab.check_human_edits()` detects `HUMAN_EDITS_DETECTED`.
  4. Verifies a naive from-scratch agent overwrite (`in_file=None`) raises `HumanEditConflictError`
     and leaves the human's saved file 100% intact!
  5. Verifies `collab.diff_designs(..., run_eval=True)` accurately ingests the human's parameter
     change, added features, touched component, and exact solid volume/bbox shift.
  6. Verifies `collab.inspect_design(..., include_faces=True)` discovers the human's new raised top face.
  7. Agent builds INCREMENTALLY ON TOP (`in_file=sc_path, save_file=sc_path`), adding a hole
     directly onto the human's new raised tab while preserving 100% of the human's edits AND
     automatically saving a timestamped `pre_human_merge` backup.
  8. Verifies `collab.restore_backup()` cleanly restores the human's pre-merge state!
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from antigravity_cad import collab, sc_client as SC, sketch_audit


def _simulate_human_gui_save(sc_path: Path, human_cmds: list[SC.Cmd]) -> None:
    """Apply edits directly via `solidcraft-cli` WITHOUT touching `.sc_backups` (simulating a GUI save)."""
    SC.run_script(
        human_cmds,
        in_file=sc_path,
        save_file=sc_path,
        backup=False,
        track_baseline=False,
        param_check="strict",
    )


def main() -> int:
    # Verify CLI --help with zero warnings
    proc = subprocess.run(
        [sys.executable, "-m", "antigravity_cad.collab", "--help"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, f"collab --help failed: {proc.stderr}"
    assert "RuntimeWarning" not in proc.stderr, f"Unexpected RuntimeWarning: {proc.stderr}"
    print("[PASS] agcad-collab --help clean (0 warnings)")

    with tempfile.TemporaryDirectory(prefix="agcad_collab_test_") as td:
        sc_path = Path(td) / "collab_part.sc"

        # 1. Agent initial build
        init_cmds = [
            SC.add_param("plate_len", "44 mm"),
            SC.add_param("plate_wid", "30 mm"),
            SC.add_param("plate_thk", "10 mm"),
            SC.new_component("Collab_Part", grounded=True),
            SC.cmd("sketch.create", plane="XY", name="Base_Sk"),
            SC.cmd("sketch.rectangle.two_point", p0=[0.0, 0.0], p1=[44.0, 30.0]),
            SC.cmd("sketch.constraint.coincident", a="l1.start", b="origin"),
            SC.cmd("sketch.dimension", entities=["l1"], type="length", value="plate_len"),
            SC.cmd("sketch.dimension", entities=["l2"], type="length", value="plate_wid"),
            SC.cmd("sketch.finish"),
            SC.cmd("solid.extrude", distance="plate_thk", operation="new", body_name="Collab_Bracket", name="Base_Ext"),
        ]
        SC.run_script(init_cmds, save_file=sc_path)
        st0 = collab.check_human_edits(sc_path)
        assert st0["status"] == "CLEAN", f"Expected CLEAN after initial agent build, got {st0}"
        print("[PASS] Step 1: Initial agent build recorded clean baseline + snapshot")

        # 2. Human opens file in SolidCraft GUI, edits parameter plate_len -> 52 mm & adds a raised tab (+12 mm Z)
        human_cmds = [
            SC.cmd("component.activate", component="Collab_Part"),
            SC.cmd("parameters.change", name="plate_len", expression="52 mm"),
            SC.cmd("sketch.create", plane={"face": [26.0, 15.0, 10.0]}, project_edges=False, name="Human_Tab_Sk"),
            SC.cmd(
                "sketch.project",
                refs=[
                    {"edge": [26.0, 0.0, 10.0], "body": "Collab_Bracket"},
                    {"edge": [52.0, 15.0, 10.0], "body": "Collab_Bracket"},
                    {"edge": [26.0, 30.0, 10.0], "body": "Collab_Bracket"},
                ],
                construction=True,
                projection_link=True,
            ),
            SC.cmd("sketch.rectangle.two_point", p0=[36.0, 0.0], p1=[52.0, 30.0]),
            SC.cmd("sketch.constraint.collinear", a="l4", b="l1"),
            SC.cmd("sketch.constraint.collinear", a="l5", b="l2"),
            SC.cmd("sketch.constraint.collinear", a="l6", b="l3"),
            SC.cmd("sketch.dimension", entities=["l4"], type="length", value="16 mm"),
            SC.cmd("sketch.finish"),
            SC.cmd("solid.extrude", distance="12 mm", operation="join", targets=["Collab_Bracket"], name="Human_Tab_Ext"),
        ]
        _simulate_human_gui_save(sc_path, human_cmds)
        human_sha = collab.sha256_file(sc_path)

        # 3. Verify Human-Edit detection
        st1 = collab.check_human_edits(sc_path)
        assert st1["status"] == "HUMAN_EDITS_DETECTED", f"Expected HUMAN_EDITS_DETECTED, got {st1}"
        print("[PASS] Step 2-3: Human UI edits detected automatically (status=HUMAN_EDITS_DETECTED)")

        # 4. Verify naive from-scratch agent overwrite is BLOCKED and human file stays untouched!
        blocked = False
        try:
            SC.run_script(init_cmds, save_file=sc_path)
        except collab.HumanEditConflictError as exc:
            blocked = True
            print(f"[PASS] Step 4: From-scratch overwrite BLOCKED -> {str(exc).splitlines()[0]}")
        assert blocked, "Expected HumanEditConflictError on from-scratch overwrite!"
        assert collab.sha256_file(sc_path) == human_sha, "Human file was modified despite conflict block!"

        # 5. Ingest human edits via `collab.diff_designs(..., run_eval=True)`
        diff = collab.diff_designs(sc_path, run_eval=True)
        assert diff["has_changes"], "Diff should report changes"
        assert "plate_len" in diff["parameters_changed"], f"Missing param diff: {diff['parameters_changed']}"
        added_names = [f["name"] for f in diff["features_added"]]
        assert "Human_Tab_Sk" in added_names and "Human_Tab_Ext" in added_names, f"Missing added feats: {added_names}"
        assert "Collab_Part" in diff["touched_components"]
        assert len(diff["body_deltas"]) == 1 and diff["body_deltas"][0]["delta_volume_mm3"] > 5000.0
        print(
            f"[PASS] Step 5: Diff ingested human edits | param=plate_len | added={added_names} | "
            f"dVol={diff['body_deltas'][0]['delta_volume_mm3']:+.1f} mm3"
        )

        # 6. Inspect human's live faces to locate the top face of their new raised tab (Z = 22 mm!)
        insp = collab.inspect_design(sc_path, body_filter="Collab_Bracket", include_faces=True)
        faces = insp["faces_by_body"]["Collab_Bracket"]
        top_faces = [
            f for f in faces
            if f.get("center") and abs(float(f["center"][2]) - 22.0) < 0.1
        ]
        assert top_faces, f"Could not find human's Z=22 top face in {faces}"
        tab_top_pt = top_faces[0]["center"]
        print(f"[PASS] Step 6: Live inspector found human's new raised tab top face at {tab_top_pt}")

        # 7. Agent builds INCREMENTALLY ON TOP of the human's file (cuts an M3 hole into the human's new tab!)
        inc_cmds = [
            SC.cmd("component.activate", component="Collab_Part"),
            SC.cmd("sketch.create", plane={"face": tab_top_pt}, project_edges=False, name="Agent_TabHole_Sk"),
            SC.cmd(
                "sketch.project",
                refs=[
                    {"edge": [44.0, 0.0, 22.0], "body": "Collab_Bracket"},   # l1: front edge Y=0
                    {"edge": [52.0, 15.0, 22.0], "body": "Collab_Bracket"},  # l2: right edge X=52
                ],
                construction=True,
                projection_link=True,
            ),
            SC.cmd("sketch.circle.center", center=[44.0, 15.0], diameter=3.2),
            SC.cmd("sketch.dimension", entities=["c1"], type="diameter", value="3.2 mm"),
            SC.cmd("sketch.dimension", entities=["c1.center", "l2"], type="distance", value="8.0 mm"),
            SC.cmd("sketch.dimension", entities=["c1.center", "l1"], type="distance", value="15.0 mm"),
            SC.cmd("sketch.finish"),
            SC.cmd(
                "solid.extrude",
                distance="14 mm",
                direction="negative",
                operation="cut",
                targets=["Collab_Bracket"],
                name="Agent_TabHole_Cut",
            ),
        ]
        SC.run_script(inc_cmds, in_file=sc_path, save_file=sc_path)

        # Verify: (a) human's pre-merge snapshot exists, (b) human's features + param still intact,
        # (c) agent's new feature exists, (d) sketch hygiene is 100% PASS!
        bks = collab.list_backups(sc_path)
        pre_human_bks = [b for b in bks if "pre_human_merge" in b.name]
        assert pre_human_bks, f"Expected pre_human_merge backup in {[b.name for b in bks]}"
        post_insp = collab.inspect_design(sc_path, component_filter="Collab_Part")
        feat_names = [f["name"] for f in post_insp["components"]["Collab_Part"]]
        assert "Human_Tab_Ext" in feat_names, "Human's raised tab was lost!"
        assert "Agent_TabHole_Cut" in feat_names, "Agent's incremental hole was not added!"
        assert "52" in str(post_insp["parameters"]["plate_len"]), "Human's plate_len=52 mm edit was lost!"

        sk = sketch_audit.audit_sketch_hygiene(sc_path, run_eval=True)
        assert sk["pass"], f"Sketch audit failed after collaborative merge: {sk['offenders']}"
        print(
            f"[PASS] Step 7: Incremental agent build preserved 100% of human edits + added hole on top | "
            f"backups={len(bks)} | sketch_audit=PASS"
        )

        # 8. Verify clean restore of the human's pre-merge backup
        collab.restore_backup(sc_path, pre_human_bks[0])
        assert collab.sha256_file(sc_path) == human_sha, "Restore did not match exact human pre-merge bytes!"
        print("[PASS] Step 8: Backup restore matched human's exact pre-merge file byte-for-byte")

    print("\n=== ANTIGRAVITY CAD COLLABORATIVE WORKFLOW TEST: ALL GREEN ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
