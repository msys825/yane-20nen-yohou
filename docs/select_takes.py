"""ナレーションを1行につき何回か作り、台本どおりに読めていて、いちばん落ち着いたものを選ぶ

1. Gemini で N 回作る（話し方の印 [calm, ...] 付き）
2. 末尾の雑音を除いたうえで書き起こし、台本と文字で照らし合わせる（一致度 0.9 未満は捨てる。
   印を付けると、台本にない言葉を話すことがあるため）
3. 残りから、話す速さと声の高さが基準（冒頭の良い行：6.6文字/秒、110Hz）に近いものを選ぶ
使い方: python3 select_takes.py <narration.tsv> <出力フォルダ> <番号,…> [回数]
"""
import base64, difflib, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path
import numpy as np

HERE = Path(__file__).parent
TAG = os.environ.get("TTS_TAG", "[calm, measured, low-key documentary narration] ")  # 行によっては印そのものを読み上げるので、そのときは TTS_TAG="" で作る
TARGET_RATE, TARGET_PITCH = 6.6, 110
key = os.environ["GEMINI_API_KEY"]
tsv, out = Path(sys.argv[1]), Path(sys.argv[2])
nums = sys.argv[3].split(",")
tries = int(sys.argv[4]) if len(sys.argv) > 4 else 4
lines = dict(l.split("\t", 1) for l in tsv.read_text().splitlines() if l.strip())
work = out / "work"
work.mkdir(parents=True, exist_ok=True)

def pcm16k(p):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
    return np.frombuffer(r, dtype=np.int16).astype(np.float32) / 32768

def measure(a, text):
    w = 160
    pk = np.abs(a[: len(a) // w * w]).reshape(-1, w).max(1)
    for i in range(max(1, len(pk) - 100), len(pk)):
        if pk[i] >= 0.9 and pk[i - 1] < 0.02:
            pk = pk[:i]; a = a[: i * w]; break
    voiced = (pk > 0.02).sum() * 0.01
    chars = len(re.sub(r"[、。！？「」\s]", "", text))
    ps = []
    for i in range(0, len(a) - 640, 640):
        f = a[i : i + 640]
        if np.abs(f).max() < 0.05: continue
        f = f - f.mean(); c = np.correlate(f, f, "full")[639:]
        k = 53 + int(np.argmax(c[53:228]))
        if c[k] > 0.3 * c[0]: ps.append(16000 / k)
    return chars / voiced, float(np.median(ps)), a

def transcribe(a):
    import io, wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes((a * 32767).astype("<i2").tobytes())
    body = {"contents": [{"parts": [{"inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(buf.getvalue()).decode()}},
                                    {"text": "Transcribe this Japanese audio verbatim, from start to end. Output only the transcript."}]}], "generationConfig": {"temperature": 0}}
    for attempt in range(4):
        try:
            req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent",
                                         data=json.dumps(body).encode(), headers={"content-type": "application/json", "x-goog-api-key": key})
            r = json.load(urllib.request.urlopen(req, timeout=300))
            return r["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            time.sleep(5 * (attempt + 1))
    return ""

def norm(s):
    s = re.sub(r"[、。，．,.！？!?「」\s・]", "", s)
    for a, b in (("PLATEAU", "プラトー"), ("家A", "家エー"), ("家B", "家ビー"), ("4000", "4千"), ("5000", "5千"), ("ゼロ点キュウキュウ", "0.99"), ("れいてんきゅうきゅう", "0.99"), ("1725", "1,725"), ("上石神井", "かみしゃくじい"), ("11万4000", "11万4千"), ("2万1000", "2万1千"), ("%", "パーセント"), ("一", "1"), ("二", "2")):
        s = s.replace(a, b)
    return s.replace(",", "")

if os.environ.get("CHECK_ONLY"):
    for n in nums:
        f = out / f"{n}.aiff"
        rate, pitch, a = measure(pcm16k(f), lines[n])
        heard = transcribe(a)
        match = difflib.SequenceMatcher(None, norm(heard), norm(lines[n])).ratio()
        ok = match >= 0.9 and norm(heard).startswith(norm(lines[n])[:6])
        print(f"{n}: 一致 {match:.2f} 速さ {rate:.1f} 高さ {pitch:.0f}Hz {'○' if ok else '×'} {heard.strip()[:40]}", flush=True)
    sys.exit()

from concurrent.futures import ThreadPoolExecutor

def one_take(n, k):
    text = lines[n]
    d = work / f"{n}_{k}"
    tsv1 = work / f"{n}_{k}.tsv"
    tsv1.write_text(f"{n}\t{TAG}{text}\n")
    subprocess.run([sys.executable, str(HERE / "make_tts_gemini.py"), str(tsv1), str(d), "Charon", n], capture_output=True)
    f = d / f"{n}.aiff"
    if not f.exists():
        return None
    rate, pitch, a = measure(pcm16k(f), text)
    heard = transcribe(a)
    match = difflib.SequenceMatcher(None, norm(heard), norm(text)).ratio()
    ok = match >= 0.9 and norm(heard).startswith(norm(text)[:4])
    score = abs(rate - TARGET_RATE) / 0.5 + abs(pitch - TARGET_PITCH) / 15
    print(f"{n} 候補{k}: 一致 {match:.2f} 速さ {rate:.1f} 高さ {pitch:.0f}Hz {'○' if ok else '× 台本と違う'}", flush=True)
    return (score, f) if ok else None

jobs = [(n, k) for n in nums for k in range(1, tries + 1)]
with ThreadPoolExecutor(max_workers=8) as ex:
    results = list(ex.map(lambda nk: (nk[0], one_take(*nk)), jobs))
for n in nums:
    good = sorted(r for m, r in results if m == n and r)
    if good:
        subprocess.run(["cp", str(good[0][1]), str(out / f"{n}.aiff")], check=True)
        print(f"{n} → {good[0][1].parent.name} を採用", flush=True)
    else:
        print(f"{n} → 台本どおりの候補がなかった（もう一度実行する）", flush=True)
