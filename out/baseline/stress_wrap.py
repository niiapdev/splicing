import sys, importlib.util, re, time
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db()
text = ("привет как дела я сказал иди сюда да да все хорошо " * 4).strip()
toks = re.sub(r"[^a-zа-я0-9 ]+", " ", text.lower().replace("ё", "е")).split()
t0 = time.time()
q.build(con, toks)
print('ELAPSED', time.time() - t0)
