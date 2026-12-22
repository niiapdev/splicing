# -*- coding: utf-8 -*-
"""QC базового (оригинального) стресс-ролика 34 клипа: дренграф, громкость,
клиппинг, ASR, покрытие, длина команды. Пишет out/qc/baseline_qc.json."""
import importlib.util, json, os, re, subprocess, sys, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('q', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)

MSG = ROOT / 'out' / 'baseline' / 'sandbox' / 'out' / 'msg_1797833180'
EXPECTED = (ROOT / 'out' / 'qc' / 'stress_text.txt').read_text(encoding='utf-8').split()
RES = MSG / 'result.mp4'

# 1) ffprobe
pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-of', 'json', '-show_entries',
    'format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,time_base,start_time,duration,nb_frames,sample_rate,channels,bit_rate',
    str(RES)], capture_output=True, text=True, encoding='utf-8').stdout)
vs = next(s for s in pr['streams'] if s['codec_type'] == 'video')
as_ = next(s for s in pr['streams'] if s['codec_type'] == 'audio')
out = {'msg_dir': str(MSG), 'files': sorted(p.name for p in MSG.iterdir())}
out['video'] = {k: vs.get(k) for k in ('codec_name', 'width', 'height', 'r_frame_rate', 'avg_frame_rate', 'time_base', 'start_time', 'duration', 'nb_frames', 'bit_rate')}
out['audio'] = {k: as_.get(k) for k in ('codec_name', 'sample_rate', 'channels', 'start_time', 'duration', 'bit_rate')}
out['container'] = {'duration': float(pr['format']['duration']), 'size_bytes': int(pr['format']['size'])}

# 2) loudness / true peak
out['loudness'] = {'result': q.measure_ebur128(RES), 'master': None}

# 3) clipping
y = q._decode_float_native(RES)
y = y[::1]
clip = {'result_max_abs': round(float(np.max(np.abs(y))), 6), 'result_samples': int(len(y)),
        'result_clipped_samples_ge_0.9999': int(np.sum(np.abs(y) >= 0.9999)),
        'result_clipped_samples_ge_0.999': int(np.sum(np.abs(y) >= 0.999))}
wx, wsr = q._read_wav_float(MSG / 'audio.wav')
clip.update({'wav_max_abs': round(float(np.max(np.abs(wx))), 6),
             'wav_clipped_samples_ge_0.9999': int(np.sum(np.abs(wx) >= 0.9999)),
             'wav_samples': int(len(wx)), 'wav_sr': int(wsr), 'wav_duration': round(len(wx) / float(wsr), 6),
             'wav_exact_int16_max': int(round(float(np.max(np.abs(wx))) * 32768))})
out['clipping'] = clip

# 4) ASR + LCS
got = q.run_vosk_file(RES)
lcs, matched, _ = q._lcs_match(EXPECTED, got)
mset = set(matched)
out['asr_roundtrip'] = {'enabled': True, 'expected_words': len(EXPECTED), 'recognized_words': len(got),
                        'lcs': int(lcs), 'match_rate': round(lcs / max(1, len(EXPECTED)), 4),
                        'asr_text': ' '.join(got),
                        'expected_not_matched': [EXPECTED[i] for i in range(len(EXPECTED)) if i not in mset]}

# 5) coverage: parse plan.txt
plan_lines = (MSG / 'plan.txt').read_text(encoding='utf-8').splitlines()
plan_items, plan_tokens, i = [], [], 0
while i < len(plan_lines):
    ln = plan_lines[i]
    if not ln.strip() or ln.startswith('MISSING'):
        i += 1; continue
    kind, ph, n = ln.split('\t')[:3]
    segs = []
    for k in range(int(n)):
        i += 1
        a, b, f = plan_lines[i].strip().split('\t')
        segs.append((f, float(a), float(b)))
    plan_items.append((ph, segs, kind))
    plan_tokens += ph.split()
    i += 1
items = len(plan_items)
cov, _, _ = q._lcs_match(EXPECTED, plan_tokens)
out['coverage'] = {'input_tokens': len(EXPECTED), 'planned_tokens': len(plan_tokens),
                   'covered_tokens': int(cov), 'coverage': round(cov / max(1, len(EXPECTED)), 4),
                   'items': items, 'skipped': []}

# 6) drift: из готового drift_calc (границы клипов) — пересчёт по фактическим v*.mp4
clips = sorted(MSG.glob('v*.mp4'))
frames = []
for c in clips:
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                        'stream=nb_frames,start_time', '-of', 'json', str(c)], capture_output=True, text=True)
    st = json.loads(r.stdout)['streams'][0]
    frames.append((int(st['nb_frames']), float(st.get('start_time', 0) or 0)))
# аудио-длительности элементов из лога drift (перегенерируем тем же модулем)
bspec = importlib.util.spec_from_file_location('qb', str(ROOT / r'out\baseline\sandbox\qqqf.py'))
qb = importlib.util.module_from_spec(bspec); bspec.loader.exec_module(qb)
cum_a, cum_v, worst, series, sum_ad = 0.0, 0.0, 0.0, [], 0.0
for idx, ((ph, segs, kind), (nf, st)) in enumerate(zip(plan_items, frames)):
    ya = qb.process_audio_item(segs, kind)
    ad = 0.0 if ya is None else len(ya) / qb.SR
    sum_ad += ad
    gap = (qb.PHRASE_GAP_S if len(ph.split()) > 1 else qb.WORD_GAP_S) if idx < len(frames) - 1 else 0.0
    cum_a += ad + gap
    cum_v += nf / qb.FPS
    d = (cum_v - cum_a) * 1000.0
    series.append({'clip': idx + 1, 'text': ph, 'frames': nf, 'start_time': st,
                   'vid_end': round(cum_v, 4), 'aud_end': round(cum_a, 4), 'drift_ms': round(d, 2)})
    if abs(d) > abs(worst): worst = d
out['drift'] = {'max_abs_drift_ms': round(abs(worst), 3), 'worst_drift_ms': round(worst, 3),
                'end_drift_ms': round(series[-1]['drift_ms'], 3),
                'clips_with_start_time_gt0': int(sum(1 for nf, st in frames if st > 0.0005)),
                'n_clips': len(frames), 'sum_audio_items': round(sum_ad, 4), 'series': series}

# 7) длина финальной команды (как в оригинальном build)
cmd = ['ffmpeg', '-v', 'error', '-y']
for i in range(len(clips)):
    cmd += ['-i', str(MSG / f'v{i:04d}.mp4')]
cmd += ['-i', str(MSG / 'audio.wav')]
n = len(clips)
fv = ''.join(f'[{j}:v]' for j in range(n)) + f'concat=n={n}:v=1:a=0[v]'
af = 'loudnorm=I=-16.0:TP=-1.5:LRA=11'
cmd += ['-filter_complex', fv + f';[{n}:a]{af}[a]', '-map', '[v]', '-map', '[a]',
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-shortest', str(MSG / 'result.mp4')]
out['final_cmd'] = {'n_inputs': n + 1, 'chars': len(subprocess.list2cmdline(cmd)),
                    'windows_limit': 32767, 'video_encode_passes': 2}
# фиксированный вариант: concat-демпфер + copy
fc_cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', 'clips.txt', '-i', 'master.wav',
          '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '1',
          '-movflags', '+faststart', '-t', '55.3', 'result.mp4']
out['fixed_cmd_estimate'] = {'n_inputs': 2, 'chars': len(subprocess.list2cmdline(fc_cmd)),
                             'video_encode_passes': 1}
Path(ROOT / r'out\qc\baseline_qc.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: out[k] for k in ('video', 'audio', 'container', 'loudness', 'clipping', 'asr_roundtrip', 'coverage', 'final_cmd', 'fixed_cmd_estimate')}, ensure_ascii=False, indent=1))
print('drift', {k: out['drift'][k] for k in ('max_abs_drift_ms', 'worst_drift_ms', 'end_drift_ms', 'clips_with_start_time_gt0', 'n_clips')})
