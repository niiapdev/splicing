# -*- coding: utf-8 -*-
import sqlite3
db = r'D:\splicing\out\qc\migtest\voice.db'
con = sqlite3.connect(db)
print('tables', [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])
print('words total', con.execute('SELECT COUNT(*) FROM words').fetchone(), 'per file', con.execute('SELECT file, COUNT(*) FROM words GROUP BY file').fetchall())
print('done', con.execute('SELECT * FROM done').fetchall())
print('meta', con.execute('SELECT * FROM meta').fetchall())
print('files_v2', con.execute('SELECT file, version FROM files_v2').fetchall())
print('file_meta', con.execute('SELECT file, seek_corr, dur, length(sig) FROM file_meta').fetchall())
print('v/vdohnovenie', con.execute("SELECT w, a, b, conf FROM words WHERE w IN ('в','вдохновение')").fetchall())
