# -*- coding: utf-8 -*-
import numpy as np, subprocess, itertools, glob
files = [r'D:\splicing\out\qc\sandbox\19427324005040.mp4'] + [rf'D:\splicing\out\qc\sandbox\tts_{x}.mp4' for x in 'abcd']
def head(path, sr=16000, dur=15):
    r = subprocess.run(['ffmpeg','-v','error','-t',str(dur),'-i',path,'-vn','-ac','1','-ar',str(sr),'-f','s16le','-'], capture_output=True)
    return np.frombuffer(r.stdout, np.int16).astype(np.float32)/32768.0
def sig(x, sr=16000):
    n_fft, hop = 512, 256
    nfr = 1 + (len(x)-n_fft)//hop
    idx = np.arange(n_fft)[None,:] + hop*np.arange(nfr)[:,None]
    fr = x[idx]
    rms = np.sqrt(np.mean(fr*fr, axis=1)+1e-12)
    thr = max(0.004, 0.25*float(np.percentile(rms,95)))
    sel = rms > thr
    frs = fr[sel]
    win = np.hanning(n_fft).astype(np.float32)
    spec = np.abs(np.fft.rfft(frs*win, axis=1))**2
    freqs = np.fft.rfftfreq(n_fft, 1.0/sr)
    edges = np.geomspace(100.0, 7000.0, 25)
    bands = np.array([float(np.mean(spec[:, (freqs>=edges[i])&(freqs<edges[i+1])])) if ((freqs>=edges[i])&(freqs<edges[i+1])).any() else 1e-12 for i in range(24)])
    lv = np.log10(bands+1e-12).astype(np.float64)
    lv = lv - lv.mean()
    lv = lv/(np.linalg.norm(lv)+1e-9)
    # pitch via autocorrelation on selected frames
    f0s = []
    lag_lo, lag_hi = int(sr/350), int(sr/70)
    for f in frs[::2]:
        f0 = f - f.mean()
        e = float(np.dot(f0,f0))
        if e < 1e-6: continue
        ac = np.correlate(f0, f0, 'full')[n_fft-1:]
        ac = ac/ (ac[0]+1e-12)
        seg = ac[lag_lo:lag_hi]
        if len(seg)==0: continue
        k = int(np.argmax(seg)) + lag_lo
        if ac[k] > 0.45: f0s.append(sr/k)
    f0 = float(np.median(f0s)) if f0s else 0.0
    # pitch histogram soft bins log-spaced 80..350 Hz, 6 bins
    edges2 = np.geomspace(80.0, 350.0, 7)
    ph = np.zeros(6)
    if f0>0:
        c = np.log(f0); lo=np.log(edges2[:-1]); hi=np.log(edges2[1:])
        for i in range(6):
            if lo[i] <= c <= hi[i]:
                t = (c-lo[i])/(hi[i]-lo[i]+1e-12)
                ph[i] = 1-t; ph[min(5,i+1)] += t
        if ph.sum()==0: ph[-1]=1
    ph = ph/(np.linalg.norm(ph)+1e-9)
    v = np.concatenate([lv, ph*np.sqrt(1.5)])
    v = v/(np.linalg.norm(v)+1e-9)
    return v, f0, int(sel.sum()), len(f0s)
sigs = {}
for f in files:
    x = head(f)
    v, f0, nfr, nf0 = sig(x)
    sigs[f] = v
    print(f.split('\\')[-1], 'f0', round(f0,1), 'frames', nfr, 'f0frames', nf0, 'lv-norm', round(float(np.linalg.norm(v[:24])),3))
for f1,f2 in itertools.combinations(files,2):
    print('cos', f1.split('\\')[-1], f2.split('\\')[-1], round(float(np.dot(sigs[f1], sigs[f2])),3))
