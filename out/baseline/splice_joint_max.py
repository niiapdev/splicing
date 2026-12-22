import importlib.util, sqlite3, numpy as np
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
con = sqlite3.connect(r'out\baseline\sandbox\voice.db')
def pieces(word):
    out=[]
    for f,a,b,conf in con.execute("select file,a,b,conf from words where w=? order by conf desc",(word,)):
        x=q.decode_audio(f,a,b); xt=q.energy_trim(x)
        if len(xt)<q.SR*0.05: continue
        xn=q.rms_normalize(xt); out.append((f,a,b,xn))
    return out
for pair in [('да','и'),('и','да'),('все','хорошо'),('я','сказал'),('до','свидания')]:
    A=pieces(pair[0]); B=pieces(pair[1]); best=(0,None)
    for fa,aa,ba,xa in A:
        for fb,ab,bb,xb in B:
            step=abs(float(xb[0])-float(xa[-1]))
            if step>best[0]: best=(step,(fa,aa,ba,float(xa[-1]),fb,ab,bb,float(xb[0])))
    print(pair, 'candidates', len(A), len(B), 'worst_step', round(best[0],4), best[1])
