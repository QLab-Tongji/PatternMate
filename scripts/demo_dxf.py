"""Validate and export a synthetic panel using the original geometry modules."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'apps/geometry-service'), str(ROOT/'_handoff_pack/scripts')]
from piece_topology import validate_closed_pieces
from dxf_export import write_entities_dxf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT/'outputs/demo.dxf')
    out = parser.parse_args().output
    if out.exists() or out.is_symlink():
        parser.error(f"Choose a new file path. {out} already exists.")
    outline = [[0, 0], [300, 0], [275, 320], [245, 425], [175, 445],
               [150, 420], [125, 445], [55, 425], [25, 320], [0, 0]]
    rows = [
        dict(piece_id="panel", _piece_role="front_body", entity_id=role,
             line_role=role, geometry=dict(points=points, closed=role == "pattern_boundary"))
        for role, points in [("pattern_boundary", outline), ("grainline", [[150, 60], [150, 360]])]
    ]
    if not validate_closed_pieces(rows)["valid"]:
        raise ValueError("Invalid outline")
    out.parent.mkdir(parents=True, exist_ok=True)
    result = write_entities_dxf(rows, str(out), optimize=False)
    if (result["blocks_written"], result["closed_polylines"], result["entities_written"]) != (1, 1, 2):
        raise ValueError(result)
    print(f"{out} — one synthetic panel and grainline. Illustration only.")


if __name__ == "__main__":
    main()
