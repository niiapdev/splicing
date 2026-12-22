# -*- coding: utf-8 -*-
import sys, wave, numpy as np, importlib.util, os
os.environ['QWN_ROOT'] = r'D:\splicing\out\qc\sandbox'
os.environ['QWN_OUT'] = r'D:\splicing\out\qc\sandbox\out'
os.environ['QWN_DB'] = r'D:\splicing\out\qc\sandbox\voice.db'
spec = importlib.util.spec_from_file_location('q', r'D:\splicing\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
bspec = importlib.util.spec_from_file_location('qb', r'D:\splicing\out\baseline\sandbox\qqqf.py')
qb = importlib.util.module_from_spec(bspec); bspec.loader.exec_module(qb)
msg = r'D:\splicing\out\baseline\sandbox\out\msg_1797830578'
xb, sr = q._read_wav_float(msg + r'\audio.wav')
print('baseline splice audio', len(xb), sr, 'ASR:', ' '.join(q.run_vosk_file(msg + r'\result.mp4')))
# joints in absolute wav coords
items = [
    [('D:\\splicing\\out\\baseline\\sandbox\\19427324005040.mp4', 13.83, 14.1), ('D:\\splicing\\out\\baseline\\sandbox\\tts_a.mp4', 7.745, 8.34)],
    [('D:\\splicing\\out\\baseline\\sandbox\\tts_b.mp4', 11.28, 11.64), ('D:\\splicing\\out\\baseline\\sandbox\\tts_c.mp4', 22.86, 23.55)],
]
cur = 0; joints = []
for it in items:
    lens = [len(qb.process_audio_item([seg], 'splice')) for seg in it]
    y = qb.process_audio_item(it, 'splice')
    joints.append(cur + lens[0])
    cur += len(y) + int(0.08 * 48000)
print('joints', joints)
print('stats', q.click_stats(xb, [{'sample': j, 'item': i, 'piece': 0} for i, j in enumerate(joints)]))
