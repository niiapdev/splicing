# -*- coding: utf-8 -*-
import sys, numpy as np, subprocess, json
msg = sys.argv[1] if len(sys.argv) > 1 else r'D:\splicing\out\msg_1797833478'
def dec(path, extra=()):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'] + list(extra), capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()
m = dec(msg + r'\master.wav')
a = dec(msg + r'\result.mp4')
print('len master', len(m), 'len aac', len(a), 'diff', len(a) - len(m))
# coarse lag via correlation over first 5s
n = min(len(m), len(a), 48000 * 10)
best = None
for lag in range(-3000, 3001, 1):
    if lag >= 0:
        x = m[:n - lag]; y = a[lag:n]
    else:
        x = m[-lag:n]; y = a[:n + lag]
    if len(x) < 1000: continue
    # subsample for speed
    c = float(np.dot(x[::4], y[::4]) / (np.linalg.norm(x[::4]) * np.linalg.norm(y[::4]) + 1e-9))
    if best is None or c > best[0]: best = (c, lag)
print('coarse best corr', best)
plan = json.load(open(msg + r'\plan.json', encoding='utf-8'))
for j in plan['joints']:
    s = j['sample']
    print('joint', s, 'master jump', abs(float(m[s] - m[s - 1])), 'aac@-lag jump', abs(float(a[s - best[1]] - a[s - best[1] - 1])) if 0 <= s - best[1] < len(a) else None)
# look at max abs diff in aac around joint 13221
s = 13221
for lag in range(-40, 41):
    i = s + lag
    d = abs(float(a[i] - a[i - 1]))
    if d > 0.1:
        print('aac lag', lag, 'i', i, 'jump', round(d, 4), 'vals', round(float(a[i-2]),4), round(float(a[i-1]),4), round(float(a[i]),4), round(float(a[i+1]),4))
