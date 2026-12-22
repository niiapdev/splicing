import importlib.util, wave, sys, numpy as np
from pathlib import Path
qspec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(qspec); qspec.loader.exec_module(q)
msg = Path(sys.argv[1])
# recompute splice parts for first plan item (splice x2)
lines = (msg/'plan.txt').read_text(encoding='utf-8').splitlines()
parts = []; kinds = []
i = 0
while i < len(lines):
    if not lines[i].strip() or lines[i].startswith('MISSING'): i += 1; continue
    kind, ph, n = lines[i].split('\t')[:3]; n = int(n); segs = []
    for j in range(n):
        i += 1; a,b,f = lines[i].strip().split('\t'); segs.append((f,float(a),float(b)))
    kinds.append((kind,ph,segs)); i += 1

for idx, (kind, ph, segs) in enumerate(kinds[:3]):
    print('ITEM', idx, kind, ph, segs)
    if kind.startswith('splice') and len(segs) > 1:
        ys = []
        for f,a,b in segs:
            x = q.decode_audio(f,a,b); xt = q.energy_trim(x); xn = q.rms_normalize(xt); ys.append(xn)
            print('  piece raw_len', len(x), 'trim_len', len(xt), 'norm_len', len(xn), 'peak', round(float(np.abs(xn).max()),4), 'rms', round(float(np.sqrt(np.mean(xn.astype(float)**2))),4), 'dc', round(float(xn.mean()),5), 'first', round(float(xn[0]),5), 'last', round(float(xn[-1]),5), 'clip_samples', int((np.abs(xn)>=0.9899).sum()))
        y = np.concatenate(ys); yf = q.fade_edges(y)
        for k in range(len(ys)-1):
            j = sum(len(x) for x in ys[:k+1])
            step = abs(float(yf[j]) - float(yf[j-1]))
            local = np.abs(np.diff(yf[max(0,j-240):j+240]))
            allstep = np.abs(np.diff(yf))
            print(f'  JOINT {k} at sample {j}: |y[j]-y[j-1]|={step:.5f} ({20*np.log10(step+1e-12):.1f} dBFS step) local_max={local.max():.5f} local_median={np.median(local):.6f} global_p99.9={np.percentile(allstep,99.9):.5f} global_max={allstep.max():.5f} ratio_to_local_med={step/(np.median(local)+1e-12):.1f}')
# analyze saved wav
with wave.open(str(msg/'audio.wav')) as w:
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)/32768.0
print('WAV len', len(x), 'max_abs', np.abs(x).max(), 'at_32767', int((np.abs(x)>=32767/32768).sum()), 'diff_max', np.abs(np.diff(x)).max())
d = np.abs(np.diff(x)); top = np.argsort(d)[-10:][::-1]
print('top diffs:', [(int(i), round(float(d[i]),4), round(i/48000,4)) for i in top])
