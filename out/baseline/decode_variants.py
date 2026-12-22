import subprocess, numpy as np
SR = 48000
src = r'D:\splicing\19427324005040.mp4'

def dec(args):
    return np.frombuffer(subprocess.run(['ffmpeg','-v','error']+args+['-vn','-ac','1','-ar',str(SR),'-f','f32le','-'], capture_output=True).stdout, dtype=np.float32).astype(np.float64)

ref = dec(['-i', src])
print('full len', len(ref), len(ref)/SR)
a, b = 0.42, 1.11; d = b-a; exp0 = round(a*SR); expn = round(d*SR)
variants = {
 'baseline -ss a -t d -i': ['-ss',f'{a:.4f}','-t',f'{d:.4f}','-i',src],
 'input-seek -ss a -i -t d': ['-ss',f'{a:.4f}','-i',src,'-t',f'{d:.4f}'],
 'output-seek -i -ss a -t d': ['-i',src,'-ss',f'{a:.4f}','-t',f'{d:.4f}'],
 'input-seek -ss a -i -to b': ['-ss',f'{a:.4f}','-i',src,'-to',f'{b:.4f}'],
 'accurate -ss a -accurate_seek -i -t d': ['-ss',f'{a:.4f}','-accurate_seek','-i',src,'-t',f'{d:.4f}'],
 'no-seek -i -af atrim': ['-i',src,'-af',f'atrim=start={a}:end={b}','-t',f'{d:.4f}'],
}
for name, args in variants.items():
    y = dec(args)
    best_lag, best_c = None, -1
    m = min(len(y), int(0.4*SR))
    y0 = y[:m]-y[:m].mean()
    for lag in range(-3000, 3001):
        p = exp0+lag
        if p < 0 or p+m > len(ref): continue
        r = ref[p:p+m]-ref[p:p+m].mean()
        c = float(np.dot(y0,r)/(np.linalg.norm(y0)*np.linalg.norm(r)+1e-12))
        if c > best_c: best_c, best_lag = c, lag
    print(f'{name:42s} len={len(y):6d} exp={expn} dlen={len(y)-expn:+5d} lag={best_lag:+5d} ({best_lag/SR*1000:+6.2f} ms) corr={best_c:.4f}')
