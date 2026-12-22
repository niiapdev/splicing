# -*- coding: utf-8 -*-
import sys, numpy as np, subprocess, json
msg = sys.argv[1] if len(sys.argv) > 1 else r'D:\splicing\out\msg_1797833478'
def dec(path, rate=48000):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-vn', '-ac', '1', '-ar', str(rate), '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()
a = dec(msg + r'\audio.wav')
m = dec(msg + r'\master.wav')
print('len audio', len(a), 'len master', len(m), 'maxabs audio', float(np.abs(a).max()), 'master', float(np.abs(m).max()))
for name, x in (('audio', a), ('master', m)):
    d = np.abs(np.diff(x.astype(np.float64)))
    top = np.argsort(d)[-8:][::-1]
    print(name, 'max jump', d[top[0]], 'at', [(int(i), round(float(d[i]), 4)) for i in top])
    print('  at 13221 context', [round(float(v), 3) for v in x[13215:13228]])
    rms = lambda s: float(np.sqrt(np.mean(x[s:s+2400]**2)))
    print('  local RMS around 13221 (ms):', [round(rms(13221+k*1200)*1000, 1) for k in range(-3, 4)])
# compare master vs audio scaled in 10ms blocks
n = min(len(a), len(m)) // 480
for blk in range(max(0, 13221 // 480 - 3), 13221 // 480 + 4):
    xa = a[blk*480:(blk+1)*480]; xm = m[blk*480:(blk+1)*480]
    print('block', blk, 'audio rms', round(float(np.sqrt(np.mean(xa**2))), 4), 'master rms', round(float(np.sqrt(np.mean(xm**2))), 4), 'ratio', round(float(np.sqrt(np.mean(xm**2)) / (np.sqrt(np.mean(xa**2)) + 1e-9)), 2))
