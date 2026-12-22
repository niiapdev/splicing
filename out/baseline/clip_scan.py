import importlib.util, sqlite3, numpy as np
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
con = sqlite3.connect(r'out\baseline\sandbox\voice.db')
rows = con.execute("select w,file,a,b from words order by conf desc").fetchall()
peaks=[]; clipped=[]
for w,f,a,b in rows:
    x=q.decode_audio(f,a,b); xt=q.energy_trim(x)
    if len(xt)<q.SR*0.12: continue
    r=float(np.sqrt(np.mean(xt.astype(np.float64)**2)))+1e-9
    y=np.clip(xt*(q.TARGET_RMS/r),-0.99,0.99)
    pk=float(np.abs(xt*(q.TARGET_RMS/r)).max()); n=int((np.abs(xt*(q.TARGET_RMS/r))>0.99).sum())
    peaks.append((pk,n,w,a,b))
    if n: clipped.append((w,round(pk,3),n,round(a,2),round(b,2)))
peaks.sort(reverse=True)
print('max pre-clip peaks:', [(w,round(pk,3),n,round(a,2)) for pk,n,w,a,b in peaks[:10]])
print('clipped count rows:', len(clipped), clipped[:20])
