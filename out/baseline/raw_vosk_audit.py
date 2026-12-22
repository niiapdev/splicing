import json, subprocess, sys, sqlite3
from pathlib import Path
from collections import Counter, defaultdict
from vosk import Model, KaldiRecognizer, SetLogLevel
SetLogLevel(-1)

model = Model(r'D:\splicing\vosk-model-small-ru-0.22')
files = [Path(r'D:\splicing\19427324005040.mp4')] + sorted(Path(r'D:\splicing\out\fixtures').glob('tts_*.mp4'))
all_rows = []; rejected = []
for path in files:
    rec = KaldiRecognizer(model, 16000); rec.SetWords(True)
    p = subprocess.Popen(['ffmpeg','-v','error','-i',str(path),'-vn','-ac','1','-ar','16000','-f','s16le','-'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    ws = []
    while True:
        buf = p.stdout.read(8000)
        if not buf: break
        if rec.AcceptWaveform(buf):
            ws += json.loads(rec.Result()).get('result', [])
    ws += json.loads(rec.FinalResult()).get('result', [])
    p.wait()
    for w in ws:
        word = w['word'].lower().replace('ё','е'); c = w.get('conf',0.0); d = w['end']-w['start']
        reason = []
        if c < 0.75: reason.append('conf<.75')
        if len(word) <= 2 and c < 0.90: reason.append('short<.90')
        if not (0.12 <= d <= 2.5): reason.append('dur')
        all_rows.append((path.name, word, w['start'], w['end'], c, d, reason))
        if reason: rejected.append((path.name, word, round(w['start'],2), round(w['end'],2), round(c,3), reason))

print('RAW words', len(all_rows), 'KEPT', sum(not r[-1] for r in all_rows), 'REJECTED', len(rejected))
print('Rejected by reason:')
cnt = Counter(x for r in all_rows for x in r[-1]); print(dict(cnt))
print('Rejected short/conf words:')
for r in rejected: print(r)
print('Raw counts short words (len<=2):')
c2 = Counter(r[1] for r in all_rows if len(r[1]) <= 2); print(dict(c2))
print('Raw counts short REJECTED words:')
c3 = Counter(r[1] for r in all_rows if r[-1] and len(r[1]) <= 2); print(dict(c3))
# durations excluded
print('Duration outlier rejected:', [(r[1], round(r[5],3)) for r in rejected if 'dur' in r[-1]])
