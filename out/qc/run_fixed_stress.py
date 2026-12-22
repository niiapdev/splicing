# -*- coding: utf-8 -*-
"""Обёртка запуска ИСПРАВЛЕННОГО скрипта для бенчмарка (env: QWN_ROOT/QWN_OUT/QWN_DB)."""
import importlib.util, re, time, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
text = (ROOT / 'out' / 'qc' / 'stress_text.txt').read_text(encoding='utf-8')
spec = importlib.util.spec_from_file_location('qfix', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db()
parsed = q.parse_text(text)
t0 = time.time()
q.build(con, parsed, seed=int(sys.argv[1]) if len(sys.argv) > 1 else 0)
print('ELAPSED', time.time() - t0)
