# -*- coding: utf-8 -*-
import subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
r = subprocess.run([sys.executable, str(ROOT / 'qqqf.py'), '--no-open', '--no-index'],
                   input='добро пожаловать все хорошо\n', text=True, encoding='utf-8',
                   capture_output=True, cwd=str(ROOT))
out = r.stdout + r.stderr
(ROOT / 'out' / 'qc' / 'root_stdin.log').write_text(out, encoding='utf-8')
print('rc', r.returncode)
print('\n'.join(out.splitlines()[-22:]))
