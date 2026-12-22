# -*- coding: utf-8 -*-
import importlib.util, numpy as np, subprocess, sqlite3, itertools, os, sys
sys.path.insert(0, r'D:\splicing')
spec = importlib.util.spec_from_file_location('q', r'D:\splicing\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
con = q.db(); q._load_corr_sig(con)
print('corr', {k.split('\\')[-1]: round(v*1000, 2) for k, v in q._SEEK_CORR.items()})
print('words v/vdohnovenie:', con.execute("select w,file,a,b,conf from words where w in ('в','вдохновение')").fetchall())
print('sig dims', {k.split('\\')[-1]: len(v) for k, v in q._SIG_DB.items()})
src = r'D:\splicing\out\qc\sandbox\19427324005040.mp4'
full = subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True).stdout
fx = np.frombuffer(full, np.float32)
for a, b in [(9.9, 10.31), (29.76, 30.12), (3.0, 3.5)]:
    x = q.decode_audio(src, a, b)
    i0 = int(round(a * 48000))
    seg = fx[i0:i0 + len(x)]
    # direct correlation at zero lag vs without corr
    y_no = q._decode_no_corr(src, a, b) if hasattr(q, '_decode_no_corr') else None
    c0 = float(np.dot(x[:len(seg)], seg) / (np.linalg.norm(x[:len(seg)]) * np.linalg.norm(seg) + 1e-9))
    # lag via max of normalized cross-correlation of short window
    xs = x[:4800]; best = None
    for lag in range(-800, 801):
        ii = i0 + lag
        s2 = fx[ii:ii + len(xs)]
        c = float(np.dot(xs, s2) / (np.linalg.norm(xs) * np.linalg.norm(s2) + 1e-9))
        if best is None or c > best[0]: best = (c, lag)
    print('seg', a, b, 'len', len(x), 'corr@0', round(c0, 4), 'best', round(best[0], 4), 'lag', best[1], 'ms', round(best[1] / 48, 2))
for f1, f2 in itertools.combinations(list(q._SIG_DB), 2):
    print('cos', f1.split('\\')[-1], f2.split('\\')[-1], round(float(np.dot(q._SIG_DB[f1], q._SIG_DB[f2])), 3))
# timing of VAD trim / processing on few items
import time
t0 = time.time(); n = 0
for w, f, a, b in con.execute("select w,file,a,b from words where file like '%tts_a%' limit 12"):
    y, bounds, parts = q.process_audio_item([(f, a, b)], 'word'); n += 1
print('process 12 items sec', round(time.time() - t0, 3), 'n', n)
for w, f, a, b in con.execute("select w,file,a,b from words where w='дела' order by file, a"):
    y, bounds, parts = q.process_audio_item([(f, a, b)], 'word')
    print('дела', f.split('\\')[-1], a, b, '->', round(len(y) / 48000, 3), 's; loudness in', round(float(q.k_loudness(q.decode_audio(f, a, b))), 2), 'out', round(float(q.k_loudness(y)), 2), 'peak', round(float(np.abs(y).max()), 3))
