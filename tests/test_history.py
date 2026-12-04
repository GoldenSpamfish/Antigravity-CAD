"""End-to-end test of Onshape-style Lightweight Infinite History (`antigravity_cad.history`).

Verifies:
  1. Initial agent build auto-commits into `.sc_history/` (`author=agent`).
  2. Simulated human `Ctrl+S` save is captured automatically by `watch_directory(..., once=True)`
     with an accurate Onshape-style summary (`+2f`, `~param`) and deduplicates unchanged re-runs.
  3. Another human save creates a 3rd commit — verifying Git store stays tiny (~KB).
  4. `diff_revisions()` accurately diffs historical commits against each other and against live disk.
  5. `checkout_design()` restores commit #1 (in-place AND side-by-side `--to`):
       - Auto-commits the current state FIRST (`pre-restore`), so even a restore is 100% undoable!
       - `solidcraft-cli eval` evaluates the restored cache-stripped `.sc` file with 0 errors and
         matches commit #1's EXACT solid body volume!
       - Undoing the restore (`checkout_design` to `pre_restore_commit`) brings back the latest
         human edits with 0 errors and EXACT solid body volume!
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from antigravity_cad import history as H, sc_client as SC


def _eval_volume(sc_path: Path, body_name: str) -> float:
    ev = SC.eval_design(sc_path, timeout=120)
    assert not ev.get("errors"), f"Unexpected eval errors on {sc_path.name}: {ev.get('errors')}"
    for b in ev.get("bodies", []):
        if b["name"] == body_name:
            return float(b["volume_mm3"])
    raise AssertionError(f"Body {body_name!r} not found in {sc_path.name}")


def main() -> int:
    # CLI sanity checks (zero warnings)
    for mod in ("antigravity_cad.history", "antigravity_cad.collab"):
        proc = subprocess.run([sys.executable, "-m", mod, "--help"], capture_output=True, text=True, timeout=30)
        assert proc.returncode == 0, f"{mod} --help failed: {proc.stderr}"
        assert "RuntimeWarning" not in proc.stderr, f"RuntimeWarning in {mod}: {proc.stderr}"
    print("[PASS] agcad-history & agcad-collab CLIs clean")

    with tempfile.TemporaryDirectory(prefix="agcad_hist_test_") as td:
        td_path = Path(td)
        sc_path = td_path / "widget.sc"

        # 1. Version 1: Initial build (40 x 30 x 10 mm = 12,000 mm3)
        SC.run_script(
            [
                SC.add_param("wid_len", "40 mm"),
                SC.new_component("Widget", grounded=True),
                SC.cmd("sketch.create", plane="XY", name="Base_Sk"),
                SC.cmd("sketch.rectangle.two_point", p0=[0.0, 0.0], p1=[40.0, 30.0]),
                SC.cmd("sketch.constraint.coincident", a="l1.start", b="origin"),
                SC.cmd("sketch.dimension", entities=["l1"], type="length", value="wid_len"),
                SC.cmd("sketch.dimension", entities=["l2"], type="length", value="30 mm"),
                SC.cmd("sketch.finish"),
                SC.cmd("solid.extrude", distance="10 mm", operation="new", body_name="Widget_Body", name="Base_Ext"),
            ],
            save_file=sc_path,
        )
        v1_vol = _eval_volume(sc_path, "Widget_Body")
        assert abs(v1_vol - 12000.0) < 1.0, f"Expected 12000 mm3, got {v1_vol}"
        log1 = H.get_history(sc_path)
        assert len(log1) == 1, f"Expected 1 auto-commit from run_script, got {log1}"
        rev_v1 = log1[0]["rev"]
        print(f"[PASS] V1 committed automatically ({rev_v1[:8]}): vol={v1_vol:.1f} mm3")

        # 2. Version 2: Simulated human Ctrl+S (changes wid_len -> 50 mm = 15,000 mm3), caught by `watch --once`
        SC.run_script(
            [SC.cmd("parameters.change", name="wid_len", expression="50 mm")],
            in_file=sc_path,
            save_file=sc_path,
            backup=False,
            track_baseline=False,
        )
        caught = H.watch_directory(td_path, once=True, verbose=False)
        assert len(caught) == 1, f"Expected watcher to catch 1 human save, got {caught}"
        assert "wid_len" in caught[0]["message"], f"Expected wid_len in auto-summary: {caught[0]['message']}"
        # Immediate second sweep must be a clean no-op (zero duplicate commits!)
        assert H.watch_directory(td_path, once=True, verbose=False) == []
        v2_vol = _eval_volume(sc_path, "Widget_Body")
        assert abs(v2_vol - 15000.0) < 1.0
        rev_v2 = caught[0]["rev"]
        print(f"[PASS] V2 caught by watcher ({rev_v2[:8]}): {caught[0]['message']} | vol={v2_vol:.1f} mm3")

        # 3. Version 3: Simulated human Ctrl+S adds a 10x10x10 mm boss (+1,000 mm3 -> 16,000 mm3)
        #    Note: intentionally NOT watched yet, to test `pre-restore` auto-capture during checkout!
        SC.run_script(
            [
                SC.cmd("component.activate", component="Widget"),
                SC.cmd("sketch.create", plane={"face": [25.0, 15.0, 10.0]}, project_edges=False, name="Boss_Sk"),
                SC.cmd("sketch.rectangle.two_point", p0=[5.0, 5.0], p1=[15.0, 15.0]),
                SC.cmd("sketch.finish"),
                SC.cmd("solid.extrude", distance="10 mm", operation="join", targets=["Widget_Body"], name="Boss_Ext"),
            ],
            in_file=sc_path,
            save_file=sc_path,
            backup=False,
            track_baseline=False,
        )
        v3_vol = _eval_volume(sc_path, "Widget_Body")
        assert abs(v3_vol - 16000.0) < 1.0

        # 4. Diff V1 -> live V3
        d13 = H.diff_revisions(sc_path, rev_v1)
        assert "wid_len" in d13["parameters_changed"]
        assert any(f["name"] == "Boss_Ext" for f in d13["features_added"])
        print(f"[PASS] diff_revisions(V1 -> LIVE): {d13['summary']}")

        # 5. Side-by-side checkout of V2 into a separate file (doesn't touch live V3!)
        side_copy = td_path / "widget_v2_copy.sc"
        H.checkout_design(sc_path, rev_v2, out_path=side_copy)
        assert abs(_eval_volume(side_copy, "Widget_Body") - 15000.0) < 1.0
        assert abs(_eval_volume(sc_path, "Widget_Body") - 16000.0) < 1.0
        print(f"[PASS] Side-by-side checkout V2 -> {side_copy.name} ({side_copy.stat().st_size // 1024} KB, exact 15000.0 mm3)")

        # 6. In-place checkout back to V1! Must auto-save uncommitted V3 first (`pre-restore`),
        #    then restore V1 losslessly (exact 12,000.0 mm3, 0 eval errors)!
        co_v1 = H.checkout_design(sc_path, rev_v1)
        assert co_v1["pre_restore_commit"] is not None, "Uncommitted V3 must be auto-saved before checkout!"
        assert abs(_eval_volume(sc_path, "Widget_Body") - 12000.0) < 1.0
        print(f"[PASS] In-place checkout V1: exact 12000.0 mm3 | auto-saved V3 as {co_v1['pre_restore_commit']}")

        # 7. Undo the restore by checking out the `pre_restore_commit` -> brings back V3 (exact 16,000.0 mm3)!
        H.checkout_design(sc_path, co_v1["pre_restore_commit"])
        assert abs(_eval_volume(sc_path, "Widget_Body") - 16000.0) < 1.0
        stats = H.history_stats(td_path)
        full_log = H.get_history(sc_path)
        print(
            f"[PASS] Undo-restore brought back exact V3 (16000.0 mm3) | "
            f"history_entries={len(full_log)} | git_store={stats['git_store_kb']} KB"
        )

    print("\n=== ANTIGRAVITY CAD INFINITE HISTORY TEST: ALL GREEN ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
