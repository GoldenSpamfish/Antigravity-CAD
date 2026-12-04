"""Antigravity CAD — project-agnostic AI CAD engineering & verification toolkit for SolidCraft.

Modules:
  - `sc_client`: Headless CLI + live SolidCraft bridge, native timeline/sketch/fillet helpers,
    and parametric ISO 53 spur + herringbone (`arcuate_3sec` / `ruled_v`) gear builders.
  - `sketch_audit`: Sketch hygiene auditor (0 hidden fixed points, 0 DOF, 0 floating custom planes,
    visible projected-edge dimension enforcement).
  - `dfm_lint`: 6-check B-Rep DFM linter (hole ligaments, 3-axis/lobe necks, interior-first rolling
    fillets + chamfer-chain breaks + pinched junctions, auto tilted bed/overhangs, mating corner
    matches, and clean-boolean slivers / hole-fillet collisions / dead-end concave fillets).
  - `fea_check`: 3D unilateral-contact & Coulomb-friction Hex8 voxel FEA with VDI-2230 bolt preload.
  - `assembly_planner`: Autonomous backward-disassembly motion planner + GIF/storyboard generator.
  - `verify_design`: Multi-gate B-Rep, kinematic sweep, fastener tool-clearance, and full-suite verifier.
"""

from . import sc_client

__version__ = "0.1.0"
__all__ = ["sc_client", "__version__"]
