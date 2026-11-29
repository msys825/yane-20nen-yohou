"""完成した動画の音に、急な大きな音（雑音）がないかを調べる

使い方: python3 check_audio.py <動画>
20ミリ秒ごとの最大音量が、直前の0.2秒の最大より大きく跳ね上がり、かつ 0.8 以上の所を「急な大きな音」として出す。
1つでもあれば終了コード1（提出前に必ず実行する）
"""
import subprocess, sys
import numpy as np

raw = subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
w = 960
n = len(a) // w
pk = np.abs(a[: n * w]).reshape(n, w).max(1)
bad = [i for i in range(10, n) if pk[i] >= 0.8 and pk[i] > 3 * pk[i - 10 : i].max() + 0.05]
print(f"長さ {len(a)/48000:.1f}秒、最大音量 {pk.max():.2f}、急な大きな音 {len(bad)}か所")
for i in bad[:20]:
    print(f"  {i*0.02:.2f}秒 （{pk[i]:.2f}）")
sys.exit(1 if bad else 0)
