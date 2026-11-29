"""読み上げ音声（Gemini）の頭と末尾に入る「プツッ」という雑音を切り落とす

頭：最初の10ミリ秒に大きな山（0.5以上）があれば、そこを切る。末尾：無音のあとの大きな山（0.9以上）から後ろを切る。
どちらも切り口に10〜15ミリ秒のフェードを付ける。
使い方: python3 trim_narr.py <元のフォルダ（*.aiff）> <出力フォルダ（*.wav）>
"""
import subprocess
import sys
from pathlib import Path

import numpy as np

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
SR, W = 24000, 240  # 10ミリ秒
for f in sorted(src.glob("*.aiff")):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    pk = np.abs(a[: len(a) // W * W]).reshape(-1, W).max(1)
    start = 0
    while start < 3 and pk[start] >= 0.5 and (start + 1 >= len(pk) or pk[start + 1] < pk[start]):
        start += 1  # 頭の雑音の山（すぐ下がるもの）
    end = len(a)
    for i in range(max(1, len(pk) - 100), len(pk)):
        if pk[i] >= 0.9 and pk[i - 1] < 0.02:
            end = i * W
            break
    b = a[start * W:end].copy()
    b -= b.mean()
    fi, fo = int(0.015 * SR), int(0.01 * SR)
    b[:fi] *= np.linspace(0, 1, fi)
    b[-fo:] *= np.linspace(1, 0, fo)
    out = dst / f"{f.stem}.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-", str(out)],
                   input=(np.clip(b, -1, 1) * 32767).astype("<i2").tobytes(), check=True)
    head = np.abs(b[: int(0.03 * SR)]).max()
    print(f"{f.stem}: 頭 {start * 10}ms・末尾 {(len(a) - end) / SR * 1000:.0f}ms を切った、頭30msの最大 {head:.2f}")
