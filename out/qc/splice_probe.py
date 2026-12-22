# -*- coding: utf-8 -*-
import importlib.util, os, sys, json, numpy as np
os.environ.setdefault('QWN_ROOT', r'D:\splicing\out\qc\sandbox')
os.environ.setdefault('QWN_OUT', r'D:\splicing\out\qc\sandbox\out')
os.environ.setdefault('QWN_DB', r'D:\splicing\out\qc\sandbox\voice.db')
spec = importlib.util.spec_from_file_location('q', r'D:\splicing\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
q.AUTO_OPEN = False
con = q.db(); q._load_corr_sig(con)
import random
for word in ['празднике', 'проходишь', 'дела', 'вдохновение']:
    for seed in range(3):
        rng = random.Random(seed); used = set()
        ctx = {'last_file': None, 'last_sig': None}
        pieces = q.splice_word(con, word, used, ctx, rng)
        if not pieces:
            print(word, 'seed', seed, 'no splice'); continue
        segs = [(p[0], p[1], p[2]) for p in pieces]
        print(word, 'seed', seed, 'pieces', len(pieces), [(s[0].split('\\')[-1], round(s[1],3), round(s[2],3), round(s[2]-s[1],3)) for s in segs])
        y, bounds, parts = q.process_audio_item(segs, 'splice')
        if y is None: print('  process failed'); continue
        od = r'out\qc\tmp_splice'; os.makedirs(od, exist_ok=True)
        fn = os.path.join(od, f'{word}_{seed}.wav')
        q.save_wav(y, fn)
        asr = q.run_vosk_file(fn, sr=16000)
        print('  dur', round(len(y)/48000,3), 'ASR:', ' '.join(asr))
# stem "празднике" current
r = random.Random(0); used=set(); ctx={'last_file':None,'last_sig':None}
print('find_single празднике:', q.find_single(con, 'празднике', used, ctx, r))
print('find_stem проходишь:', q.find_single(con, 'проходишь', set(), {'last_file':None,'last_sig':None}, random.Random(0)))
