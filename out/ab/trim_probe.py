# -*- coding: utf-8 -*-
"""A/B energy_trim: (A) тихий фрикатив; (B_real) реальная TTS-речь в музыке."""
import importlib.util, json, os, subprocess, sys, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
AB = ROOT / 'out' / 'ab'
sys.path.insert(0, str(ROOT))
os.environ['QWN_ROOT'] = str(ROOT / 'out' / 'qc' / 'sandbox')
os.environ['QWN_OUT'] = str(ROOT / 'out' / 'qc' / 'sandbox' / 'out')
os.environ['QWN_DB'] = str(ROOT / 'out' / 'qc' / 'sandbox' / 'voice.db')
spec = importlib.util.spec_from_file_location('q', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
bspec = importlib.util.spec_from_file_location('qb', str(ROOT / 'out' / 'baseline' / 'sandbox' / 'qqqf.py'))
qb = importlib.util.module_from_spec(bspec); bspec.loader.exec_module(qb)
SR = 48000

def save_wav(x, path, sr=SR):
    y = np.round(np.clip(np.asarray(x, dtype=np.float64), -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())

def dec(path, sr=SR):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()

def music(d, rms=0.02, seed=3):
    tt = np.arange(int(d * SR)) / SR
    x = (np.sin(2 * np.pi * 220 * tt) + 0.6 * np.sin(2 * np.pi * 277.18 * tt) +
         0.4 * np.sin(2 * np.pi * 329.63 * tt) + 0.25 * np.sin(2 * np.pi * 440 * tt + 0.7))
    # мягкий ритм 2 Гц
    x *= (0.8 + 0.2 * np.sin(2 * np.pi * 2.0 * tt))
    return (x / (np.sqrt(np.mean(x ** 2)) + 1e-9) * rms).astype(np.float32)

trim = AB / 'trim'; trim.mkdir(parents=True, exist_ok=True)
# --- A: фрикатив (из аудита, синтетика)
z = np.load(ROOT / 'out' / 'baseline' / 'energy_trim_cases.npz')
a = z['a'].astype(np.float32)
before_a = qb.energy_trim(a).astype(np.float32)
after_a = q.energy_trim(a).astype(np.float32)
save_wav(a, trim / 'case_a_input.wav')
save_wav(before_a, trim / 'case_a_before.wav')
save_wav(after_a, trim / 'case_a_after.wav')
fr_in, fr_before, fr_after = len(a) / 48, max(0.0, (len(before_a) - int(0.30 * SR)) / 48), max(0.0, (len(after_a) - int(0.30 * SR)) / 48)
print('A fricative: input', fr_in, 'before kept', fr_before, 'after kept', fr_after)

# --- B_real: реальная TTS-речь «собрались здесь чтобы сказать» + музыка 0.5+0.5
speech_full = dec(ROOT / 'out' / 'fixtures' / 'tts_c.wav')
seg = speech_full[int(4.83 * SR):int(7.44 * SR)].copy()
m_in = music(0.5); m_out = music(0.5, seed=4)
fixture = np.concatenate([m_in, seg, m_out]).astype(np.float32)
save_wav(fixture, trim / 'case_b_real_input.wav')
before_b = qb.energy_trim(fixture).astype(np.float32)
after_b = q.energy_trim(fixture).astype(np.float32)
save_wav(before_b, trim / 'case_b_real_before.wav')
save_wav(after_b, trim / 'case_b_real_after.wav')
print('B_real len input', round(len(fixture) / SR, 3), 'before', round(len(before_b) / SR, 3),
      'after', round(len(after_b) / SR, 3), 'speech true bounds', 0.5, 0.5 + len(seg) / SR)
# границы речи в after: сравним с исходным сегментом по корреляции (найдём сдвиг)
n = len(after_b); xc = seg - seg.mean(); yc = after_b - after_b.mean()
corr = np.correlate(after_b, seg, 'valid') if len(after_b) >= len(seg) else None
if corr is not None:
    k = int(np.argmax(corr)); print('after: best speech start in output (s)', round(k / SR, 3), 'speech kept ms', len(seg) / 48, 'extra before ms', round(k / 48, 1), 'extra after ms', round((n - k - len(seg)) / 48, 1))
# VAD probs on fixture and speech positions
probs = q._vad_probs(fixture, SR)
if probs is not None:
    sp = np.where(probs > 0.5)[0]
    print('VAD frames', len(probs), 'speech frames', int(len(sp)), 'first/last s', round(sp[0] * 512 / 16000, 3) if len(sp) else None, round((sp[-1] + 1) * 512 / 16000, 3) if len(sp) else None)
# baseline same fixture RMS/music kept
print('before B first 100ms rms', round(float(np.sqrt(np.mean(before_b[:4800] ** 2))), 4), 'input first 100ms rms', round(float(np.sqrt(np.mean(fixture[:4800] ** 2))), 4))
# ASR
for nm, x in (('input', fixture), ('before', before_b), ('after', after_b)):
    p = trim / f'_asr_{nm}.wav'; save_wav(x, p)
    print('ASR', nm, ' '.join(q.run_vosk_file(p, sr=16000)))
# C: синтетика B (музыка+синт.речь+музыка) — честный фолбэк VAD
b = z['b'].astype(np.float32)
yb_before = qb.energy_trim(b); yb_after = q.energy_trim(b)
save_wav(b, trim / 'case_c_synth_input.wav'); save_wav(yb_before, trim / 'case_c_synth_before.wav'); save_wav(yb_after, trim / 'case_c_synth_after.wav')
print('C synthetic: input ms', len(b) / 48, 'before ms', len(yb_before) / 48, 'after ms', len(yb_after) / 48, '(ожидается: VAD не видит синтетику -> фолбэк не трогает)')
