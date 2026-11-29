"""前面道路の幅：建ちうる建物ごとに、敷地が面している道路（東・西・南・北）のうち、いちばん広いものの幅を見積もる

前面道路の幅が 12m 未満のとき、容積率は「道路の幅 × 0.4（住居系）または 0.6（ほか）」までに下がる（建築基準法 52条2項）。
建物の外形の端から、東・西・南・北へ、建物の幅の内側 6 割に 3 本ずつ線を伸ばし、
土地利用現況の区画（同じ使われ方の土地のまとまり）の端に、ほかの建物（物置を除く）より先に着いて、
その先が道路（土地利用 510）なら、その向きは道路に面しているとみなす（3 本のうち 2 本以上）。
道路の幅は、横切った線の中点から道路の端までのいちばん近い距離の 2 倍（道路の向きによらない幅）。

使い方:
  python3 tools/front_road.py <建物索引JSON> <最大の高さJSON> <geometry.npz> <土地利用pkl（9系）> <出力JSON>
出力：{"front": [建物ごとの前面道路の幅 m（見つからなければ 0）], "sides": [道路に面している向き（"N" など）]}
"""
from __future__ import annotations

import json
import pickle
import sys
from multiprocessing import Pool

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree

ROAD = 510
RAY = 60.0
MAX_DEPTH = 20.0  # 建物の端から道路まで、これより遠いときは面していないとみなす [m]
SHED_M2 = 20.0
DIRS = {"N": 0, "E": 90, "S": 180, "W": 270}

W: dict = {}


def init(w):
    W.update(w)
    W["lu_tree"] = STRtree(W["lu"])
    W["road_tree"] = STRtree(W["roads"])
    W["btree"] = STRtree([W["hulls"][k] for k in W["hk"]])


def side(k: int, hull: Polygon, ang: float):
    """向き ang（度）に、道路に面しているか。面していれば道路の幅、いなければ None"""
    a = np.radians(ang)
    u = np.array([np.sin(a), np.cos(a)])
    v = np.array([u[1], -u[0]])
    c = np.array(hull.centroid.coords[0])
    pv = (np.array(hull.exterior.coords) - c) @ v
    widths = []
    hits = 0
    for t in np.linspace(pv.min() * 0.6, pv.max() * 0.6, 3):
        o = c + t * v
        line = LineString([o - u * 200, o + u * 200]).intersection(hull)
        if line.is_empty:
            continue
        pts = np.array(line.coords) if line.geom_type == "LineString" else np.vstack([np.array(g.coords) for g in line.geoms])
        start = pts[np.argmax((pts - c) @ u)]
        ray = LineString([start, start + u * RAY])
        lu = W["lu_tree"].query(Point(*(start + u * 0.05)), predicate="intersects")
        if not len(lu):
            continue
        inter = ray.intersection(W["lu"][lu[0]].boundary)
        ds = [float((np.array(g.coords[0]) - start) @ u) for g in getattr(inter, "geoms", [inter]) if not g.is_empty and g.geom_type == "Point"]
        ds = [d for d in ds if d > 0.05]
        if not ds or min(ds) > MAX_DEPTH:
            continue
        e = min(ds)
        # ほかの建物が先にあれば、道路は隣の敷地の向こう
        blocked = False
        for j in W["btree"].query(LineString([start + u * 0.05, start + u * e])):
            kk = int(W["hk"][j])
            if kk != k and W["hulls"][kk].area >= SHED_M2 and W["hulls"][kk].intersects(LineString([start + u * 0.05, start + u * e])):
                blocked = True
                break
        if blocked:
            continue
        p = start + u * (e + 0.3)
        if not len(W["road_tree"].query(Point(*p), predicate="intersects")):
            continue
        hits += 1
        poly = shapely.union_all([W["roads"][i] for i in W["road_tree"].query(Point(*p).buffer(RAY))])
        seg = LineString([start + u * (e + 0.01), start + u * (e + RAY)]).intersection(poly)
        first = None
        for g in getattr(seg, "geoms", [seg]):
            if g.is_empty or g.geom_type != "LineString":
                continue
            q = np.array(g.coords)
            if min(np.hypot(*(q[0] - start - u * e)), np.hypot(*(q[-1] - start - u * e))) < 0.3:
                first = g
                break
        if first is None:
            continue
        mid = first.interpolate(0.5, normalized=True)
        widths.append(min(2 * poly.boundary.distance(mid), first.length, 40.0))
    if hits >= 2 and widths:
        return float(np.median(widths))
    return None


def one(k: int):
    hull = W["hulls"].get(k)
    if hull is None:
        return k, 0.0, ""
    best, sides = 0.0, ""
    for name, ang in DIRS.items():
        w = side(k, hull, ang)
        if w is not None:
            sides += name
            best = max(best, w)
    return k, round(best, 2), sides


def main():
    index_path, max_path, geo_path, lu_path, out_path = sys.argv[1:6]
    rows = json.load(open(index_path))
    maxh = json.load(open(max_path))
    geo = np.load(geo_path)
    pts, owner = geo["pts"], geo["owner"]
    n = len(rows)
    h = np.array([r["h"] or 0 for r in rows], float)
    mh = np.array([m[0] if m and m[0] is not None else 0 for m in maxh], float)
    cand = [int(k) for k in np.flatnonzero((mh >= h + 3) & (h > 0))]
    order = np.argsort(owner, kind="stable")
    starts = np.searchsorted(owner[order], np.arange(n + 1))
    hulls = {}
    for k in range(n):
        p = pts[order[starts[k]:starts[k + 1]]]
        if len(p) >= 3:
            hulls[k] = Polygon(p).convex_hull
    hk = np.array(sorted(hulls))
    lu, attr = pickle.load(open(lu_path, "rb"))
    codes = np.array([a[0] for a in attr])
    roads = [lu[i] for i in np.flatnonzero(codes == ROAD)]
    w = {"hulls": hulls, "hk": hk, "lu": lu, "roads": roads}
    front, sides = [0.0] * n, [""] * n
    with Pool(8, initializer=init, initargs=(w,)) as pool:
        for i, (k, wd, sd) in enumerate(pool.imap_unordered(one, cand, chunksize=100)):
            front[k], sides[k] = wd, sd
            if i % 4000 == 0:
                print(i, len(cand), flush=True)
    json.dump({"front": front, "sides": sides}, open(out_path, "w"), separators=(",", ":"))
    f = np.array([front[k] for k in cand])
    print("saved", out_path, "candidates", len(cand), "with road", int((f > 0).sum()), "median width", round(float(np.median(f[f > 0])), 2))


if __name__ == "__main__":
    main()
