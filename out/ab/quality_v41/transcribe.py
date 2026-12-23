# -*- coding: utf-8 -*-
"""Whisper-medium транскрипты для A/B v4.1 (диагностика разборчивости, не входит в qqqf.py)."""
import json, sys, time
from pathlib import Path
from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "out" / "ab" / "quality_v41"
CASES = {
    "orig": OUT / "orig" / "result.mp4",
    "v4_old": OUT / "v4_old" / "result.mp4",
    "v41": OUT / "v41" / "result.mp4",
    "server_result_v4": OUT / "server_result_v4" / "result.mp4",
}
model = WhisperModel("medium", device="cpu", compute_type="int8", local_files_only=True, cpu_threads=8)
res = {}
for name, f in CASES.items():
    if not f.exists():
        print("skip", name, f); continue
    t0 = time.time()
    segs, info = model.transcribe(str(f), language="ru", beam_size=5, vad_filter=False,
                                  word_timestamps=True, condition_on_previous_text=False)
    words, parts = [], []
    for s in segs:
        parts.append(s.text.strip())
        for w in (s.words or []):
            words.append({"w": w.word.strip(), "a": round(w.start, 2), "b": round(w.end, 2),
                          "p": round(w.probability, 3)})
    rec = {"file": str(f.relative_to(ROOT)).replace("\\", "/"), "text": " ".join(parts),
           "words": words, "n_words": len(words), "elapsed_s": round(time.time() - t0, 1)}
    res[name] = {k: rec[k] for k in ("file", "text", "n_words", "elapsed_s")}
    (OUT / f"whisper_{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, "->", rec["text"], flush=True)
(OUT / "whisper_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
