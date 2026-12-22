# -*- coding: utf-8 -*-
import importlib.util, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('q', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
for t in ('Привет, как дела? Я сказал: иди сюда!', 'Привет как дела я сказал иди сюда', 'все хорошо... да — конечно; ок'):
    print(t)
    print('  ', q.parse_text(t))
