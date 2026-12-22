import importlib.util, json, subprocess, sys
from pathlib import Path
import numpy as np

msg = Path(sys.argv[1]); base_py = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location('qbase', base_py)
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
SR = q.SR

# parse plan.txt written by baseline
plan = []
lines = (msg / 'plan.txt').read_text(encoding='utf-8').splitlines()
i = 0
while i < len(lines):
    if not lines[i].strip() or lines[i].startswith('MISSING'):
        i += 1; continue
    kind, ph, n = lines[i].split('\t')[:3]
    n = int(n); segs = []
    for j in range(n):
        i += 1
        a, b, f = lines[i].strip().split('\t')
        segs.append((f, float(a), float(b)))
    plan.append((ph, segs, kind)); i += 1

audio_durs = []
for ph, segs, kind in plan:
    y = q.process_audio_item(segs, kind)
    audio_durs.append(0.0 if y is None else len(y) / SR)
    print(f"{len(audio_durs):2d} {kind:16s} {ph[:32]:32s} audio={audio_durs[-1]:.4f}")

clips = sorted(msg.glob('v*.mp4'))
frames = []
for c in clips:
    r = subprocess.run(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=nb_frames','-of','csv=p=0',str(c)], capture_output=True, text=True)
    frames.append(int(r.stdout.strip()))
print('n_plan', len(plan), 'n_clips', len(clips))
print('sum_audio_items', sum(audio_durs), 'sum_gaps', sum((q.PHRASE_GAP_S if len(ph.split())>1 else q.WORD_GAP_S) for ph,_,_ in plan[:-1]))
print('wav_expected', sum(audio_durs) + sum((q.PHRASE_GAP_S if len(ph.split())>1 else q.WORD_GAP_S) for ph,_,_ in plan[:-1]))
print('sum_video_frames_s', sum(frames)/q.FPS)
cum_a = 0.0; cum_v = 0.0; max_d = 0.0
for idx, ((ph, segs, kind), ad, nf) in enumerate(zip(plan, audio_durs, frames)):
    gap = (q.PHRASE_GAP_S if len(ph.split()) > 1 else q.WORD_GAP_S) if idx < len(plan) - 1 else 0.0
    target = ad + gap
    cum_a += target
    cum_v += nf / q.FPS
    d = cum_v - cum_a
    if abs(d) > abs(max_d): max_d = d
    print(f"{idx:2d} frames={nf:3d} vid_end={cum_v:8.4f} aud_end={cum_a:8.4f} drift_ms={d*1000:8.2f} item_quant_ms={(nf/q.FPS-target)*1000:7.2f} '{ph[:24]}'")
print('MAX_ABS_DRIFT_MS', max_d * 1000, 'END_DRIFT_MS', (cum_v - cum_a) * 1000)
