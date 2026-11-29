"""日影規制（東京都日影による中高層建築物の高さの制限に関する条例）を満たす高さまで、建ちうる建物の高さを下げる

冬至の日の真太陽時 8時〜16時に、敷地の境界から 5m を超え 10m 以内の範囲・10m を超える範囲に落とす影の時間が、
規制の時間を超えないように、最大の高さから 1階（3m）ずつ下げる。規制を受けない高さまで下がれば、そこで止める。
形は、高度地区の北側斜線と北側の道路の道路斜線で切った形（tools/zoning.py と同じ）。今の高さより低くはしない。

規制値（練馬区の場合、出典：練馬区「日影規制」 https://www.city.nerima.tokyo.jp/kusei/machi/chiikichiku/koudo-bouka-nichiei.html ）
  第一種低層住居専用地域（測定面 1.5m、軒高 7m 超または地上3階以上）
     容積率 60・80%：3時間／2時間、100・150%：4時間／2.5時間、200%（第二種高度地区）：5時間／3時間
  第一種中高層住居専用地域（測定面 4m、高さ 10m 超）：3時間／2時間
  第一種・第二種住居、準住居、近隣商業、準工業（測定面 4m、高さ 10m 超）
     第二種高度地区（容積率 200・300%）：4時間／2.5時間、第三種高度地区（300%）：5時間／3時間、容積率 400%：規制対象外
  商業地域・工業地域：規制対象外
敷地の境界：北側は tools/estimate_boundary.py の見積もり（道路に面するときは、道路の幅の半分だけ外側とみなす。
  幅が 10m を超えるときは、反対側の境界から 5m 内側の線）。東・西・南は建物の外形から 0.5m 外と置く。
含めないもの：規制対象外の地域の高い建物が、規制のある地域に落とす影。複数の建物の影の重なり（規制は建物ごと）。

使い方:
  python3 tools/shade_regulation.py <建物索引JSON> <最大の高さJSON> <geometry.npz> <境界JSON（estimate_boundary の出力）> <出力の最大の高さJSON>
出力は 最大の高さJSON と同じ形（[高さ, 用途地域, 何で決まったか]）。
"""
from __future__ import annotations

import json
import math
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import shapely
import shapely.affinity
from shapely.geometry import Polygon, box

sys.path.insert(0, str(Path(__file__).parent))
from zoning import FLOOR_HEIGHT, envelope, road_slant_params  # noqa: E402

LAT = 35.735  # 練馬区の中ほど
DECL = -23.44  # 冬至の赤緯
STEP_MIN = 10  # 何分ごとに影を見るか
GRID = 1.0  # 影の時間を測る点の間隔 [m]
SIDE_GAP = 0.5  # 東・西・南の敷地の境界は、建物の外形からこれだけ外と置く [m]


def sun_steps():
    """冬至の真太陽時 8〜16時の、太陽の高さ（度）と方位（北から時計回り、度）。各区間の真ん中の時刻で"""
    out = []
    phi, d = math.radians(LAT), math.radians(DECL)
    for m in range(8 * 60 + STEP_MIN // 2, 16 * 60, STEP_MIN):
        H = math.radians(15 * (m / 60 - 12))
        se = math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.cos(H)
        e = math.asin(se)
        az = math.atan2(-math.cos(d) * math.sin(H), math.sin(d) * math.cos(phi) - math.cos(d) * math.sin(phi) * math.cos(H))
        out.append((math.degrees(e), math.degrees(az) % 360))
    return out


SUN = sun_steps()


def rule(zone: str, far, kind: int):
    """(測定面の高さ m, 5〜10m の時間, 10m 超の時間, 規制を受ける高さの下限の判定) または None（規制対象外）"""
    zone = zone or ""
    far = float(far or 0)
    if "低層" in zone:
        if kind == 2 or far >= 200:
            t = (5.0, 3.0)
        elif far >= 100:
            t = (4.0, 2.5)
        else:
            t = (3.0, 2.0)
        return 1.5, t[0], t[1], "low"
    if "中高層" in zone:
        return 4.0, 3.0, 2.0, "mid"
    if any(z in zone for z in ("住居", "近隣商業", "準工業")):
        if far >= 400:
            return None
        if kind == 3:
            return 4.0, 5.0, 3.0, "mid"
        return 4.0, 4.0, 2.5, "mid"
    return None  # 商業地域・工業地域・不明


def subject(height: float, kind_of: str) -> bool:
    """規制を受ける建物か。低層：軒高 7m 超または 3階以上（高さ 3m×階 と置くので 9m 以上）、ほか：高さ 10m 超"""
    return height > 7.0 + 1e-6 if kind_of == "low" else height > 10.0 + 1e-6


def strips(hull: Polygon, top_fn, step: float = 1.0):
    """外形を南北 step m ごとの帯に切り、帯ごとの高さ（帯の中でいちばん高い所）と組にする"""
    x0, y0, x1, y1 = hull.bounds
    out = []
    y = y0
    while y < y1:
        s = hull.intersection(box(x0 - 1, y, x1 + 1, min(y1, y + step)))
        if not s.is_empty and s.area > 0.01:
            out.append((s, float(top_fn(y))))  # 斜線は北ほど低いので、帯の南の端がいちばん高い
        y += step
    return out


def shade_hours(parts, plane: float, xs, ys):
    """点 (xs, ys) ごとの、測定面での日影の時間 [時間]"""
    hours = np.zeros(len(xs))
    for e, az in SUN:
        if e <= 0:
            hours += STEP_MIN / 60
            continue
        cot = 1 / math.tan(math.radians(e))
        ux, uy = -math.sin(math.radians(az)), -math.cos(math.radians(az))  # 影の伸びる向き（太陽と反対）
        inside = np.zeros(len(xs), bool)
        for poly, h in parts:
            if h <= plane:
                continue
            L = (h - plane) * cot
            moved = shapely.affinity.translate(poly, ux * L, uy * L)
            sh = shapely.convex_hull(shapely.union(poly, moved))
            inside |= shapely.contains_xy(sh, xs, ys)
        hours += inside * (STEP_MIN / 60)
    return hours


def complies(hull, site, top_fn, plane, t1, t2) -> bool:
    parts = strips(hull, top_fn)
    hmax = max((h for _, h in parts), default=0)
    if hmax <= plane:
        return True
    reach = min(120.0, (hmax - plane) / math.tan(math.radians(max(SUN[0][0], 1))))
    x0, y0, x1, y1 = site.bounds
    gx, gy = np.meshgrid(np.arange(x0 - reach, x1 + reach, GRID), np.arange(y0 - 10, y1 + reach, GRID))
    xs, ys = gx.ravel(), gy.ravel()
    l5, l10 = site.buffer(5.0), site.buffer(10.0)
    out5 = ~shapely.contains_xy(l5, xs, ys)
    xs, ys = xs[out5], ys[out5]
    hrs = shade_hours(parts, plane, xs, ys)
    out10 = ~shapely.contains_xy(l10, xs, ys)
    return bool(hrs[~out10].max(initial=0) <= t1 + 1e-6 and hrs[out10].max(initial=0) <= t2 + 1e-6)


W: dict = {}


def init(w):
    W.update(w)


def one(k: int):
    r, m = W["rows"][k], W["maxh"][k]
    rl = rule(r.get("zone"), r.get("far"), r.get("hd", 0))
    hmax = m[0]
    if rl is None or not subject(hmax, rl[3]):
        return k, hmax, None
    plane, t1, t2, kind_of = rl
    p = W["pts"][W["order"][W["starts"][k]:W["starts"][k + 1]]]
    hull = Polygon(p).convex_hull
    x0, y0, x1, y1 = hull.bounds
    now_h = r["h"] or 0.0
    hd = r.get("hd", 0)
    sb = W["setback"][k]
    # 日影規制の敷地の北の境界：道路に面するときは、道路の幅の半分だけ外側（幅 10m 超は、反対側から 5m 内側）
    rw = W["roadw"][k]
    north = W["lot"][k] + (rw / 2 if rw <= 10 else rw - 5)
    road = (rw, W["lot"][k], *road_slant_params(r.get("zone"), r.get("far"))) if rw > 0 else None  # 北側の道路の斜線
    site = shapely.convex_hull(shapely.union(hull.buffer(SIDE_GAP), shapely.affinity.translate(hull, 0, north)))
    h = hmax
    while True:
        def top(y, h=h):
            return max(now_h, min(h, float(envelope(hd, y1 - y, sb, road))))

        if not subject(h, kind_of) or complies(hull, site, top, plane, t1, t2):
            break
        h -= FLOOR_HEIGHT
    h = max(h, now_h)
    return k, h, f"日影規制（{t1:g}時間／{t2:g}時間、測定面{plane:g}m）" if h < hmax else None


def main():
    index_path, max_path, geo_path, bnd_path, out_path = sys.argv[1:6]
    rows = json.load(open(index_path))
    maxh = json.load(open(max_path))
    geo = np.load(geo_path)
    bnd = json.load(open(bnd_path))
    n = len(rows)
    owner = geo["owner"]
    order = np.argsort(owner, kind="stable")
    starts = np.searchsorted(owner[order], np.arange(n + 1))
    cand = [k for k in range(n) if rows[k]["h"] and maxh[k] and maxh[k][0] and maxh[k][0] >= rows[k]["h"] + 3
            and starts[k + 1] - starts[k] >= 3]
    w = {"rows": rows, "maxh": maxh, "pts": geo["pts"], "order": order, "starts": starts,
         "setback": bnd["setback"], "lot": bnd["lot"], "roadw": bnd["roadw"]}
    out = [list(m) if m else m for m in maxh]
    lowered = 0
    with Pool(8, initializer=init, initargs=(w,)) as pool:
        for i, (k, h, why) in enumerate(pool.imap_unordered(one, cand, chunksize=50)):
            if why:
                out[k] = [h, maxh[k][1], why]
                lowered += 1
            if i % 2000 == 0:
                print(i, len(cand), "lowered", lowered, flush=True)
    json.dump(out, open(out_path, "w"), ensure_ascii=False)
    print("saved", out_path, "candidates", len(cand), "lowered", lowered)


if __name__ == "__main__":
    main()
