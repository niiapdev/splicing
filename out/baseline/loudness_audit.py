import importlib.util, numpy as np, pyloudnorm as pyln
from pathlib import Path
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
msg = Path(r'out\baseline\sandbox\out\msg_1797830278')
lines=(msg/'plan.txt').read_text(encoding='utf-8').splitlines(); i=0; vals=[]; peaks=[]
while i<len(lines):
    if not lines[i].strip() or lines[i].startswith('MISSING'): i+=1; continue
    k,ph,n=lines[i].split('\t')[:3]; n=int(n); segs=[]
    for j in range(n):
        i+=1; a,b,f=lines[i].strip().split('\t'); segs.append((f,float(a),float(b)))
    y=q.process_audio_item(segs,k)
    if y is None or len(y)<q.SR*0.12: continue
    rms=float(np.sqrt(np.mean(y.astype(float)**2))); pk=float(np.abs(y).max())
    meter=pyln.Meter(q.SR)
    if len(y) >= int(0.4*q.SR):
        try: l=meter.integrated_loudness(y.astype(float))
        except Exception: l=float('nan')
    else:
        l=float('nan')
    vals.append((ph, len(y)/q.SR, rms, pk, l)); i+=1
import math
ls=[v[4] for v in vals if not math.isnan(v[4])]
print('items', len(vals), 'rms all ~0.09; peak max', round(max(v[3] for v in vals),3))
print('LUFS measurable items', len(ls), 'min', round(min(ls),2), 'max', round(max(ls),2), 'range', round(max(ls)-min(ls),2), 'std', round(float(np.std(ls)),2))
for v in sorted(vals, key=lambda x: (math.isnan(x[4]), x[4]))[:6]: print('  lowLUFS', v[0], round(v[1],3), 'rms', round(v[2],4), 'LUFS', None if math.isnan(v[4]) else round(v[4],2))
for v in sorted(vals, key=lambda x: -x[4] if not math.isnan(x[4]) else 0)[:6]: print('  highLUFS', v[0], round(v[1],3), 'rms', round(v[2],4), 'LUFS', None if math.isnan(v[4]) else round(v[4],2))
print('short items (<0.4s, pyloudnorm undefined):', sum(1 for v in vals if math.isnan(v[4])))
