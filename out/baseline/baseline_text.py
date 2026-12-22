import sys, importlib.util, re, time, os
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
q.AUTO_OPEN = False
text = sys.argv[1]
toks = re.sub(r"[^a-zа-я0-9 ]+", " ", text.lower().replace("ё", "е")).split()
t0 = time.time(); q.build(q.db(), toks); print('ELAPSED', time.time()-t0)
