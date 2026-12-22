# -*- coding: utf-8 -*-
import shutil, sqlite3
shutil.copyfile(r'D:\splicing\out\baseline\voice_root_backup.db', r'D:\splicing\out\qc\migtest\voice.db')
db = r'D:\splicing\out\qc\migtest\voice.db'
src = r'D:\splicing\19427324005040.mp4'
dst = r'D:\splicing\out\qc\migtest\19427324005040.mp4'
con = sqlite3.connect(db)
for t in ('words', 'done'):
    con.execute(f"UPDATE {t} SET file=? WHERE file=?", (dst, src))
con.commit()
print('reset', con.execute('SELECT COUNT(*) FROM words').fetchone(), con.execute('SELECT * FROM done').fetchall())
