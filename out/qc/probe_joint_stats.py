# -*- coding: utf-8 -*-
import sys, wave, numpy as np
def read_wav(path):
    with wave.open(path, 'rb') as w:
        sr = w.getframerate(); n = w.getnframes(); sw = w.getsampwidth(); raw = w.readframes(n)
    x = np.frombuffer(raw, '<i2').astype(np.float64) / 32768.0 if sw == 2 else np.frombuffer(raw, '<f4').astype(np.float64)
    return x, sr
def stats(x, j, sr=48000, ms=10):
    k = int(ms * sr / 1000)
    jump = abs(float(x[j] - x[j - 1]))
    loc = np.abs(np.diff(x[j - k:j + k + 1]))
    return {'sample': j, 'jump': round(jump, 5), 'med': round(float(np.median(loc)), 5),
            'p90': round(float(np.percentile(loc, 90)), 5), 'p95': round(float(np.percentile(loc, 95)), 5),
            'p99': round(float(np.percentile(loc, 99)), 5), 'max': round(float(loc.max()), 5),
            'ratio_med': round(jump / (float(np.median(loc)) + 1e-12), 2),
            'ratio_p95': round(jump / (float(np.percentile(loc, 95)) + 1e-12), 2)}
xb, srb = read_wav(r'D:\splicing\out\baseline\sandbox\out\msg_1797830578\audio.wav')
print('baseline splice audio len', len(xb))
for j in (12960, 14681):
    print(' BEFORE', stats(xb, j))
xr, srr = read_wav(r'D:\splicing\out\msg_1797833990\audio.wav')
print('root demo fixed')
for j in (10223, 13221, 27658, 62293, 71052, 79424, 105523, 114281):
    print(' AFTER ', stats(xr, j))
xa, sra = read_wav(r'D:\splicing\out\ab\splice\after\audio.wav')
import json
p = json.load(open(r'D:\splicing\out\ab\splice\after\plan.json', encoding='utf-8'))
print('splice after joints', p['joints'], 'len', len(xa))
for jt in p['joints']:
    print(' AFTER splice', stats(xa, jt['sample']))
