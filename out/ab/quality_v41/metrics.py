# -*- coding: utf-8 -*-
"""Сводные метрики A/B v4.1: локальное воспроизведение текста AniSub на voice.db (1 исходник)."""
import json, subprocess, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "out" / "ab" / "quality_v41"
CASES = {
    "orig": OUT / "orig",
    "v4_old": OUT / "v4_old",
    "v41": OUT / "v41",
    "server_result_v4": OUT / "server_result_v4",
}

def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_entries",
                        "format=duration,size:stream=codec_type,codec_name,width,height,nb_frames,sample_rate,channels,duration",
                        str(p)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return json.loads(r.stdout or "{}")

def cuts(p):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-an", "-vf", "fps=30,scale=64:36",
                        "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8).astype(np.float32)
    n = len(a) // (64 * 36)
    F = a[: n * 2304].reshape(n, 2304)
    d = np.mean(np.abs(np.diff(F, axis=0)), axis=1)
    c = np.where(d > 16)[0] + 1
    seg = np.diff(np.r_[0, c / 30.0, n / 30.0])
    return {"frame_diffs": n, "cuts": int(len(c)), "median_shot_s": round(float(np.median(seg)), 3),
            "min_shot_s": round(float(np.min(seg)), 3), "max_shot_s": round(float(np.max(seg)), 3)}

def parse_plan(d):
    pj = d / "plan.json"
    if pj.exists():
        j = json.loads(pj.read_text(encoding="utf-8"))
        items = j["items"]
        kinds = {}
        for it in items:
            k = it["kind"].split("(")[0].split("×")[0]
            kinds[k] = kinds.get(k, 0) + 1
        sp = [it for it in items if it["kind"].startswith("splice")]
        return {"items": len(items), "subclips": len(j.get("subclips", [])), "joints": len(j.get("joints", [])),
                "kinds": kinds, "splice_items": len(sp),
                "splice_pieces": [len(it["segs"]) for it in sp],
                "token_coverage": "%d/%d" % (len(j.get("plan_tokens", [])), len(j.get("input_tokens", []))),
                "skipped": j.get("skipped", []), "total_frames": j.get("total_frames"),
                "total_duration_s": round(j.get("total_duration", 0), 3),
                "items_detail": [{"text": it["text"], "kind": it["kind"],
                                  "segs": [[round(s["a"], 3), round(s["b"], 3)] for s in it["segs"]]}
                                 for it in items]}
    txt = (d / "plan.txt").read_text(encoding="utf-8").splitlines()
    items = [l for l in txt if l and not l.startswith(" ") and "\t" in l and "MISSING" not in l]
    pieces = [l for l in txt if l.startswith("  ")]
    miss = [l for l in txt if l.startswith("MISSING")]
    skipped = [x.strip() for x in miss[0].split(":", 1)[1].split(",")] if miss else []
    kinds = {}
    sp = []
    for l in items:
        k, text, n = l.split("\t")[:3]
        kinds[k.split("×")[0].split("(")[0]] = kinds.get(k.split("×")[0].split("(")[0], 0) + 1
        if k.startswith("splice"):
            sp.append(int(n))
    return {"items": len(items), "subclips": len(items), "joints": len(pieces) - len(items),
            "kinds": kinds, "splice_items": len(sp), "splice_pieces": sp,
            "token_coverage": "%d/%d" % (62 - len(skipped), 62), "skipped": skipped,
            "items_detail": items}

ws = json.loads((OUT / "whisper_summary.json").read_text(encoding="utf-8"))
res = {"input_text_file": "out/ab/quality_v41/input_text.txt", "input_tokens": 62,
       "db": "voice.db (54 слова, 1 файл 19427324005040.mp4)", "cases": {}}
for name, d in CASES.items():
    vp = (d / "result.mp4")
    pr = probe(vp)
    streams = {s["codec_type"]: s for s in pr.get("streams", [])}
    rec = {"video": str(vp.relative_to(ROOT)).replace("\\", "/"),
           "plan": parse_plan(d) if name != "server_result_v4" else None,
           "probe": {"duration_s": round(float(pr.get("format", {}).get("duration", 0)), 3),
                     "size_bytes": int(pr.get("format", {}).get("size", 0)),
                     "video_duration_s": float(streams.get("video", {}).get("duration", 0)),
                     "audio_duration_s": float(streams.get("audio", {}).get("duration", 0)),
                     "video_frames": int(streams.get("video", {}).get("nb_frames", 0))},
           "cuts": cuts(vp)}
    if name in ws:
        rec["whisper"] = {"n_words": ws[name]["n_words"], "text": ws[name]["text"]}
    res["cases"][name] = rec
(OUT / "metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
for name, rec in res["cases"].items():
    pl = rec["plan"]
    print(name, "| items", pl and pl["items"], "subclips", pl and pl["subclips"], "splice", pl and (pl["splice_items"], pl["splice_pieces"]),
          "| dur", rec["probe"]["duration_s"], "frames", rec["probe"]["video_frames"], "cuts", rec["cuts"]["cuts"],
          "med_shot", rec["cuts"]["median_shot_s"], "| whisper words", rec.get("whisper", {}).get("n_words"))
