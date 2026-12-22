import json, subprocess, sys, wave, re
from pathlib import Path

msg = Path(sys.argv[1])

def probe(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
        "format=duration,start_time:stream=index,codec_type,start_time,duration,nb_frames,r_frame_rate,avg_frame_rate,time_base,channels,sample_rate",
        "-of", "json", str(p)], capture_output=True, text=True)
    return json.loads(r.stdout)

j = probe(msg / "result.mp4")
print("RESULT", msg.name, "fmt_dur", j["format"].get("duration"), "start", j["format"].get("start_time"))
for s in j["streams"]:
    print("  ", {k: s.get(k) for k in ("codec_type", "start_time", "duration", "nb_frames", "r_frame_rate", "avg_frame_rate", "time_base", "channels", "sample_rate")})
clips = sorted(msg.glob("v*.mp4"))
sum_dur = 0.0
frames = 0
starts = []
for c in clips:
    jc = probe(c)
    v = next(s for s in jc["streams"] if s["codec_type"] == "video")
    sum_dur += float(v["duration"]); frames += int(v["nb_frames"])
    starts.append((c.name, v.get("start_time"), v["duration"], v["nb_frames"]))
print("CLIPS", len(clips), "sum_clip_dur", round(sum_dur, 6), "sum_frames", frames, "sum_frames/30", round(frames / 30, 6))
for x in starts[:8]: print("  ", x)
print("  ...")
for x in starts[-4:]: print("  ", x)
with wave.open(str(msg / "audio.wav")) as w:
    print("WAV frames", w.getnframes(), "sr", w.getframerate(), "dur", w.getnframes() / w.getframerate())
