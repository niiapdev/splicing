import sys, json, subprocess, re
from pathlib import Path
from vosk import Model, KaldiRecognizer, SetLogLevel
SetLogLevel(-1)

def asr(path, model_dir=r'D:\splicing\vosk-model-small-ru-0.22', sr=16000):
    m = Model(model_dir)
    rec = KaldiRecognizer(m, sr); rec.SetWords(True)
    p = subprocess.Popen(['ffmpeg','-v','error','-i',str(path),'-vn','-ac','1','-ar',str(sr),'-f','s16le','-'],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    words = []
    while True:
        buf = p.stdout.read(8000)
        if not buf: break
        if rec.AcceptWaveform(buf):
            words += json.loads(rec.Result()).get('result', [])
    words += json.loads(rec.FinalResult()).get('result', [])
    p.wait()
    return words

def norm(tokens):
    return [re.sub(r'[^a-zа-я0-9]+','', t.lower().replace('ё','е')) for t in tokens if re.sub(r'[^a-zа-я0-9]+','', t.lower().replace('ё','е'))]

if __name__ == '__main__':
    path = sys.argv[1]
    w = asr(path)
    print('ASR:', ' '.join(x['word'] for x in w))
    if len(sys.argv) > 2:
        exp = norm(Path(sys.argv[2]).read_text(encoding='utf-8').split())
        got = norm([x['word'] for x in w])
        # LCS-based matched token count
        n, m = len(exp), len(got)
        dp = [[0]*(m+1) for _ in range(n+1)]
        for i in range(n-1,-1,-1):
            for j in range(m-1,-1,-1):
                dp[i][j] = dp[i+1][j+1]+1 if exp[i]==got[j] else max(dp[i+1][j], dp[i][j+1])
        print('EXPECTED', len(exp), 'GOT', len(got), 'LCS', dp[0][0], 'MATCH_RATE', round(dp[0][0]/max(1,n), 4))
