# Antigravity CAD

Project-agnostic AI CAD engineering, verification, FEA, DFM, sketch-hygiene, and autonomous assembly-planning toolkit + reusable Antigravity agent skills for **SolidCraft (`0.49.1+`)**.

Extracted from real-world mechanical engineering iterations so you can drop the full automated CAD workflow and physics/DFM verification suite into **any** robotics, enclosure, fixture, or mechanism project.

---

## What's Inside

```text
Antigravity CAD/
├── pyproject.toml                       # Editable package + CLI entrypoints (`agcad-*`)
├── requirements.txt                     # Python dependencies (numpy, scipy, trimesh, matplotlib, pillow)
├── antigravity_cad/
│   ├── sc_client.py                     # SolidCraft CLI + live port 27878 bridge, automatic `.sc_backups` +
│   │                                    # HumanEditConflictError guard, spur & `arcuate_3sec` herringbone gears
│   ├── collab.py                        # Human <-> AI collaborative CAD: backup/restore, human-edit diff,
│   │                                    # live geometry/face ingestion (`agcad-collab`)
│   ├── history.py                       # Onshape-style lightweight `.sc_history/` Git store (~1-5 KB/save,
│   │                                    # cache-stripped, deduplicated STEP blobs, background save-watcher)
│   ├── sketch_audit.py                  # Sketch hygiene auditor (0 hidden Fix pts, 0 DOF, 0 custom planes, visible dims)
│   ├── dfm_lint.py                      # 6-check B-Rep DFM linter (holes, necks, fillets, FDM, mating, slivers/hole-fillet)
│   ├── fea_check.py                     # 3D unilateral-contact + Coulomb-friction Hex8 voxel FEA (VDI-2230 bolt preload)
│   ├── assembly_planner.py              # Autonomous backward-disassembly motion planner + GIF & Storyboard generator
│   └── verify_design.py                 # Unified 5-gate B-Rep/kinematic/tool-clearance/parametric + full-suite runner
├── skills/
│   ├── solidcraft-cad-engineering/      # Master AI CAD engineering playbook (all modeling & verification rules)
│   ├── solidcraft-bottom-up/            # Bottom-up multi-file static-context workflow (`insert_design` + `solid.remove`)
│   └── scan-to-cad/                     # Reverse-engineering from photos/calipers/LiDAR to verified native CAD
├── templates/
│   ├── verify_manifest.template.json    # Verification & assembly planner manifest template
│   └── fea_loadcase.template.json       # Unilateral-contact voxel FEA loadcase template
└── tests/
    └── test_smoke.py                    # Standalone end-to-end smoke test (L-bracket + herringbone pair + audits)
```

---

## Installation

### Prerequisites
- **Python 3.10+**
- **SolidCraft `0.49.1+`** (`solidcraft-cli.exe`).
  - Auto-discovered from `SOLIDCRAFT_EXE` env var, `PATH` (`solidcraft-cli`), or default Windows install `C:\Program Files\SolidCraft\solidcraft-cli.exe`.

### Setup Virtual Environment & Install
```powershell
cd "c:\Code\Antigravity CAD"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Or run directly from another project using `PYTHONPATH="c:\Code\Antigravity CAD"`.

---

## CLI Quickstart

After `pip install -e .`, every tool is available both via `python -m antigravity_cad.<tool>` and as a short `agcad-*` command:

### 0. Human ↔ AI Collaborative CAD (`agcad-collab`)
Protects manual SolidCraft UI edits with automatic timestamped `.sc_backups/`, blocks accidental from-scratch overwrites (`HumanEditConflictError`), diffs exactly what the human changed, and inspects live B-Rep faces so the agent builds **incrementally on top** of user edits:
```bash
# Check if a .sc file has human edits since the last agent write
python -m antigravity_cad.collab status path/to/design.sc

# Diff exact parameters, features, sketches, and body geometry against last agent snapshot
python -m antigravity_cad.collab diff path/to/design.sc --eval

# Inspect live feature IDs & pickable B-Rep faces on a human-edited body
python -m antigravity_cad.collab inspect path/to/design.sc --body My_Clamp --faces

# Take a named snapshot or list/restore full binary backups
python -m antigravity_cad.collab snapshot path/to/design.sc --label "before_edit"
python -m antigravity_cad.collab restore path/to/design.sc --list

# Onshape-style lightweight infinite version history (~1-5 KB per Ctrl+S, lossless checkout!)
python -m antigravity_cad.collab init path/to/cad/
python -m antigravity_cad.collab watch path/to/cad/            # or .\scripts\watch_cad.ps1 -Path path/to/cad -Background
python -m antigravity_cad.collab history path/to/cad/design.sc
python -m antigravity_cad.collab diff-rev path/to/cad/design.sc HEAD~1
python -m antigravity_cad.collab checkout path/to/cad/design.sc <rev> [--to side_by_side.sc]
```

### 1. Sketch Hygiene Auditor (`agcad-sketch-audit`)
Verifies **0 hidden `Fix` points**, **0 non-zero DOF sketches**, **0 floating `custom` planes**, and visible projected-edge dimensions:
```bash
python -m antigravity_cad.sketch_audit path/to/design.sc --json-out reports/sketch_audit.json
```

### 2. 6-Check B-Rep DFM Linter (`agcad-dfm`)
Audits hole/slot radial walls, 3-axis/lobe thin necks, interior-first rolling fillets + chamfer-chain breaks + pinched junctions, auto FDM overhang orientation (including tilted flat-bed faces), multi-body mating corner radius matches, and clean-boolean hygiene (sliver/poke-through artifacts, hole-fillet collisions, dead-end concave fillets):
```bash
python -m antigravity_cad.dfm_lint path/to/design.sc \
    --exclude-bodies Host_Frame,COTS_Servo \
    --out-json reports/dfm.json \
    --out-png reports/dfm_summary.png \
    --out-dir reports/dfm_sheets
```

### 3. Unilateral-Contact & Coulomb-Friction Voxel FEA (`agcad-fea`)
Runs vectorized orthotropic FDM `Hex8` FEM (`E_xy = 2100 MPa`, `E_z = 0.7 * E_xy`) with real two-stage VDI-2230 bolt preload, compression-only contact, and Coulomb friction (`mu = 0.25`):
```bash
python -m antigravity_cad.fea_check \
    --sc path/to/assembly.sc \
    --loadcase path/to/fea_loadcase.json \
    --json-out reports/fea.json \
    --plot reports/fea_heatmap.png
```
Start from [`templates/fea_loadcase.template.json`](templates/fea_loadcase.template.json).

### 4. Autonomous Assembleability Planner & Animator (`agcad-plan`)
Runs backward disassembly search across 26 spherical directions + 2-stage L-paths with `40 mm` hex-driver clearance checks, reversing into a proven forward assembly sequence + animated `.gif` + illustrated storyboard `.png`:
```bash
python -m antigravity_cad.assembly_planner path/to/assembly.sc \
    --manifest path/to/verify_manifest.json \
    --out-json reports/assembly_plan.json \
    --out-gif reports/assembly.gif \
    --out-storyboard reports/assembly_storyboard.png
```
Start from [`templates/verify_manifest.template.json`](templates/verify_manifest.template.json).

### 5. Unified 5-Gate + Full-Suite Verifier (`agcad-verify`)
Runs static B-Rep interference, multi-axis slew + 360° gear sweeps, fastener hex-driver clearance, slide-on path checks, parametric ratio swaps, AND optionally all extended tools (`--full-suite`):
```bash
python -m antigravity_cad.verify_design path/to/assembly.sc \
    --manifest path/to/verify_manifest.json \
    --context none --full-suite \
    --fea-loadcases path/to/fea_loadcase.json \
    --artifact-dir reports/suite \
    --out reports/verify_report.json
```

---

## Using the Skills in Other Antigravity Projects

You have two easy ways to give Antigravity these CAD instructions in any workspace:

1. **Per-Project (copy `skills/` into any repo):**
   Copy the folders from `skills/` into `<your-project>/.agents/skills/`:
   - `.agents/skills/solidcraft-cad-engineering/SKILL.md`
   - `.agents/skills/solidcraft-bottom-up/SKILL.md`
   - `.agents/skills/scan-to-cad/SKILL.md`
2. **Global (available in every workspace automatically):**
   Copy the folders from `skills/` into your user-level skills directory (`~/.gemini/antigravity/skills/` or package as a global plugin under `~/.gemini/config/plugins/antigravity-cad/`).

---

## Running the Standalone Smoke Test

Verify zero external project coupling, native SolidCraft modeling, `arcuate_3sec` herringbone gear mesh generation, sketch hygiene (`0/0/0`), and 5-check DFM linting end-to-end:

```powershell
python tests/test_smoke.py
```
