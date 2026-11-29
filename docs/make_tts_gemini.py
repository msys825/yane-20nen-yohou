"""ナレーションを Gemini の音声合成（gemini-3.8-flash-tts）で作る

使い方（作業用フォルダで）:
  GEMINI_API_KEY を環境変数に設定してから
  python3 make_tts_gemini.py <narration_tts_v2.tsv> <出力フォルダ> [声の名前 Kore など] [番号,…]
出力は 01.aiff 〜 11.aiff（make_video_v2.sh がそのまま使える）
"""
import base64, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

MODELS = ["gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview"]  # 混み合って断られたら、次のモデルで
# 話し方の指示を文の前に付けると、指示まで読み上げてしまうため、本文だけを渡す（声の種類で話し方を選ぶ）
# 読み間違えやすい語だけ、読みを書き直す（画面の文字はそのまま）
READING = [("も得ですか", "もとくですか"), ("家A", "いえエー"), ("家B", "いえビー"), ("1棟", "いっとう"), ("5かい", "ごかい"), ("ゼロ点キュウキュウ", "れいてんきゅうきゅう")]

src, out = Path(sys.argv[1]), Path(sys.argv[2])
voice = sys.argv[3] if len(sys.argv) > 3 else "Kore"
only = set(sys.argv[4].split(",")) if len(sys.argv) > 4 else None
out.mkdir(parents=True, exist_ok=True)
key = os.environ["GEMINI_API_KEY"]
for line in src.read_text().splitlines():
    if not line.strip():
        continue
    n, text = line.split("\t", 1)
    if only and n not in only:
        continue
    for a, b in READING:
        text = text.replace(a, b)
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
    }
    res = None
    for model in MODELS:
        for attempt in range(4):
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                         data=json.dumps(body).encode(), headers={"content-type": "application/json", "x-goog-api-key": key})
            try:
                res = json.load(urllib.request.urlopen(req, timeout=180))
                break
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 503):
                    raise
                print(n, model, "混み合い", e.code, "待って再試行", file=sys.stderr)
                time.sleep(10 * (attempt + 1))
        if res:
            break
    if not res:
        sys.exit(f"{n}: 無料枠の上限などで合成できませんでした。時間をおいて、この番号だけ作り直してください")
    part = res["candidates"][0]["content"]["parts"][0]["inlineData"]
    pcm = out / f"{n}.pcm"
    pcm.write_bytes(base64.b64decode(part["data"]))
    rate = 24000
    if "rate=" in part.get("mimeType", ""):
        rate = int(part["mimeType"].split("rate=")[1].split(";")[0])
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", str(pcm), str(out / f"{n}.aiff")], check=True)
    pcm.unlink()
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out / f"{n}.aiff")], capture_output=True, text=True).stdout.strip()
    print(n, voice, model, round(float(dur), 1))
