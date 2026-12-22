# -*- coding: utf-8 -*-
import hashlib, json, os, sqlite3
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
out = {}
src = str(ROOT / '19427324005040.mp4')
copy = str(ROOT / 'out' / 'baseline' / 'sandbox' / '19427324005040.mp4')
for p in [src, copy]:
    h = hashlib.sha256(open(p, 'rb').read()).hexdigest()
    out[p] = {'size': os.path.getsize(p), 'sha256': h, 'mtime': os.path.getmtime(p)}
out['same_source_copy'] = out[src]['sha256'] == out[copy]['sha256']
con = sqlite3.connect(str(ROOT / 'voice.db'))
out['tables'] = [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")]
out['meta'] = con.execute('select * from meta').fetchall()
out['words_count'] = con.execute('select count(*), count(distinct w), count(distinct file) from words').fetchall()
out['done'] = con.execute('select * from done').fetchall()
out['words_sample'] = con.execute('select w, a, b, conf from words order by conf desc limit 8').fetchall()
print(json.dumps(out, ensure_ascii=False, indent=1))
