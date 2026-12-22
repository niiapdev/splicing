# -*- coding: utf-8 -*-
import sqlite3
a = sqlite3.connect(r'D:\splicing\out\qc\sandbox\voice.db')
b = sqlite3.connect(r'D:\splicing\out\qc\migtest\voice.db')
fa = r'D:\splicing\out\qc\sandbox\19427324005040.mp4'
fb = r'D:\splicing\out\qc\migtest\19427324005040.mp4'
wa = {(w, round(x, 3), round(y, 3), round(c, 3)) for w, x, y, c in a.execute('SELECT w,a,b,conf FROM words WHERE file=?', (fa,))}
wb = {(w, round(x, 3), round(y, 3), round(c, 3)) for w, x, y, c in b.execute('SELECT w,a,b,conf FROM words WHERE file=?', (fb,))}
print('only sandbox:', sorted(wa - wb))
print('only migtest:', sorted(wb - wa))
print('lens', len(wa), len(wb))
