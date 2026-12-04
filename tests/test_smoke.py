"""Standalone end-to-end smoke test for `antigravity_cad`.

Verifies with ZERO external project dependencies:
  1. Clean imports of all 6 modules + `--help` exit code 0 on all 5 CLIs.
  2. Native SolidCraft build of:
       - `Test_Bracket`: parametric L-bracket with visible projected-edge dimensions,
         0 hidden `Fix` points, 0 floating `custom` planes, `R2.5 mm` rolling interior fillet,
         continuous `tangent_chain=True` `0.5 mm` chamfer, and direct-tap M3 (`Ø2.8 mm`) hole.
       - `Test_Gears`: meshing `24T:36T` `arcuate_3sec` herringbone gear pair (`use_offset_planes=True`).
  3. `sketch_audit` PASS (`bad_fix=0`, `dof!=0=0`, `custom_planes=0`, `visible_dims > 0`).
  4. `inspect.interference` PASS (`0` overlaps on the meshing herringbone pair).
  5. `dfm_lint` PASS (`CRITICAL=0`, `FAIL=0` on `Test_Bracket`).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from antigravity_cad import (
    assembly_planner,
    dfm_lint,
    fea_check,
    sc_client as SC,
    sketch_audit,
    verify_design,
)


def _check_cli_help() -> None:
    modules = [
        "antigravity_cad.sketch_audit",
        "antigravity_cad.dfm_lint",
        "antigravity_cad.fea_check",
        "antigravity_cad.assembly_planner",
        "antigravity_cad.verify_design",
    ]
    for mod in modules:
        proc = subprocess.run(
            [sys.executable, "-m", mod, "--help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"{mod} --help failed (rc={proc.returncode}): {proc.stderr}"
    print(f"[PASS] All {len(modules)} CLI entrypoints responded cleanly to --help")


def _build_smoke_sc(sc_path: Path) -> None:
    """Build a clean L-bracket + meshing 24T:36T arcuate_3sec herringbone gear pair."""
    cmds: list[SC.Cmd] = [
        SC.add_param("plate_len", "44 mm", comment="Bracket base length"),
        SC.add_param("plate_wid", "30 mm", comment="Bracket width"),
        SC.add_param("wall_thk", "10 mm", comment="Wall thickness"),
        SC.add_param("upright_h", "24 mm", comment="Upright leg height"),
        # --- Component 1: L-Bracket (zero custom planes, zero hidden Fix, projected-edge dims) ---
        SC.new_component("Test_Bracket", grounded=True),
        # Base plate on canonical XY plane
        SC.cmd("sketch.create", plane="XY", name="Base_Sk"),
        SC.cmd("sketch.rectangle.two_point", p0=[0.0, 0.0], p1=[44.0, 30.0]),
        SC.cmd("sketch.constraint.coincident", a="l1.start", b="origin"),
        SC.cmd("sketch.dimension", entities=["l1"], type="length", value="plate_len"),
        SC.cmd("sketch.dimension", entities=["l2"], type="length", value="plate_wid"),
        SC.cmd("sketch.finish"),
        SC.cmd("solid.extrude", distance="wall_thk", operation="new", body_name="Test_Bracket", name="Base_Ext"),
        # Upright leg sketched directly on top face of Base (Z = 10), constrained to projected parent edges!
        SC.cmd("sketch.create", plane={"face": [22.0, 15.0, 10.0]}, project_edges=False, name="Upright_Sk"),
        SC.cmd(
            "sketch.project",
            refs=[
                {"edge": [22.0, 0.0, 10.0], "body": "Test_Bracket"},   # l1: bottom edge Y=0
                {"edge": [0.0, 15.0, 10.0], "body": "Test_Bracket"},   # l2: left edge X=0
                {"edge": [22.0, 30.0, 10.0], "body": "Test_Bracket"},  # l3: top edge Y=30
            ],
            construction=True,
            projection_link=True,
        ),
        SC.cmd("sketch.rectangle.two_point", p0=[0.0, 0.0], p1=[10.0, 30.0]),  # l4(bot), l5(right), l6(top), l7(left)
        SC.cmd("sketch.constraint.collinear", a="l4", b="l1"),
        SC.cmd("sketch.constraint.collinear", a="l7", b="l2"),
        SC.cmd("sketch.constraint.collinear", a="l6", b="l3"),
        SC.cmd("sketch.dimension", entities=["l4"], type="length", value="wall_thk"),
        SC.cmd("sketch.finish"),
        SC.cmd("solid.extrude", distance="upright_h", operation="join", targets=["Test_Bracket"], name="Upright_Ext"),
        # Direct-tap M3 (Ø2.8 mm) hole on top face of base plate, dimensioned from projected edges!
        SC.cmd("sketch.create", plane={"face": [27.0, 15.0, 10.0]}, project_edges=False, name="TapHole_Sk"),
        SC.cmd(
            "sketch.project",
            refs=[
                {"edge": [27.0, 0.0, 10.0], "body": "Test_Bracket"},   # l1: front edge Y=0
                {"edge": [44.0, 15.0, 10.0], "body": "Test_Bracket"},  # l2: right edge X=44
            ],
            construction=True,
            projection_link=True,
        ),
        SC.cmd("sketch.circle.center", center=[28.0, 15.0], diameter=2.8),
        SC.cmd("sketch.dimension", entities=["c1"], type="diameter", value="2.8 mm"),
        SC.cmd("sketch.dimension", entities=["c1.center", "l2"], type="distance", value="16.0 mm"),
        SC.cmd("sketch.dimension", entities=["c1.center", "l1"], type="distance", value="15.0 mm"),
        SC.cmd("sketch.finish"),
        SC.cmd("solid.extrude", distance="12 mm", direction="negative", operation="cut", targets=["Test_Bracket"], name="TapHole_Cut"),
        # Interior-first rolling fillet on concave L-junction (X=10, Z=10)
        SC.fillet_edges([[10.0, 15.0, 10.0]], 2.5, body="Test_Bracket", tangent_chain=True, corner="rolling", name="Interior_Fillet"),
        # Exterior vertical outer corners rounded cleanly (R3.0)
        SC.fillet_edges(
            [[44.0, 0.0, 5.0], [44.0, 30.0, 5.0], [0.0, 0.0, 17.0], [0.0, 30.0, 17.0]],
            3.0,
            body="Test_Bracket",
            tangent_chain=True,
            name="OuterCorner_Fillet",
        ),
        # Continuous tangent-chain 0.5 mm chamfer on upper exposed perimeters (bed bottom Z=0 left sharp!)
        SC.chamfer_edges([[27.0, 0.0, 10.0]], 0.5, body="Test_Bracket", tangent_chain=True, name="TopEdge_Chamfer"),
        SC.chamfer_edges([[5.0, 0.0, 34.0]], 0.5, body="Test_Bracket", tangent_chain=True, name="UprightTop_Chamfer"),
        SC.chamfer_edges([[10.0, 15.0, 34.0]], 0.5, body="Test_Bracket", tangent_chain=True, name="UprightInnerTop_Chamfer"),
        SC.assign_appearance(color=SC.COLOR_SLATE_BLUE, bodies=["Test_Bracket"]),
        # --- Component 2: Meshing 24T:36T arcuate_3sec Herringbone Gear Pair (zero custom planes!) ---
        SC.new_component("Test_Gears", parent=0, grounded=True),
        *SC.build_herringbone_gear_cmds(
            "Pinion24",
            module_mm=1.0,
            teeth=24,
            face_width_mm=8.0,
            helix_angle_deg=25.0,
            hand=1,
            backlash_mm=0.20,
            center=(90.0, 15.0, 0.0),
            axis="+Z",
            rotation_deg=0.0,
            bore_dia_mm=6.0,
            mode="arcuate_3sec",
            use_offset_planes=True,
            body_name="Pinion_24T",
        ),
        *SC.build_herringbone_gear_cmds(
            "Gear36",
            module_mm=1.0,
            teeth=36,
            face_width_mm=8.0,
            helix_angle_deg=25.0,
            hand=-1,
            backlash_mm=0.20,
            center=(120.0, 15.0, 0.0),
            axis="+Z",
            rotation_deg=180.0 + 180.0 / 36.0,
            bore_dia_mm=8.0,
            mode="arcuate_3sec",
            use_offset_planes=True,
            body_name="Gear_36T",
        ),
        SC.assign_appearance(color=SC.COLOR_TEAL_CYAN, bodies=["Pinion_24T"]),
        SC.assign_appearance(color=SC.COLOR_AMBER_ORANGE, bodies=["Gear_36T"]),
    ]

    SC.run_script(cmds, save_file=sc_path, param_check="strict", timeout=180)
    assert sc_path.exists(), f"Failed to create {sc_path}"
    print(f"[PASS] Built native SolidCraft smoke design -> {sc_path.name}")


def main() -> int:
    _check_cli_help()

    # Keep references to imported modules explicit so linters see all 6 imported cleanly
    assert all(m is not None for m in (SC, sketch_audit, dfm_lint, fea_check, assembly_planner, verify_design))

    with tempfile.TemporaryDirectory(prefix="agcad_smoke_") as td:
        td_path = Path(td)
        sc_path = td_path / "smoke_test.sc"
        _build_smoke_sc(sc_path)

        # 1. Sketch Hygiene Audit
        sk_rep = sketch_audit.audit_sketch_hygiene(sc_path, run_eval=True)
        s = sk_rep["summary"]
        print(
            f"[SketchAudit] pass={sk_rep['pass']} | audited={s['sketches_audited']} | "
            f"bad_fix={s['bad_fixed_pts']} dof!=0={s['nonzero_dof_sketches']} custom_planes={s['custom_planes']} | "
            f"dims={s['visible_dims']} (edge/loc={s['edge_or_local_dims']}, orig={s['origin_dims']}) proj={s['proj_curves']}"
        )
        assert sk_rep["pass"], f"Sketch audit failed: {json.dumps(sk_rep['offenders'] + sk_rep['custom_plane_offenders'], indent=2)}"
        assert s["bad_fixed_pts"] == 0
        assert s["nonzero_dof_sketches"] == 0
        assert s["custom_planes"] == 0
        assert s["edge_or_local_dims"] >= 6

        # 2. Exact B-Rep Interference on Meshing Herringbone Gear Pair
        interf_res = SC.run_script([SC.cmd("inspect.interference")], in_file=sc_path, results=True, param_check="strict")
        interf = interf_res[0] if isinstance(interf_res, list) else interf_res
        overlaps = interf.get("interferences", interf.get("overlaps", []))
        print(f"[Interference] overlaps={len(overlaps)}")
        assert len(overlaps) == 0, f"Unexpected B-Rep interference: {overlaps}"

        # 3. 5-Check B-Rep DFM Linter on Test_Bracket
        dfm_json = td_path / "dfm.json"
        dfm_png = td_path / "dfm.png"
        rc_dfm = dfm_lint.main([
            str(sc_path),
            "--bodies", "Test_Bracket",
            "--out-json", str(dfm_json),
            "--out-png", str(dfm_png),
        ])
        assert rc_dfm == 0, f"DFM lint returned rc={rc_dfm}"
        dfm_data = json.loads(dfm_json.read_text(encoding="utf-8"))
        assert dfm_data["overall_status"] == "PASS", f"DFM lint did not PASS: {dfm_data}"
        assert dfm_png.exists(), "DFM studio audit sheet PNG was not written"
        print(f"[PASS] DFM lint overall_status={dfm_data['overall_status']} | PNG={dfm_png.name}")

    print("\n=== ANTIGRAVITY CAD STANDALONE SMOKE TEST: ALL GREEN ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
