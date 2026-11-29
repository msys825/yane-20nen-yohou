"""発表用のアプリの動画を、1コマずつ撮った画面（record_demo.js）とナレーション（select_takes.py）から作る

場面ごとに、画面の長さをナレーションに合わせる（足りなければ最後のコマを止めて延ばし、AIの返事を待つ所は早回しにする）。
使い方: python3 make_demo_video.py <コマのフォルダ> <ナレーションのフォルダ> <台本TSV> <出力MP4>
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

frames_dir, narr_dir, tsv, out = map(Path, sys.argv[1:5])
LEAD, TAIL = 0.3, 0.6  # 場面の頭からナレーションまで／ナレーションのあとの間 [秒]
lines = dict(l.split("\t", 1) for l in tsv.read_text().splitlines() if l.strip())


def narr(n):
    """ナレーションのファイル（末尾の雑音を切った .wav があればそれ、なければ .aiff）"""
    w = narr_dir / f"{n}.wav"
    return w if w.exists() else narr_dir / f"{n}.aiff"


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))


def load(name):
    d = json.load(open(frames_dir / name / "list.json"))
    return [[str(frames_dir / name / f), s] for f, s in d["frames"]], d["marks"]


def total(fr):
    return sum(s for _, s in fr)


def at(fr, t):
    """時刻 t [秒] に始まるコマの番号"""
    acc = 0
    for i, (_, s) in enumerate(fr):
        if acc >= t - 1e-6:
            return i
        acc += s
    return len(fr)


def squeeze(fr, a, b, sec):
    """a〜b 番目のコマを、合わせて sec 秒に早回しする（間引かず、1コマの長さを縮める。1/30秒より短くはしない）"""
    k = b - a
    if k <= 0:
        return fr
    each = max(1 / 30, sec / k)
    return fr[:a] + [[f, each] for f, _ in fr[a:b]] + fr[b:]


def phrase_time(n, phrase):
    """ナレーションの中で、phrase が読まれ始める時刻（文字数の割合から見積もる）"""
    text = lines[n]
    return dur(narr(n)) * text.index(phrase) / len(text)


LATE = {}  # 場面ごとに、ナレーションを遅らせて始める秒数（画面の印が、読まれる言葉より遅いとき）


def align(fr, marks, n, pairs, offset=0.0):
    """印（marks）の時刻が、ナレーションで phrase が読まれる時刻より早ければ、印の直前のコマを止めて延ばし、そろえる。
    pairs は時刻の順の [(印, phrase, 前倒し秒), …]。前の印で延ばした分は、後ろの印にも足して考える"""
    shift = 0.0
    for mark, phrase, early in pairs:
        t_mark = marks[mark] - offset + shift
        want = LEAD + phrase_time(n, phrase) - early
        need = want - t_mark
        if need > 0:
            i = max(0, at(fr, t_mark) - 1)
            fr[i][1] += need
            shift += need
        elif need < 0 and mark == pairs[0][0]:
            LATE[n] = -need  # 最初の印が遅いときは、ナレーションのほうを遅らせる
    return fr


scenes = []  # (コマの並び, ナレーションの番号)

d0, m0 = load("d0")
# 「オレンジの丸」で凡例を、「右側で」で住所の欄を囲む
scenes.append((align(d0, m0, "d0", [("legend", "オレンジの丸", 0.2), ("panel", "右側で", 0.2)]), "d0"))

d1, m1 = load("d1")
i2 = at(d1, m1["d2"])
scenes.append((d1[:i2], "d1"))
d2 = d1[i2:]
# 「20年後の発電は」で、数字を枠で囲む
scenes.append((align(d2, m1, "d2", [("ring", "最悪で約3割", 1.0)], offset=total(d1[:i2])), "d2"))

d2a, m2a = load("d2a")
# 「入れると」で、もう一度チェックを入れる（外した画面を見せる間を延ばす）
scenes.append((align(d2a, m2a, "d2a", [("on", "入れれば", 0.0)]), "d2a"))

d2b, m2b = load("d2b")
# 「南西の建物は」で、矢印が南西の行に着く
scenes.append((align(d2b, m2b, "d2b", [("south", "南西の", 0.6)]), "d2b"))

d3, _ = load("d3")
scenes.append((d3, "d3"))

d4, m4 = load("d4")
# 「ほとんどいる」を押す瞬間を、ナレーションの「昼に家に…」に合わせる
scenes.append((align(d4, m4, "d4", [("mostly", "昼に家に", 0.0)]), "d4"))

d5, m5 = load("d5")
d5 = squeeze(d5, at(d5, m5["asked"]), at(d5, m5["answered"]), 3.0)
d5[-1][1] += 2.5  # 返事を読めるように、止めて見せる
scenes.append((d5, "d5"))

d6, m6 = load("d6")
# 「業者の見積書を選べば」で、ボタンを囲む
scenes.append((align(d6, m6, "d6", [("ring", "業者の見積書", 0.0)]), "d6"))

d6b, _ = load("d6b")
scenes.append((d6b, "d6b"))

d7, m7 = load("d7")
# 「発電が1割以上…」で612軒を囲み、「いまより高く…」で街が伸び始め、伸びたあと「約2万1千棟」の数字を囲む
scenes.append((align(d7, m7, "d7", [("r612", "発電が1割以上", 0.2), ("grow", "いまより高く", 0.6)]), "d7"))

d8, m8 = load("d8")
# 「最悪でも51万円の得」で、損得の数字を囲む
scenes.append((align(d8, m8, "d8", [("ring", "最悪でも", 0.2)]), "d8"))

d9, _ = load("d9")
scenes.append((d9, "d9"))

tmp = Path(tempfile.mkdtemp())
parts, starts, t = [], [], 0.0
for k, (fr, n) in enumerate(scenes):
    nd = dur(narr(n))
    late = LATE.get(n, 0.0)
    length = max(total(fr), LEAD + late + nd + TAIL)
    fr = [list(x) for x in fr]
    fr[-1][1] += length - total(fr)
    lst = tmp / f"{k}.txt"
    with open(lst, "w") as f:
        for p, s in fr:
            f.write(f"file '{p}'\nduration {s:.4f}\n")
        f.write(f"file '{fr[-1][0]}'\n")
    mp4 = tmp / f"{k}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-vf", "fps=30,scale=1920:1080,setsar=1,format=yuv420p",
                    "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-t", f"{length:.3f}", str(mp4)], check=True)
    parts.append(mp4)
    starts.append((t + LEAD + late, n))
    print(f"{n}: 画面 {length:.1f}秒（ナレーション {nd:.1f}秒）、{t:.1f}秒から", flush=True)
    t += length

lst = tmp / "all.txt"
lst.write_text("".join(f"file '{p}'\n" for p in parts))
video = tmp / "video.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)], check=True)
# ナレーションを、場面の頭からの位置に置いて重ねる
inputs, filters = [], []
for i, (s, n) in enumerate(starts):
    inputs += ["-i", str(narr(n))]
    ms = int(s * 1000)
    filters.append(f"[{i + 1}:a]aresample=48000,adelay={ms}|{ms}[a{i}]")
mix = "".join(f"[a{i}]" for i in range(len(starts))) + f"amix=inputs={len(starts)}:normalize=0:dropout_transition=0,volume=-3.5dB,alimiter=limit=0.89:level=false,apad[aout]"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), *inputs, "-filter_complex", ";".join(filters + [mix]),
                "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)], check=True)
print("saved", out, f"{t:.1f}秒")
