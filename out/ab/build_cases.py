# -*- coding: utf-8 -*-
"""Сборка фиксированных кейсов для A/B: splice и «в вдохновение».
Пишет результаты в out/ab/... (out_dir задаётся явно, без timestamp)."""
import importlib.util, json, os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AB = ROOT / 'out' / 'ab'
SANDBOX = ROOT / 'out' / 'qc' / 'sandbox'
os.environ['QWN_ROOT'] = str(SANDBOX)
os.environ['QWN_OUT'] = str(SANDBOX / 'out')
os.environ['QWN_DB'] = str(SANDBOX / 'voice.db')

spec = importlib.util.spec_from_file_location('q', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db()

for sub in ('splice/after', 'morph/after_v_vdohnovenie'):
    p = AB / sub
    if p.exists():
        shutil.rmtree(p)

print('===== FIXED SPLICE =====', flush=True)
q.build(con, q.parse_text('всехорошо всехорошо'), seed=0, out_dir=AB / 'splice/after')
print('\n===== FIXED v/vdohnovenie =====', flush=True)
q.build(con, q.parse_text('в вдохновение'), seed=0, out_dir=AB / 'morph/after_v_vdohnovenie')

# baseline: те же два текста на старой БД/старом коде
bspec = importlib.util.spec_from_file_location('qb', str(ROOT / 'out' / 'baseline' / 'sandbox' / 'qqqf.py'))
qb = importlib.util.module_from_spec(bspec); bspec.loader.exec_module(qb)
qb.AUTO_OPEN = False
bcon = qb.db()
print('\n===== BASELINE v/vdohnovenie =====', flush=True)
qb.build(bcon, ['в', 'вдохновение'])
print('\n===== DONE =====', flush=True)
