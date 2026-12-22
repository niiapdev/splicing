import sys, importlib.util, re, time, os
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db()
text = ("сегодня прекрасная погода и мы идем гулять в парк здравствуйте дорогие друзья рады "
        "приветствовать вас на нашем празднике спасибо большое за внимание хорошего настроения "
        "привет как дела я сказал иди сюда да все хорошо добрый день уважаемые собрались здесь "
        "чтобы сказать самые теплые слова пусть каждый приносит радость удачу вдохновение смотри "
        "слушай улыбайся будет замечательно раз два три четыре пять начинаем играть люблю смотреть "
        "кино читать книги слушать музыку приходите почаще до свидания новых встреч")
toks = re.sub(r"[^a-zа-я0-9 ]+", " ", text.lower().replace("ё", "е")).split()
print('TOKENS', len(toks))
t0 = time.time()
q.build(con, toks)
print('ELAPSED', time.time() - t0)
