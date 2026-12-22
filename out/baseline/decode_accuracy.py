import subprocess, sys, numpy as np
from scipy.signal import correlate

SR = 48000

def full_decode(src):
    p = subprocess.run(['ffmpeg','-v','error','-i',src,'-vn','-ac','1','-ar',str(SR),'-f','f32le','-'], capture_output=True)
    return np.frombuffer(p.stdout, dtype=np.float32).astype(np.float64)

def seg_decode(src, a, b):
    p = subprocess.run(['ffmpeg','-v','error','-ss',f'{a:.4f}','-t',f'{b-a:.4f}','-i',src,'-vn','-ac','1','-ar',str(SR),'-f','f32le','-'], capture_output=True)
    return np.frombuffer(p.stdout, dtype=np.float32).astype(np.float64)

for src, tests in [
    (r'D:\splicing\19427324005040.mp4', [(0.42,1.11),(1.448,1.92),(5.4,5.88),(10.41,10.803),(29.76,30.12),(0.0,0.5)]),
    (r'D:\splicing\out\fixtures\tts_a.mp4', [(0.24,1.95),(2.88,4.95),(5.88,8.34),(13.11,14.67)]),
]:
    ref = full_decode(src)
    print('FILE', src, 'full_samples', len(ref), 'dur', len(ref)/SR)
    for a, b in tests:
        y = seg_decode(src, a, b)
        exp0 = int(round(a*SR)); expn = int(round((b-a)*SR))
        # search lag within +-2400 samples using correlation with ref segment
        best_lag = None; best_c = -1
        if len(y) > 100:
            m = min(len(y), int(0.4*SR))
            y0 = y[:m] - y[:m].mean()
            for lag in range(-2400, 2401, 1):
                p = exp0 + lag
                if p < 0 or p + m > len(ref): continue
                r = ref[p:p+m] - ref[p:p+m].mean()
                c = float(np.dot(y0, r) / (np.linalg.norm(y0)*np.linalg.norm(r)+1e-12))
                if c > best_c: best_c = c; best_lag = lag
        print(f'  [{a:.4f},{b:.4f}] len={len(y)} expected={expn} dlen={len(y)-expn:+d} lag_samples={best_lag} ({None if best_lag is None else round(best_lag/SR*1000,2)} ms) corr={best_c:.4f}')
