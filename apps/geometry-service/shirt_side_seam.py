"""Shirt silhouette: morph front/back side-seam curvature, keep armhole join.

line_role=side_seam on remix IR is mostly degenerate, so this edits the closed
body outline (pattern_boundary / cut_line). Armhole junction stays; hem y stays;
hem x may change so A-line can flare and X can indent.
"""
from __future__ import annotations

import math
from typing import Any

from batch_operators import _fit_polyline_to_ends, _points, _set_points

BODY_SIDE_ROLES = {"front_body", "back_body", "front", "back", "front_left", "front_right", "side_panel"}
FRONT_ROLES = {"front_body", "front", "front_left", "front_right"}
OUTLINE_LINE_ROLES = {"cut", "pattern_boundary", "cut_line"}
_NOT_OUTLINE = {"sew", "internal", "grainline", "notch", "net_boundary", "seam_allowance"}
_OUTLINE_RANK = {"cut": 3, "pattern_boundary": 2, "cut_line": 2}


def _hypot(a: list[float], b: list[float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _open_loop(points: list[list[float]], tol: float = 2.0) -> list[list[float]]:
    pts = [[float(p[0]), float(p[1])] for p in points]
    if len(pts) >= 2 and _hypot(pts[0], pts[-1]) <= tol:
        pts = pts[:-1]
    return pts


def _is_closed(points: list[list[float]], tol: float = 2.0) -> bool:
    return len(points) >= 8 and _hypot(points[0], points[-1]) <= tol


def _piece_role(entity: dict[str, Any]) -> str:
    return str(entity.get("_piece_role") or entity.get("piece_role") or "")


def _line_role(entity: dict[str, Any]) -> str:
    return str(entity.get("line_role") or entity.get("edge_role") or "").lower()


def _coarse_role(role: str) -> str:
    return "front" if role in FRONT_ROLES else "back"


def _band_extreme(
    pts: list[list[float]], y0: float, y1: float, side: str, *, toward_y: float | None = None,
) -> int:
    lo, hi = min(y0, y1), max(y0, y1)
    cand = [i for i, p in enumerate(pts) if lo <= p[1] <= hi]
    if not cand:
        cand = list(range(len(pts)))

    def key(i: int) -> tuple[float, float]:
        xkey = pts[i][0] if side == "left" else -pts[i][0]
        ykey = abs(pts[i][1] - toward_y) if toward_y is not None else 0.0
        return (xkey, ykey)

    return min(cand, key=key)


def _walk(n: int, start: int, end: int, step: int) -> list[int]:
    out = [start]
    k = start
    guard = 0
    while k != end and guard <= n:
        k = (k + step) % n
        out.append(k)
        guard += 1
    return out


def _path_indices(pts: list[list[float]], start: int, end: int, side: str) -> list[int]:
    n = len(pts)
    fwd = _walk(n, start, end, 1)
    rev = _walk(n, start, end, -1)

    def mean_x(idx: list[int]) -> float:
        return sum(pts[i][0] for i in idx) / max(len(idx), 1)

    if side == "left":
        return fwd if mean_x(fwd) <= mean_x(rev) else rev
    return fwd if mean_x(fwd) >= mean_x(rev) else rev


def extract_side_indices(pts: list[list[float]]) -> dict[str, list[int]] | None:
    if len(pts) < 8:
        return None
    ys = [p[1] for p in pts]
    miny, maxy = min(ys), max(ys)
    h = max(maxy - miny, 1.0)
    hem_l = _band_extreme(pts, miny, miny + 0.12 * h, "left", toward_y=miny)
    hem_r = _band_extreme(pts, miny, miny + 0.12 * h, "right", toward_y=miny)
    arm_l = _band_extreme(pts, miny + 0.58 * h, miny + 0.82 * h, "left")
    arm_r = _band_extreme(pts, miny + 0.58 * h, miny + 0.82 * h, "right")
    left = _path_indices(pts, arm_l, hem_l, "left")
    right = _path_indices(pts, arm_r, hem_r, "right")
    if len(left) < 2 or len(right) < 2:
        return None
    return {"left": left, "right": right}


def _center_x(pts: list[list[float]]) -> float:
    xs = [p[0] for p in pts]
    return (min(xs) + max(xs)) / 2.0


def _target_hem(host_arm: list[float], host_hem: list[float], host_cx: float,
                donor_side: list[list[float]], donor_cx: float) -> list[float]:
    """Lock armhole join + hem y; let hem x follow donor flare/taper."""
    donor_arm, donor_hem = donor_side[0], donor_side[-1]
    host_off = host_arm[0] - host_cx
    donor_off = donor_arm[0] - donor_cx
    if abs(donor_off) < 1e-6:
        scale = 1.0
    else:
        scale = host_off / donor_off
        if scale < 0:
            scale = abs(scale)
    hem_x = host_cx + (donor_hem[0] - donor_cx) * scale
    return [hem_x, host_hem[1]]


def _span_step(span: list[int], n: int) -> int:
    if len(span) < 2:
        return 1
    delta = (span[1] - span[0]) % n
    return 1 if delta == 1 or (delta != n - 1 and delta < n / 2) else -1


def _splice_spans(loop: list[list[float]], replacements: list[tuple[list[int], list[list[float]]]]) -> list[list[float]]:
    n = len(loop)
    aligned: list[tuple[int, int, list[list[float]]]] = []
    for span, new_pts in replacements:
        if len(span) < 2 or len(new_pts) < 2:
            continue
        step = _span_step(span, n)
        pts = [p[:] for p in new_pts]
        if step == -1:
            pts = list(reversed(pts))
            span = list(reversed(span))
        aligned.append((span[0], span[-1], pts))
    start_map = {start: (end, pts) for start, end, pts in aligned}
    out: list[list[float]] = []
    i = 0
    seen = 0
    while seen < n:
        if i in start_map:
            end, pts = start_map[i]
            if out and _hypot(out[-1], pts[0]) <= 1e-6:
                out.extend(p[:] for p in pts[1:])
            else:
                out.extend(p[:] for p in pts)
            consumed = (end - i) % n
            seen += consumed + 1
            i = (end + 1) % n
            continue
        out.append(loop[i][:])
        i = (i + 1) % n
        seen += 1
    if out and _hypot(out[0], out[-1]) > 1e-6:
        out.append(out[0][:])
    return out


def _half_outer(role: str) -> str | None:
    if role == "front_left":
        return "right"
    if role == "front_right":
        return "left"
    return None


def _sides_to_morph(role: str) -> tuple[str, ...]:
    outer = _half_outer(role)
    return (outer,) if outer else ("left", "right")


def _poly_flare(poly: list[list[float]]) -> float:
    if len(poly) < 2:
        return 0.0
    return abs(poly[-1][0] - poly[0][0])


def _canonical_side_seams(
    donors: list[dict[str, Any]],
) -> dict[str, tuple[list[list[float]], float]] | None:
    """One left/right side-seam for the whole garment.

    Split fronts contribute only the outer edge (not CF). Front and back
    sew together, so the most flared donor sides are reused on every body.
    """
    found: dict[str, list[tuple[float, list[list[float]], float]]] = {"left": [], "right": []}
    for donor in donors:
        role = _piece_role(donor)
        loop = _open_loop(_points(donor))
        sides = extract_side_indices(loop)
        if not sides:
            continue
        cx = _center_x(loop)
        wanted = _half_outer(role)
        for name in ((wanted,) if wanted else ("left", "right")):
            poly = [loop[i] for i in sides[name]]
            found[name].append((_poly_flare(poly), poly, cx))
    picked: dict[str, tuple[list[list[float]], float]] = {}
    for name, rows in found.items():
        if not rows:
            continue
        rows.sort(key=lambda row: row[0], reverse=True)
        picked[name] = (rows[0][1], rows[0][2])
    if "left" not in picked and "right" in picked:
        picked["left"] = picked["right"]
    if "right" not in picked and "left" in picked:
        picked["right"] = picked["left"]
    if "left" not in picked or "right" not in picked:
        return None
    return picked


def _outline_family(entity: dict[str, Any]) -> str | None:
    lr = _line_role(entity)
    if lr in {"sew", "seam_allowance", "net_boundary"}:
        return "sew"
    if lr in _NOT_OUTLINE:
        return None
    if lr in OUTLINE_LINE_ROLES or lr == "":
        return "cut"
    return None


def _closed_body_candidates(entities: list[dict[str, Any]], *, include_sew: bool = False) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entity in entities:
        if _piece_role(entity) not in BODY_SIDE_ROLES:
            continue
        pts = _points(entity)
        if not _is_closed(pts):
            continue
        family = _outline_family(entity)
        if family == "cut" or (include_sew and family == "sew"):
            out.append(entity)
        elif family is None and len(pts) >= 16 and include_sew is False:
            continue
    return out


def _closed_outlines(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[str, tuple[int, float, dict[str, Any]]] = {}
    for entity in _closed_body_candidates(entities):
        pts = _points(entity)
        lr = _line_role(entity) or "pattern_boundary"
        rank = _OUTLINE_RANK.get(lr, 0)
        if rank == 0 and len(pts) < 16:
            continue
        length = sum(_hypot(a, b) for a, b in zip(pts, pts[1:]))
        key = str(entity.get("piece_id") or entity.get("entity_id") or "")
        prev = best.get(key)
        if prev is None or (rank, length) > (prev[0], prev[1]):
            best[key] = (rank, length, entity)
    return [row[2] for row in best.values()]


def drop_extra_closed_outlines(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One cut + one sew closed loop per piece. Extra loops are leftover ghosts."""
    best: dict[tuple[str, str], tuple[int, float, str]] = {}
    closed_ids: set[str] = set()
    for entity in entities:
        family = _outline_family(entity)
        if not family:
            continue
        pts = _points(entity)
        if not _is_closed(pts):
            continue
        eid = str(entity.get("entity_id") or id(entity))
        pid = str(entity.get("piece_id") or eid)
        rank = _OUTLINE_RANK.get(_line_role(entity), 1 if family == "sew" else 0)
        length = sum(_hypot(a, b) for a, b in zip(pts, pts[1:]))
        closed_ids.add(eid)
        key = (pid, family)
        prev = best.get(key)
        if prev is None or (rank, length) > (prev[0], prev[1]):
            best[key] = (rank, length, eid)
    keep = {row[2] for row in best.values()}
    return [
        entity for entity in entities
        if str(entity.get("entity_id") or id(entity)) not in closed_ids
        or str(entity.get("entity_id") or id(entity)) in keep
    ]


def _side_replacements(
    host_loop: list[list[float]],
    role: str,
    host_cx: float,
    donor_sides: dict[str, tuple[list[list[float]], float]],
) -> list[tuple[list[int], list[list[float]]]] | None:
    host_sides = extract_side_indices(host_loop)
    if not host_sides:
        return None
    replacements: list[tuple[list[int], list[list[float]]]] = []
    for side in _sides_to_morph(role):
        donor = donor_sides.get(side)
        if not donor:
            continue
        donor_poly, donor_cx = donor
        h_idx = host_sides[side]
        host_poly = [host_loop[i] for i in h_idx]
        target_end = _target_hem(host_poly[0], host_poly[-1], host_cx, donor_poly, donor_cx)
        fitted = _fit_polyline_to_ends(donor_poly, host_poly[0], target_end)
        replacements.append((h_idx, fitted))
    return replacements or None


def morph_body_side_seams(
    host_entities: list[dict[str, Any]],
    donor_entities: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    donors = _closed_outlines(donor_entities)
    donor_sides = _canonical_side_seams(donors)
    if not donor_sides:
        return host_entities, {"applied": False, "reason": "no_closed_body_side_seams"}
    changed: dict[str, dict[str, Any]] = {}
    meta_rows: list[dict[str, Any]] = []
    for host in _closed_body_candidates(host_entities, include_sew=True):
        host_loop = _open_loop(_points(host))
        replacements = _side_replacements(
            host_loop, _piece_role(host), _center_x(host_loop), donor_sides,
        )
        if not replacements:
            continue
        eid = str(host.get("entity_id") or "")
        changed[eid] = _set_points(host, _splice_spans(host_loop, replacements))
        meta_rows.append({
            "entity_id": eid,
            "piece_role": _piece_role(host),
            "sides": list(_sides_to_morph(_piece_role(host))),
            "line_role": _line_role(host),
        })
    if not changed:
        return host_entities, {"applied": False, "reason": "no_closed_body_side_seams"}
    touched = {
        str(entity.get("piece_id") or entity.get("entity_id") or "")
        for entity in host_entities
        if str(entity.get("entity_id") or "") in changed
    }
    out: list[dict[str, Any]] = []
    for entity in host_entities:
        eid = str(entity.get("entity_id") or "")
        pid = str(entity.get("piece_id") or eid)
        if eid in changed:
            out.append(changed[eid])
            continue
        if pid in touched and _outline_family(entity) and _is_closed(_points(entity)):
            continue
        out.append(entity)
    return drop_extra_closed_outlines(out), {"applied": True, "mode": "side_seam_morph", "modified": meta_rows}


# Chest/length/neck grade: move structure points, not affine-stretch the piece.
ARMHOLE_LINE_ROLES = {"armhole_front", "armhole_back", "armhole_seam"}
NECK_LINE_ROLES = {"neckline", "front_neckline", "back_neckline"}
BODY_GRADE_ROLES = BODY_SIDE_ROLES | {"front_placket", "front_yoke", "back_yoke", "placket", "yoke"}


def _x_origin(role: str, loop: list[list[float]]) -> float:
    xs = [p[0] for p in loop]
    if role == "front_left":
        return max(xs)
    if role == "front_right":
        return min(xs)
    return (min(xs) + max(xs)) / 2.0


def _in_neck_band(x: float, y: float, rec: dict[str, float]) -> bool:
    """Tight top-center band: used only to *measure* neck opening."""
    return y >= rec["maxy"] - 0.22 * rec["h"] and abs(x - rec["origin_x"]) <= 0.32 * rec["w"]


def _yoke_weight(x: float, y: float, rec: dict[str, float]) -> float:
    """Smooth 0–1: 1 on neck/shoulder, 0 at chest/hem. Avoids boolean-mask kinks."""
    if y < rec["chest_y"] - 1e-6:
        return 0.0

    def smooth(u: float) -> float:
        u = min(1.0, max(0.0, u))
        return u * u * (3.0 - 2.0 * u)

    span = max(rec["maxy"] - rec["chest_y"], 1.0)
    t = smooth((y - rec["chest_y"]) / span)
    inner = smooth(1.0 - abs(x - rec["origin_x"]) / max(0.5 * rec["w"], 1.0))
    top = smooth((y - (rec["maxy"] - 0.22 * rec["h"])) / max(0.22 * rec["h"], 1.0))
    if rec.get("yoke_inner_only"):
        return min(1.0, max(t, top) * inner)
    return min(1.0, max(t * inner, top))


def _restore_side_seams(
    src: list[list[float]],
    dst: list[list[float]],
    *,
    chest_y: float,
) -> list[list[float]]:
    """Only re-straighten side seams. Neck/armhole/cap stay as mapped curves."""
    sides = extract_side_indices(src)
    if not sides:
        return dst
    out = [p[:] for p in dst]
    for span in (sides["left"], sides["right"]):
        if len(span) < 3:
            continue
        src_span = [src[i] for i in span]
        dst_span = [out[i] for i in span]
        fixed = _restore_straight(src_span, dst_span, chest_y=chest_y)
        for idx, point in zip(span, fixed):
            out[idx] = point
    return out


def _dist_to_seg(p: list[float], a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 < 1e-12:
        return _hypot(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _run_straight(pts: list[list[float]], i: int, j: int, tol: float) -> bool:
    if j <= i + 1:
        return True
    a, b = pts[i], pts[j]
    return all(_dist_to_seg(pts[k], a, b) <= tol for k in range(i + 1, j))


def _restore_straight(
    src: list[list[float]],
    dst: list[list[float]],
    *,
    tol: float = 1.6,
    min_len: float = 12.0,
    chest_y: float | None = None,
) -> list[list[float]]:
    """Keep source-straight spans straight. Split at chest so hem let-out stays parallel."""
    n = min(len(src), len(dst))
    if n < 3:
        return dst
    out = [p[:] for p in dst]

    def apply(i: int, j: int) -> None:
        if j < i + 2 or _hypot(src[i], src[j]) < min_len:
            return
        if chest_y is not None:
            ys = [src[k][1] - chest_y for k in range(i, j + 1)]
            if min(ys) < -1.0 and max(ys) > 1.0:
                return
        total = sum(_hypot(src[k], src[k + 1]) for k in range(i, j)) or 1.0
        acc = 0.0
        a, b = out[i], out[j]
        for k in range(i + 1, j):
            acc += _hypot(src[k - 1], src[k])
            t = acc / total
            out[k] = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]

    i = 0
    while i < n - 1:
        j = i + 1
        while j + 1 < n and _run_straight(src, i, j + 1, tol):
            j += 1
        if chest_y is not None:
            cuts = [i]
            for k in range(i, j):
                if (src[k][1] - chest_y) * (src[k + 1][1] - chest_y) <= 0:
                    cuts.append(k + 1)
            cuts.append(j)
            for a, b in zip(cuts, cuts[1:]):
                apply(a, b)
        else:
            apply(i, j)
        i = j if j > i else i + 1
    return out


def _map_body_point(
    x: float,
    y: float,
    rec: dict[str, float],
    width_sx: float,
    length_sy: float,
    *,
    shoulder_s: float = 1.0,
    armhole_s: float = 1.0,
    skip_width: bool = False,
) -> list[float]:
    chest_y = rec["chest_y"]
    ny = y if y >= chest_y else chest_y + (y - chest_y) * length_sy
    if skip_width:
        return [x, ny]
    outer = abs(x - rec["origin_x"]) / max(0.5 * rec["w"], 1.0)
    if y >= chest_y - 1e-9:
        span = max(rec["maxy"] - chest_y, 1.0)
        t = min(1.0, max(0.0, (y - chest_y) / span))
        sx = width_sx + (shoulder_s - width_sx) * t
        # Let-out only. Take-in plus this extra lifts the underarm and kinks the scye.
        if armhole_s > 1.0 + 1e-6:
            ah = min(1.0, max(0.0, (outer - 0.55) / 0.35))
            if ah > 0:
                sx *= 1.0 + 0.28 * (armhole_s - 1.0) * ah
                drop = 0.16 * rec["h"] * (armhole_s - 1.0) * ah * (1.0 - t)
                ny -= drop
    else:
        sx = width_sx
    if abs(sx - 1.0) < 1e-6:
        return [x, ny]
    return [rec["origin_x"] + (x - rec["origin_x"]) * sx, ny]


def _outline_params(loop: list[list[float]], role: str) -> dict[str, float] | None:
    sides = extract_side_indices(loop)
    if not sides:
        return None
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    miny, maxy = min(ys), max(ys)
    minx, maxx = min(xs), max(xs)
    origin_x = _x_origin(role, loop)
    rec: dict[str, float] = {
        "chest_y": (loop[sides["left"][0]][1] + loop[sides["right"][0]][1]) / 2.0,
        "miny": miny,
        "maxy": maxy,
        "origin_x": origin_x,
        "h": max(maxy - miny, 1.0),
        "w": max(maxx - minx, 1.0),
        "n": float(len(loop)),
    }
    neck_pts = [p for p in loop if _in_neck_band(p[0], p[1], rec)]
    rec["neck_cx"] = sum(p[0] for p in neck_pts) / len(neck_pts) if neck_pts else origin_x
    rec["neck_cy"] = sum(p[1] for p in neck_pts) / len(neck_pts) if neck_pts else maxy
    return rec


def _params_for(
    entity: dict[str, Any],
    by_piece: dict[str, dict[str, float]],
    by_coarse: dict[str, dict[str, float]],
) -> dict[str, float] | None:
    pid = str(entity.get("piece_id") or entity.get("entity_id") or "")
    if pid in by_piece:
        return by_piece[pid]
    role = _piece_role(entity)
    if role in {"front_placket", "placket", "front_yoke"}:
        return by_coarse.get("front")
    if role in {"back_yoke", "yoke"}:
        return by_coarse.get("back")
    if role in BODY_SIDE_ROLES:
        return by_coarse.get(_coarse_role(role))
    return None


def grade_body_structure(
    entities: list[dict[str, Any]],
    *,
    width_sx: float,
    length_sy: float,
    neck_s: float = 1.0,
    shoulder_s: float = 1.0,
    armhole_s: float = 1.0,
    yoke_inner_only: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Measurement grade on structure points: chest, length, shoulder, armhole, neck."""
    meta: dict[str, Any] = {
        "mode": "body_structure_grade",
        "width_sx": round(width_sx, 5),
        "length_sy": round(length_sy, 5),
        "neck_s": round(neck_s, 5),
        "shoulder_s": round(shoulder_s, 5),
        "armhole_s": round(armhole_s, 5),
        "yoke_inner_only": bool(yoke_inner_only),
    }
    if all(abs(value - 1.0) < 1e-6 for value in (width_sx, length_sy, neck_s, shoulder_s, armhole_s)):
        meta["applied"] = False
        return entities, meta

    by_piece: dict[str, dict[str, float]] = {}
    by_coarse: dict[str, dict[str, float]] = {}
    for host in _closed_outlines(entities):
        loop = _open_loop(_points(host))
        rec = _outline_params(loop, _piece_role(host))
        if not rec:
            continue
        pid = str(host.get("piece_id") or host.get("entity_id") or "")
        prev = by_piece.get(pid)
        if prev is None or rec["n"] >= prev["n"]:
            rec["yoke_inner_only"] = 1.0 if yoke_inner_only else 0.0
            by_piece[pid] = rec
            by_coarse[_coarse_role(_piece_role(host))] = rec
    meta["n_outlines"] = len(by_piece)
    if not by_piece:
        meta["applied"] = False
        meta["reason"] = "no_closed_body"
        return entities, meta

    do_neck = abs(neck_s - 1.0) >= 1e-6
    yoke_s = neck_s if do_neck else shoulder_s
    do_yoke = abs(yoke_s - 1.0) >= 1e-6
    out: list[dict[str, Any]] = []
    n_changed = 0
    for entity in entities:
        role = _piece_role(entity)
        rec = _params_for(entity, by_piece, by_coarse)
        if rec is None or role not in BODY_GRADE_ROLES:
            out.append(entity)
            continue
        lr = _line_role(entity)
        pts = _points(entity)
        if len(pts) < 2:
            out.append(entity)
            continue
        placket = role in {"front_placket", "placket"}
        if lr in NECK_LINE_ROLES and do_neck:
            cx, cy = rec["neck_cx"], rec["neck_cy"]
            new_pts = [[cx + (p[0] - cx) * neck_s, cy + (p[1] - cy) * neck_s] for p in pts]
        else:
            is_outline = _is_closed(pts) and (lr in OUTLINE_LINE_ROLES or len(pts) >= 16)
            work = _open_loop(pts) if is_outline else pts
            new_pts = [
                _map_body_point(
                    p[0], p[1], rec, width_sx, length_sy,
                    shoulder_s=shoulder_s, armhole_s=armhole_s,
                    skip_width=placket,
                )
                for p in work
            ]
            if do_yoke and not placket:
                cx, cy = rec["neck_cx"], rec["neck_cy"]
                blended: list[list[float]] = []
                for src_pt, mapped in zip(work, new_pts):
                    w = _yoke_weight(src_pt[0], src_pt[1], rec)
                    if w <= 1e-6:
                        blended.append(mapped)
                        continue
                    qx = cx + (src_pt[0] - cx) * yoke_s
                    qy = cy + (src_pt[1] - cy) * yoke_s
                    blended.append([
                        mapped[0] + (qx - mapped[0]) * w,
                        mapped[1] + (qy - mapped[1]) * w,
                    ])
                new_pts = blended
            if is_outline and not placket:
                new_pts = _restore_side_seams(work, new_pts, chest_y=rec["chest_y"])
            if is_outline and (not new_pts or _hypot(new_pts[0], new_pts[-1]) > 1e-6):
                new_pts.append(new_pts[0][:])
        out.append(_set_points(entity, new_pts))
        n_changed += 1
    meta["applied"] = n_changed > 0
    meta["n_changed"] = n_changed
    return drop_extra_closed_outlines(out), meta


def _bbox_w(entity: dict[str, Any]) -> float:
    xs = [p[0] for p in _points(entity)]
    return max(xs) - min(xs) if len(xs) >= 2 else 0.0


def _chest_width(entity: dict[str, Any]) -> float:
    pts = _open_loop(_points(entity))
    rec = _outline_params(pts, _piece_role(entity))
    if rec:
        band = max(12.0, 0.05 * rec["h"])
        xs = [p[0] for p in pts if abs(p[1] - rec["chest_y"]) <= band]
        if len(xs) >= 2:
            return max(xs) - min(xs)
    return _bbox_w(entity)


def garment_shoulder_mm(entities: list[dict[str, Any]]) -> float:
    """Back shoulder span (top of back / yoke), mm."""
    best = 0.0
    for entity in _closed_outlines(entities):
        if _piece_role(entity) not in {"back_body", "back", "back_yoke"}:
            continue
        loop = _open_loop(_points(entity))
        if len(loop) < 8:
            continue
        ys = [p[1] for p in loop]
        maxy, miny = max(ys), min(ys)
        band = maxy - 0.12 * max(maxy - miny, 1.0)
        xs = [p[0] for p in loop if p[1] >= band]
        if len(xs) >= 2:
            best = max(best, max(xs) - min(xs))
    return best


NECK_EASE_CM = 2.5
# ponytail: 每片左右缝份各 10mm，周长大约扣 40mm；有缝份标注后再改净样
_SEAM_CIRCUMFERENCE_MM = 40.0
_SKIP_NECK_SLUGS = {"high-mock", "high_mock", "cowl", "scrunch"}
_OPEN_V_SLUGS = {"open-v-pointed", "open_v_pointed", "v-neck"}
# Open V 前领深上限：衣片高的 18%（约 12cm / 70cm 衣长）。开襟弧不是领围。
_FRONT_NECK_DEPTH_RATIO = 0.18
_FRONT_NECK_ROLES = FRONT_ROLES | {"front_placket", "placket"}
_SLEEVE_ROLES = {"sleeve", "sleeve_left", "sleeve_right"}

# 女装上衣胸围/腰围松量参考。较宽松取区间上限；T 恤贴体为高弹 -2～4。
_CHEST_EASE_TABLE = {
    "tshirt": {"贴体": 1.0, "较贴体": 6.0, "较宽松": 18.0, "宽松": 25.0, "大廓形": 32.0},
    "shirt": {"贴体": 6.0, "较贴体": 10.0, "较宽松": 18.0, "宽松": 25.0, "大廓形": 32.0},
}
# 男装衬衫：胸 15～25。男 T 恤针织更贴体，常规 +8（实验记录 ease_cm）。
_MALE_CHEST_EASE = {
    "贴体": 15.0, "较贴体": 18.0, "较宽松": 20.0, "宽松": 25.0, "大廓形": 25.0,
}
_MALE_TSHIRT_REGULAR_EASE_CM = 8.0
_MALE_NECK_EASE_CM = 2.5
_SOURCE_BLOCK_HEIGHT_CM = 160.0
_BASE_BACK_LENGTH_MM = 380.0  # 女装 160 背长；有测量则把后领中→腰放到测量值
_FIT_BUCKET = {
    "tight": "贴体", "紧身": "贴体", "贴体": "贴体",
    "fitted": "较贴体", "fitted-x": "贴体", "修身": "较贴体",
    "较贴体": "较贴体",
    "regular": "较宽松", "regular-fit": "较宽松", "合体": "较宽松",
    "较宽松": "较宽松", "a-line": "较宽松", "relaxed-h": "较宽松",
    "relaxed": "宽松", "宽松": "宽松",
    "oversized": "大廓形", "超宽松": "大廓形", "大廓形": "大廓形",
}
_SHIRT_FIT_BUCKET = {
    "fitted": "贴体", "fitted-x": "贴体", "修身": "贴体",
    "regular": "较贴体", "regular-fit": "较贴体", "合体": "较贴体",
}


def _option_tail(recipe: dict[str, Any], group: str) -> str:
    selections = recipe.get("selections") or {}
    bases = recipe.get("base_option_ids") or {}
    raw = str(selections.get(group) or bases.get(group) or "")
    return raw.split(".")[-1].strip().lower()


def _family_ease_key(recipe: dict[str, Any]) -> str:
    family = str(recipe.get("family") or "").strip().lower()
    return "shirt" if family in {"shirt", "blouse"} else "tshirt"


def _is_male(recipe: dict[str, Any]) -> bool:
    return str(recipe.get("sex") or "").strip().lower() in {"male_general", "male"}


def _fit_token(recipe: dict[str, Any]) -> str:
    silhouette = _option_tail(recipe, "silhouette")
    if silhouette:
        return silhouette
    for raw in (
        recipe.get("fit"),
        (recipe.get("intent_constraints") or {}).get("fit"),
        (recipe.get("design_semantics") or {}).get("fit"),
    ):
        token = str(raw or "").strip().lower()
        if token:
            return token
    return ""


def _ease_bucket(recipe: dict[str, Any]) -> str:
    family = _family_ease_key(recipe)
    token = _fit_token(recipe)
    bucket = _FIT_BUCKET.get(token, "较宽松")
    if family == "shirt" and token in _SHIRT_FIT_BUCKET:
        bucket = _SHIRT_FIT_BUCKET[token]
    return bucket


def chest_ease_cm(recipe: dict[str, Any]) -> float:
    """Chest/waist ease. Female: family×fit table. Male shirt: 15–25. Male T-shirt regular: +8."""
    try:
        override = recipe.get("chest_ease_cm")
        if override is not None:
            value = float(override)
            if math.isfinite(value):
                return value
    except (TypeError, ValueError):
        pass
    bucket = _ease_bucket(recipe)
    if _is_male(recipe):
        token = _fit_token(recipe)
        if _family_ease_key(recipe) == "tshirt" and token in {"regular", "regular-fit", "合体"}:
            return _MALE_TSHIRT_REGULAR_EASE_CM
        return _MALE_CHEST_EASE[bucket]
    return _CHEST_EASE_TABLE[_family_ease_key(recipe)][bucket]


def neck_ease_cm(recipe: dict[str, Any]) -> float:
    return _MALE_NECK_EASE_CM if _is_male(recipe) else NECK_EASE_CM


def garment_chest_mm(entities: list[dict[str, Any]]) -> dict[str, Any]:
    """Finished bust ≈ front chest-line width + back (+ sides). DXF units = mm."""
    fronts: list[float] = []
    backs: list[float] = []
    sides: list[float] = []
    for entity in _closed_outlines(entities):
        role = _piece_role(entity)
        width = _chest_width(entity)
        if width < 20:
            continue
        if role in FRONT_ROLES:
            fronts.append(width)
        elif role == "side_panel":
            sides.append(width)
        elif role in BODY_SIDE_ROLES:
            backs.append(width)
    fronts.sort(reverse=True)
    backs.sort(reverse=True)
    front_w = fronts[0] if fronts else 0.0
    back_w = backs[0] if backs else 0.0
    half_front = False
    if len(fronts) >= 2 and fronts[1] >= 0.7 * fronts[0]:
        front_w = fronts[0] + fronts[1]
    elif front_w and back_w and front_w < 0.72 * back_w:
        front_w *= 2
        half_front = True
    if len(backs) > 1 and not sides:
        back_w = backs[0]
    elif sides:
        back_w = sum(backs) if backs else 0.0
    raw = front_w + back_w + sum(sides)
    net = max(raw - _SEAM_CIRCUMFERENCE_MM, raw * 0.92) if raw > 80 else raw
    return {
        "raw_mm": round(raw, 1),
        "net_mm": round(net, 1),
        "front_mm": round(front_w, 1),
        "back_mm": round(back_w, 1),
        "side_mm": round(sum(sides), 1),
        "half_front": half_front,
        "n_front": len(fronts),
        "n_back": len(backs),
    }


_NECK_MM_LO = 80.0
_NECK_MM_HI = 900.0


def _path_len(pts: list[list[float]]) -> float:
    return sum(_hypot(a, b) for a, b in zip(pts, pts[1:])) if len(pts) >= 2 else 0.0


def _labeled_neck_mm(entities: list[dict[str, Any]]) -> float:
    """Max neckline per body piece. Preview drops front/back_neckline; tshirt keeps neckline."""
    best: dict[str, float] = {}
    for entity in entities:
        if _line_role(entity) not in NECK_LINE_ROLES:
            continue
        if _piece_role(entity) not in BODY_SIDE_ROLES:
            continue
        length = _path_len(_points(entity))
        if length < 20:
            continue
        key = str(entity.get("piece_id") or entity.get("entity_id") or "")
        best[key] = max(best.get(key, 0.0), length)
    return sum(best.values())


def _outline_neck_mm(entities: list[dict[str, Any]]) -> float:
    """Neck opening on the cut: center-top band of each body outline."""
    total = 0.0
    for entity in _closed_outlines(entities):
        pts = _open_loop(_points(entity))
        rec = _outline_params(pts, _piece_role(entity))
        if not rec or len(pts) < 8:
            continue
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if _in_neck_band(a[0], a[1], rec) and _in_neck_band(b[0], b[1], rec):
                total += _hypot(a, b)
    return total


def _cf_top_y(pts: list[list[float]], role: str) -> float | None:
    """Y of the center-front neck point (lower of the two top corners = V drop)."""
    if len(pts) < 4:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    minx, maxx = min(xs), max(xs)
    w = max(maxx - minx, 1.0)
    band = max(8.0, 0.12 * w)
    left_top = max((p[1] for p in pts if p[0] <= minx + band), default=None)
    right_top = max((p[1] for p in pts if p[0] >= maxx - band), default=None)
    if left_top is None or right_top is None:
        return None
    if role == "front_left":
        return right_top
    if role == "front_right":
        return left_top
    return min(left_top, right_top)


def _cf_is_left(pts: list[list[float]], role: str) -> bool:
    if role == "front_left":
        return False
    if role == "front_right":
        return True
    xs = [p[0] for p in pts]
    minx, maxx = min(xs), max(xs)
    w = max(maxx - minx, 1.0)
    band = max(8.0, 0.12 * w)
    left_top = max((p[1] for p in pts if p[0] <= minx + band), default=0.0)
    right_top = max((p[1] for p in pts if p[0] >= maxx - band), default=0.0)
    return left_top <= right_top


def _cf_index(loop: list[list[float]], role: str) -> int | None:
    xs = [p[0] for p in loop]
    if not xs:
        return None
    minx, maxx = min(xs), max(xs)
    band = max(8.0, 0.12 * max(maxx - minx, 1.0))
    cf_left = _cf_is_left(loop, role)
    best_i, best_y = None, -1e18
    for i, p in enumerate(loop):
        on = p[0] <= minx + band if cf_left else p[0] >= maxx - band
        if on and p[1] > best_y:
            best_i, best_y = i, p[1]
    return best_i


def _neckline_to_shoulder(loop: list[list[float]], i_cf: int, maxy: float) -> list[int]:
    """CF → first peak (shoulder/neck). The other way is hem → armhole."""
    n = len(loop)

    def walk(step: int) -> tuple[list[int], float]:
        path = [i_cf]
        k = i_cf
        floor = loop[i_cf][1]
        for _ in range(n - 1):
            k = (k + step) % n
            path.append(k)
            floor = min(floor, loop[k][1])
            if loop[k][1] >= maxy - 2.0:
                return path, floor
        return path, floor

    a, fa = walk(1)
    b, fb = walk(-1)
    return a if fa >= fb else b


def cap_front_neck_depth(
    entities: list[dict[str, Any]],
    *,
    max_ratio: float = _FRONT_NECK_DEPTH_RATIO,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Raise a too-deep open-V along CF→shoulder only. Armhole / scye stay."""
    rows: list[dict[str, Any]] = []
    out: list[dict[str, Any]] = []
    for entity in entities:
        role = _piece_role(entity)
        lr = _line_role(entity)
        pts = _points(entity)
        if role not in _FRONT_NECK_ROLES or lr not in (OUTLINE_LINE_ROLES | {"sew"}) or not _is_closed(pts):
            out.append(entity)
            continue
        loop = _open_loop(pts)
        if len(loop) < 8:
            out.append(entity)
            continue
        ys = [p[1] for p in loop]
        maxy = max(ys)
        h = max(maxy - min(ys), 1.0)
        i_cf = _cf_index(loop, role)
        if i_cf is None:
            out.append(entity)
            continue
        depth = maxy - loop[i_cf][1]
        cap = max_ratio * h
        if depth <= cap + 1.0:
            out.append(entity)
            continue
        lift = depth - cap
        path = _neckline_to_shoulder(loop, i_cf, maxy)
        acc = [0.0]
        for a, b in zip(path, path[1:]):
            acc.append(acc[-1] + _hypot(loop[a], loop[b]))
        total = acc[-1] or 1.0
        new_pts = [p[:] for p in loop]
        for idx, dist in zip(path, acc):
            t = 1.0 - dist / total
            new_pts[idx][1] = loop[idx][1] + lift * t
        if _hypot(new_pts[0], new_pts[-1]) > 1e-6:
            new_pts.append(new_pts[0][:])
        out.append(_set_points(entity, new_pts))
        rows.append({
            "piece_id": entity.get("piece_id"),
            "role": role,
            "depth_mm": round(depth, 1),
            "cap_mm": round(cap, 1),
            "lift_mm": round(lift, 1),
        })
    return out, {"applied": bool(rows), "pieces": rows}


def garment_neck_mm(entities: list[dict[str, Any]]) -> float:
    labeled = _labeled_neck_mm(entities)
    if _NECK_MM_LO <= labeled <= _NECK_MM_HI:
        return labeled
    outline = _outline_neck_mm(entities)
    if _NECK_MM_LO <= outline <= _NECK_MM_HI:
        return outline
    return 0.0


def _meas_cm(measurements: dict[str, Any], *keys: str) -> float:
    for key in keys:
        try:
            value = float(measurements.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return 0.0


def fabric_shrink_s(recipe: dict[str, Any]) -> tuple[float, float]:
    material_id = str(recipe.get("material_id") or "")
    rho = 0.0
    if "cooling-fiber" in material_id:
        rho = 0.0
    elif any(key in material_id for key in ("tencel-cotton", "stretch-jersey", "rib-knit")):
        rho = 0.08
    elif any(key in material_id for key in ("cotton-jersey", "heavy-cotton", "terry-cloth", "slub-cotton")):
        rho = 0.04
    elif material_id.startswith("tshirt."):
        rho = 0.025
    return 1.0 / max(1.0 - rho, 0.8), rho


def garment_sleeve_length_mm(entities: list[dict[str, Any]]) -> float:
    best: dict[str, float] = {}
    for entity in entities:
        if _piece_role(entity) not in _SLEEVE_ROLES:
            continue
        ys = [p[1] for p in _points(entity)]
        if len(ys) < 2:
            continue
        height = max(ys) - min(ys)
        if height < 40:
            continue
        key = str(entity.get("piece_id") or entity.get("entity_id") or "")
        best[key] = max(best.get(key, 0.0), height)
    return max(best.values()) if best else 0.0


def sleeve_length_scale(entities: list[dict[str, Any]], recipe: dict[str, Any]) -> float:
    user_mm = _meas_cm(recipe.get("measurements_cm") or {}, "sleeveLength", "sleeve_length") * 10.0
    current = garment_sleeve_length_mm(entities)
    if user_mm > 40 and current > 40:
        return min(1.80, max(0.55, user_mm / current))
    return 1.0


def _back_nape_chest_hem(entities: list[dict[str, Any]]) -> tuple[float, float, float] | None:
    """CB nape y, chest/underarm y, hem y on the largest back outline."""
    best: tuple[float, float, float, float] | None = None
    for entity in _closed_outlines(entities):
        if _piece_role(entity) not in {"back_body", "back"}:
            continue
        loop = _open_loop(_points(entity))
        rec = _outline_params(loop, _piece_role(entity))
        if not rec:
            continue
        neck = [p for p in loop if _in_neck_band(p[0], p[1], rec)]
        nape_y = min(p[1] for p in neck) if neck else rec["maxy"]
        row = (rec["n"], nape_y, rec["chest_y"], rec["miny"])
        if best is None or row[0] >= best[0]:
            best = row
    if best is None:
        return None
    return best[1], best[2], best[3]


def body_length_scale(
    entities: list[dict[str, Any]],
    recipe: dict[str, Any],
    length_factor: float = 1.0,
) -> float:
    """Below-chest length. Back-waist measurement wins; else keep the current piece."""
    factor = length_factor if length_factor > 0 else 1.0
    target = _meas_cm(
        recipe.get("measurements_cm") or {},
        "backLength", "back_length", "napeToWaist", "nape_to_waist",
    ) * 10.0
    loc = _back_nape_chest_hem(entities)
    sy = factor
    if loc:
        nape_y, chest_y, hem_y = loc
        nape_chest = nape_y - chest_y
        nape_hem = nape_y - hem_y
        if target > 40 and nape_chest > 10:
            src_back = min(_BASE_BACK_LENGTH_MM, nape_hem - 40.0)
            src_below = src_back - nape_chest
            tgt_below = target - nape_chest
            if src_below > 20 and tgt_below > 20:
                sy = min(1.45, max(0.80, tgt_below / src_below)) * factor
        elif _is_male(recipe):
            height = _meas_cm(recipe.get("measurements_cm") or {}, "height")
            if height > 0:
                sy = min(1.45, max(0.80, height / _SOURCE_BLOCK_HEIGHT_CM)) * factor
    elif _is_male(recipe):
        height = _meas_cm(recipe.get("measurements_cm") or {}, "height")
        if height > 0:
            sy = min(1.45, max(0.80, height / _SOURCE_BLOCK_HEIGHT_CM)) * factor
    try:
        delta_mm = float(recipe.get("length_delta_cm") or 0) * 10.0
    except (TypeError, ValueError):
        delta_mm = 0.0
    if loc and math.isfinite(delta_mm) and abs(delta_mm) >= 1.0:
        below = loc[1] - loc[2]
        if below > 20:
            sy = min(1.45, max(0.80, sy + delta_mm / below))
    return sy


def scales_to_body_target(entities: list[dict[str, Any]], recipe: dict[str, Any]) -> dict[str, Any] | None:
    """Scale current pieces to the wearer's body + ease. Not 160/84 or 175/92.

    Male: chest + 15–25 cm, neck + 2.5 cm, shoulder from the user.
    Shirt sleeve from user length; knit T-shirt sleeve tracks body height.
    """
    if recipe.get("skip_grading"):
        return None
    if str(recipe.get("grade_target") or "body_ease") == "gbt_ratio":
        return None
    measurements = recipe.get("measurements_cm") or {}
    try:
        chest = float(measurements.get("chest") or 0)
    except (TypeError, ValueError):
        chest = 0.0
    try:
        neck = float(measurements.get("neck") or 0)
    except (TypeError, ValueError):
        neck = 0.0
    ease = chest_ease_cm(recipe)
    n_ease = neck_ease_cm(recipe)
    waist = _meas_cm(measurements, "waist")
    chest_info = garment_chest_mm(entities)
    current_chest = float(chest_info["net_mm"])
    width_sx = 1.0
    body = chest + ease if chest > 0 else 0.0
    if waist > 0:
        body = max(body, waist + ease)
    if body > 0 and current_chest > 80:
        target_chest = body * 10.0
        width_sx = min(1.55, max(0.75, target_chest / current_chest))
    neck_slug = _option_tail(recipe, "neckline") or _option_tail(recipe, "collar")
    apply_neck = neck_slug not in _SKIP_NECK_SLUGS
    neck_s = 1.0
    current_neck = garment_neck_mm(entities) if apply_neck else 0.0
    if apply_neck and neck > 0 and current_neck > 20:
        target_neck = (neck + n_ease) * 10.0
        neck_s = min(1.35, max(0.80, target_neck / current_neck))
    elif apply_neck and neck > 0:
        neck_s = width_sx
    current_sh = garment_shoulder_mm(entities)
    user_sh = _meas_cm(measurements, "shoulder") * 10.0
    if user_sh > 40 and 200 < current_sh < current_chest * 0.72:
        shoulder_s = min(1.40, max(0.80, user_sh / current_sh))
    else:
        shoulder_s = neck_s if apply_neck else width_sx
    armhole_s = width_sx
    current_sleeve = garment_sleeve_length_mm(entities)
    sleeve_sy = sleeve_length_scale(entities, recipe)
    return {
        "width": width_sx,
        "neck": neck_s,
        "shoulder": shoulder_s,
        "armhole": armhole_s,
        "sleeve": sleeve_sy,
        "meta": {
            "mode": "body_ease",
            "chest_ease_cm": ease,
            "waist_ease_cm": ease,
            "fit_token": _fit_token(recipe) or None,
            "neck_ease_cm": n_ease if apply_neck else 0.0,
            "apply_neck": apply_neck,
            "neck_slug": neck_slug or None,
            "current_chest_mm": chest_info["net_mm"],
            "target_chest_mm": round(body * 10.0, 1) if body > 0 else None,
            "current_neck_mm": round(current_neck, 1) if apply_neck else None,
            "current_shoulder_mm": round(current_sh, 1) if current_sh else None,
            "current_sleeve_mm": round(current_sleeve, 1) if current_sleeve else None,
            "target_sleeve_mm": round(_meas_cm(measurements, "sleeveLength", "sleeve_length") * 10.0, 1) or None,
            "width_sx": round(width_sx, 5),
            "neck_s": round(neck_s, 5),
            "shoulder_s": round(shoulder_s, 5),
            "armhole_s": round(armhole_s, 5),
            "sleeve_sy": round(sleeve_sy, 5),
            **{key: chest_info[key] for key in ("raw_mm", "front_mm", "back_mm", "half_front")},
        },
    }


def shirt_body_sanity_warnings(
    before: list[dict[str, Any]] | None,
    after: list[dict[str, Any]],
    *,
    width_sx: float = 1.0,
) -> list[str]:
    """Catch split-panel backs and chest-width regression after grade."""
    msgs: list[str] = []
    after_out = _closed_outlines(after)
    backs = [row for row in after_out if _piece_role(row) == "back_body"]
    sides = [row for row in after_out if _piece_role(row) == "side_panel"]
    if backs and sides:
        bw = max(_bbox_w(row) for row in backs)
        sw = sum(_bbox_w(row) for row in sides)
        if sw > 0 and bw < 0.55 * (bw + sw):
            cad = str((backs[0].get("source") or {}).get("cad_name") or "后片")
            short = cad.split(".")[-1].split("_")[0]
            msgs.append(f"后片「{short}」是分片中后片（{bw:.0f}mm），胸宽在侧片上，不是放码把整片后背压窄")
    if before and width_sx >= 1.0 - 1e-9:
        before_w = {
            str(row.get("piece_id") or ""): _chest_width(row)
            for row in _closed_outlines(before)
            if _piece_role(row) in BODY_SIDE_ROLES
        }
        for row in after_out:
            if _piece_role(row) not in BODY_SIDE_ROLES:
                continue
            prev = before_w.get(str(row.get("piece_id") or ""))
            now = _chest_width(row)
            if prev and now and now < prev * 0.97:
                msgs.append(
                    f"{_piece_role(row)}放码后胸宽 {prev:.0f}→{now:.0f}mm（胸围系数 {width_sx:.3f}，应变宽）"
                )
    return msgs

