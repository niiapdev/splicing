import sqlite3, numpy as np
from pathlib import Path
con = sqlite3.connect(r'out\baseline\sandbox\voice.db')

def parse_plan(msg):
    out=[]; lines=(Path(msg)/'plan.txt').read_text(encoding='utf-8').splitlines(); i=0
    while i<len(lines):
        if not lines[i].strip() or lines[i].startswith('MISSING'): i+=1; continue
        k,ph,n=lines[i].split('\t')[:3]; n=int(n); segs=[]
        for j in range(n):
            i+=1; a,b,f=lines[i].strip().split('\t'); segs.append((f,float(a),float(b)))
        out.append((k,ph,segs)); i+=1
    return out

for msg in [r'out\baseline\sandbox\out\msg_1797830278', r'out\baseline\sandbox\out\msg_1797830195', r'out\baseline\sandbox\out\msg_1797830578']:
    print('PLAN', msg)
    for k,ph,segs in parse_plan(msg):
        if k!='phrase': continue
        f,a,b=segs[0]; ws=ph.split()
        rows=con.execute("select w,a,b from words where file=? and a>=? and b<=? order by a",(f,a-0.002,b+0.002)).fetchall()
        gaps=[rows[i+1][1]-rows[i][2] for i in range(len(rows)-1)]
        print(f'  {ph!r} [{a:.2f},{b:.2f}] dur={b-a:.2f} rows={[(w,round(x,2),round(y,2)) for w,x,y in rows]} gaps={[round(g,3) for g in gaps]} maxgap={max(gaps) if gaps else 0:.3f}')

# duplicate rounded keys in DB
rows=con.execute("select w,file,a,b from words").fetchall()
from collections import defaultdict
d=defaultdict(list)
for w,f,a,b in rows: d[(f,round(a,2),round(b,2))].append((w,a,b))
coll=[(k,v) for k,v in d.items() if len(v)>1]
print('ROUNDED_KEY_COLLISIONS', len(coll), 'of', len(rows), 'rows; sample:', coll[:5])
# Rows whose true sample keys differ but rounded equal
print('DISTINCT true segments', len({(f,int(round(a*48000)),int(round(b*48000))) for w,f,a,b in rows}), 'rounded keys', len(d))
