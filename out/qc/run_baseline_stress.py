# -*- coding: utf-8 -*-
"""Обёртка запуска ОРИГИНАЛЬНОГО скрипта в песочнице baseline для бенчмарка."""
import importlib.util, re, time, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
text = (ROOT / 'out' / 'qc' / 'stress_text.txt').read_text(encoding='utf-8')
spec = importlib.util.spec_from_file_location('qbase', str(ROOT / 'out' / 'baseline' / 'sandbox' / 'qqqf.py'))
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db()
toks = re.sub(r"[^a-zа-я0-9 ]+", " ", text.lower().replace("ё", "е")).split()
t0 = time.time()
q.build(con, toks)
print('ELAPSED', time.time() - t0)
