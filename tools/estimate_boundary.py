"""高度地区の北側斜線を測る基準の線（建物の北の端から、どれだけ北にあるか）を、建物ごとに見積もる

北側斜線は「真北方向の隣地境界線、または前面道路の反対側の境界線」から測る。敷地の境界は区全体のデータがないので、次の順で決める。
  1. 登記所備付地図（公共座標の部分）に入っている建物：本物の敷地の境界を使う
  2. それ以外：東京都の土地利用現況調査の区画（同じ使われ方の土地のまとまり）の端と、北隣の建物とのすき間の中ほどの、近い方
  どちらも、境界の向こうが道路（土地利用 510）なら、道路の反対側まで足す
建物の北の端（凸包の北の辺）から真北へ、建物の幅の内側 6 割に 5 本の線を伸ばして測り、中央値をとる。
高くなりうる建物（ルール上の最大が今より 3m 以上高い）だけを測り、ほかは既定の 1m のまま。

使い方:
  python3 tools/estimate_boundary.py <建物索引JSON> <最大の高さJSON> <geometry.npz> <敷地GeoJSON> <土地利用pkl（9系）> <出力JSON>
出力：{"setback": [建物ごとの値 m], "lot": [敷地の北の境界まで m], "roadw": [北側の道路の幅 m], "src": [...], "road": [...], "check": 本物の境界のある建物での、見積もりとの比べ}
"""
from __future__ import annotations

import json
import pickle
import sys

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon, shape
from shapely.strtree import STRtree

DEFAULT = 1.0
RAY = 80.0  # 真北へ伸ばす長さ [m]
SHED_M2 = 20.0  # これより小さい建物（物置など）は、北隣の家として数えない [m²]
ROAD = 510
TO9 = Transformer.from_crs(4326, 6677, always_xy=True)


def to9(poly):
    return shapely.transform(poly, lambda xy: np.column_stack(TO9.transform(xy[:, 0], xy[:, 1])))


def first_exit(ray: LineString, poly, y0: float) -> float | None:
    """ray（南→北）が poly の中から外へ出る最初の y"""
    inter = ray.intersection(poly.boundary)
    ys = [g.y for g in getattr(inter, "geoms", [inter]) if not g.is_empty and g.geom_type == "Point" and g.y > y0 + 0.05]
    return min(ys) if ys else None


def chord(poly, x: float, y: float, ang: float) -> float:
    """点 (x, y) から向き ang（北から時計回り、度）へ、poly の中を進める長さ"""
    a = np.radians(ang)
    line = LineString([(x, y), (x + RAY * np.sin(a), y + RAY * np.cos(a))])
    seg = line.intersection(poly)
    best = 0.0
    for g in getattr(seg, "geoms", [seg]):
        if g.is_empty or g.geom_type != "LineString":
            continue
        c = np.array(g.coords)
        if np.hypot(c[0, 0] - x, c[0, 1] - y) < 0.3 or np.hypot(c[-1, 0] - x, c[-1, 1] - y) < 0.3:
            best = max(best, g.length)
    return best


def road_beyond(x: float, yb: float, roads, road_tree) -> float:
    """境界 (x, yb) の北が道路なら、真北方向の道路の幅（反対側の境界まで）。道路でなければ 0"""
    p = Point(x, yb + 0.5)
    if not len(road_tree.query(p, predicate="intersects")):
        return 0.0
    # 道路は町丁目の境などで分かれているので、近くの道路をつなげてから測る
    poly = shapely.union_all([roads[i] for i in road_tree.query(p.buffer(RAY))])
    north = chord(poly, x, yb + 0.01, 0)
    # 道路に沿って走ってしまったとき（T字路の突き当たりなど）は、道路の幅の 1.5 倍までにする。
    # 道路の幅＝真北に横切った線の中点から、道路の端までのいちばん近い距離の 2 倍
    width = 2 * poly.boundary.distance(Point(x, yb + north / 2))
    return min(north, 1.5 * width, 30.0)


def main():
    index_path, max_path, geo_path, parcel_path, lu_path, out_path = sys.argv[1:7]
    rows = json.load(open(index_path))
    maxh = json.load(open(max_path))
    geo = np.load(geo_path)
    pts, owner = geo["pts"], geo["owner"]
    n = len(rows)
    h = np.array([r["h"] or 0 for r in rows], float)
    mh = np.array([m[0] if m and m[0] is not None else 0 for m in maxh], float)
    cand = np.flatnonzero((mh >= h + 3) & (h > 0))

    order = np.argsort(owner, kind="stable")
    starts = np.searchsorted(owner[order], np.arange(n + 1))
    hulls: dict[int, Polygon] = {}
    for k in range(n):
        p = pts[order[starts[k]:starts[k + 1]]]
        if len(p) >= 3:
            hulls[k] = Polygon(p).buffer(0)
    hk = np.array(sorted(hulls))
    btree = STRtree([hulls[k] for k in hk])

    lu9, lu_attr = pickle.load(open(lu_path, "rb"))  # 平面直角座標9系（元の shapefile のまま）、穴（中庭など）を含む
    codes = np.array([a[0] for a in lu_attr])
    lu_tree = STRtree(lu9)
    roads = [lu9[i] for i in np.flatnonzero(codes == ROAD)]
    road_tree = STRtree(roads)

    parcels = [to9(shape(f["geometry"])).buffer(0) for f in json.load(open(parcel_path))["features"]]
    ptree = STRtree(parcels)

    def rays(hull: Polygon):
        x0, y0, x1, y1 = hull.bounds
        w = x1 - x0
        for x in np.linspace(x0 + 0.2 * w, x1 - 0.2 * w, 5):
            v = LineString([(x, y0 - 1), (x, y1 + 1)]).intersection(hull)
            if v.is_empty:
                continue
            yield x, v.bounds[3]

    def estimate(k: int, hull: Polygon, ymax: float, exact: Polygon | None):
        """（基準線までの距離, 道路か）を、本物の境界を使う場合と、見積もる場合で"""
        out = []
        for x, ytop in rays(hull):
            ray = LineString([(x, ytop), (x, ytop + RAY)])
            if exact is not None:
                yb = first_exit(ray, exact, ytop)
                if yb is None:
                    continue
            else:
                start = Point(x, ytop + 0.05)
                cands = []
                lu = [lu9[i] for i in lu_tree.query(start, predicate="intersects")]
                if lu:
                    e = first_exit(ray, lu[0], ytop)
                    if e is not None:
                        cands.append(e)
                for j in btree.query(ray, predicate="intersects"):
                    kk = int(hk[j])
                    if kk == k or hulls[kk].area < SHED_M2:  # 物置など小さな建物は、同じ敷地にあることが多いので、隣の家として数えない
                        continue
                    seg = ray.intersection(hulls[kk])
                    if not seg.is_empty and seg.bounds[1] > ytop + 0.05:
                        cands.append(ytop + (seg.bounds[1] - ytop) / 2)
                yb = min(cands) if cands else ytop + DEFAULT
            r = road_beyond(x, yb, roads, road_tree)
            out.append((yb + r - ymax, r > 0, yb - ymax, r))
        if not out:
            return None
        s = float(np.median([o[0] for o in out]))
        road = sum(o[1] for o in out) * 2 > len(out)
        lot = float(np.median([o[2] for o in out]))
        roadw = float(np.median([o[3] for o in out if o[1]])) if road else 0.0
        return max(0.0, s), road, max(0.0, lot), roadw

    setback = np.full(n, DEFAULT)
    lot = np.full(n, DEFAULT)  # 建物の北の端から、敷地の北の境界まで [m]（日影規制の測る線に使う）
    roadw = np.zeros(n)  # 北側の道路の幅 [m]（道路でなければ 0）
    src = ["default"] * n
    road = [False] * n
    check = []
    for t, k in enumerate(cand):
        k = int(k)
        hull = hulls.get(k)
        if hull is None:
            continue
        ymax = hull.bounds[3]
        exact = None
        c = hull.centroid
        for j in ptree.query(c, predicate="intersects"):
            if parcels[j].intersection(hull).area > 0.5 * hull.area:
                exact = parcels[j]
                break
        est = estimate(k, hull, ymax, None)
        if exact is not None:
            ex = estimate(k, hull, ymax, exact)
            if ex is not None:
                setback[k], road[k], src[k], lot[k], roadw[k] = ex[0], ex[1], "parcel", ex[2], ex[3]
                if est is not None:
                    check.append([k, round(ex[0], 2), round(est[0], 2), ex[1], est[1], round(hull.area)])
                continue
        if est is not None:
            setback[k], road[k], src[k], lot[k], roadw[k] = est[0], est[1], "estimate", est[2], est[3]
        if t % 2000 == 0:
            print(t, len(cand), flush=True)
    json.dump({"setback": [round(float(s), 2) for s in setback], "lot": [round(float(s), 2) for s in lot],
               "roadw": [round(float(s), 2) for s in roadw], "src": src, "road": road, "check": check},
              open(out_path, "w"), separators=(",", ":"))
    print("saved", out_path, "parcel", src.count("parcel"), "estimate", src.count("estimate"))


if __name__ == "__main__":
    main()
