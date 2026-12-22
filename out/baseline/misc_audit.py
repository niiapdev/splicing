import subprocess, numpy as np, sqlite3
SR=48000
def seg(src,a,b):
    raw=subprocess.run(['ffmpeg','-v','error','-ss',f'{a:.4f}','-t',f'{b-a:.4f}','-i',src,'-vn','-ac','1','-ar',str(SR),'-f','f32le','-'],capture_output=True).stdout
    return np.frombuffer(raw,dtype=np.float32)
# internal gap RMS in tts_d phrase 'раз два три четыре' 0.09..3.09 gaps .57-.87, 1.35-1.74, 2.10-2.40
src=r'out\fixtures\tts_d.mp4'
for a,b in [(0.57,0.87),(1.35,1.74),(2.10,2.40)]:
    x=seg(src,a,b); rms=float(np.sqrt(np.mean(x.astype(float)**2))); print('gap',a,b,'dur',round(b-a,3),'rms_dbfs',round(20*np.log10(rms+1e-12),1),'peak_dbfs',round(20*np.log10(float(np.abs(x).max())+1e-12),1))
# command line length model for baseline final concat
def cmd_len(n, root=r'D:\splicing\out\msg_1797830278'):
    parts=[]
    for i in range(n): parts += ['-i', root + f'\\v{i:04d}.mp4']
    parts += ['-i', root + '\\audio.wav']
    fv=''.join(f'[{j}:v]' for j in range(n))+f'concat=n={n}:v=1:a=0[v]'
    parts += ['-filter_complex', fv+';['+str(n)+':a]loudnorm=I=-16.0:TP=-1.5:LRA=11[a]']
    parts += ['-map','[v]','-map','[a]','-c:v','libx264','-preset','medium','-crf','20','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest', root+'\\result.mp4']
    return sum(len(x)+3 for x in parts) + 20
for n in (29, 100, 200, 300, 400, 500, 600):
    print('cmd_len chars', n, cmd_len(n), 'over32767', cmd_len(n)>32767)
# punctuation stripping equivalence
import re
for t in ['Привет, как дела? Я сказал: иди сюда! Да, да — всё хорошо…', 'привет как дела я сказал иди сюда да да все хорошо']:
    print('TOK', re.sub(r'[^a-zа-я0-9 ]+', ' ', t.lower().replace('ё','е')).split())
