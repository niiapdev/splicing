# -*- coding: utf-8 -*-
import sys, numpy as np, subprocess
msg = sys.argv[1] if len(sys.argv) > 1 else r'D:\splicing\out\msg_1797833478'
def dec(path):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()
a = dec(msg + r'\audio.wav'); m = dec(msg + r'\master.wav')
n = min(len(a), len(m))
seg = slice(48000, 48000 + 48000)  # 1..2 s
x = a[seg]
best = None
for lag in range(-600, 601):
    y = m[48000 + lag: 96000 + lag]
    if len(y) != len(x): continue
    c = float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
    if best is None or c > best[0]: best = (c, lag)
print('best corr audio vs master', best)
# gain ratio at best lag
print('len a', len(a), 'len m', len(m))
# test small pure tone through chain to see latency
