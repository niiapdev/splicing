# -*- coding: utf-8 -*-
import sys, wave, numpy as np
import importlib.util, os
os.environ['QWN_ROOT'] = r'D:\splicing\out\qc\sandbox'
os.environ['QWN_OUT'] = r'D:\splicing\out\qc\sandbox\out'
os.environ['QWN_DB'] = r'D:\splicing\out\qc\sandbox\voice.db'
spec = importlib.util.spec_from_file_location('q', r'D:\splicing\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
msg = sys.argv[1] if len(sys.argv) > 1 else r'D:\splicing\out\msg_1797833990'
x, sr = q._read_wav_float(msg + r'\audio.wav')
j = int(sys.argv[2]) if len(sys.argv) > 2 else 105523
print('len', len(x), 'sr', sr, 'global max jump', float(np.abs(np.diff(x)).max()))
print('samples', [(i, round(float(x[i]), 4)) for i in range(j - 8, j + 9)])
print('diffs', [(i, round(float(x[i + 1] - x[i]), 4)) for i in range(j - 8, j + 8)])
w = np.abs(np.diff(x[j - 480:j + 481]))
print('local |d| percentiles 50/90/99/max', [round(float(np.percentile(w, p)), 4) for p in (50, 90, 99, 100)])
# widen window
for ms in (10, 20, 50):
    k = ms * 48
    w = np.abs(np.diff(x[j - k:j + k + 1]))
    print(f'+-{ms}ms median', round(float(np.median(w)), 4), 'p95', round(float(np.percentile(w, 95)), 4), 'max', round(float(w.max()), 4))
