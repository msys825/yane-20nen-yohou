"""前面道路の幅による容積率の制限を、最大の高さに入れる

前面道路（tools/front_road.py の見積もり）の幅が 12m 未満なら、容積率を「幅×0.4（住居系）・0.6（ほか）」までに下げ、
道路の幅は 0.5m 単位に丸める。「容積率÷建ぺい率」の階数×3m が今の最大の高さより低ければ、そちらにする。道路が見つからない建物は、そのまま。
含めないもの：特定道路（幅15m以上の道路から70m以内）による緩和、2項道路の後退。

使い方:
  python3 tools/road_far.py <建物索引JSON> <最大の高さJSON> <前面道路JSON> <出力の最大の高さJSON>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from zoning import FLOOR_HEIGHT, road_far  # noqa: E402

index_path, max_path, front_path, out_path = sys.argv[1:5]
rows = json.load(open(index_path))
maxh = json.load(open(max_path))
front = json.load(open(front_path))["front"]
out, lowered = [], 0
for r, m, w in zip(rows, maxh, front):
    w = round(w * 2) / 2  # 道路の幅は 0.5m 単位に丸める（土地利用現況の区画の精度は数十cm。実際の道路の幅も 4m・4.5m・6m などが多い）
    if m and m[0] is not None and r.get("far") and r.get("cov"):
        lim = road_far(r.get("zone"), w)
        if lim is not None and lim < float(r["far"]):
            floors = max(1, int(lim / float(r["cov"])))
            h = floors * FLOOR_HEIGHT
            if h < m[0]:
                m = [h, m[1], f"前面道路{max(w, 4):.1f}m→容積率{lim}%÷建ぺい率{int(r['cov'])}%＝{floors}階相当"]
                lowered += 1
    out.append(m)
json.dump(out, open(out_path, "w"), ensure_ascii=False)
print("saved", out_path, "lowered", lowered)
