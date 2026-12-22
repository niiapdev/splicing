import numpy as np, onnxruntime as ort, time, subprocess
from scipy.signal import resample_poly
sess = ort.InferenceSession(r'models\silero_vad.onnx', providers=['CPUExecutionProvider'])
def prob16(x16):
    st = np.zeros((2,1,128), dtype=np.float32); ctx = np.zeros((1,64), dtype=np.float32); out=[]; t0=time.perf_counter()
    for i in range(0, len(x16)-512+1, 512):
        chunk = x16[i:i+512].astype(np.float32)[None,:]
        inp = np.concatenate([ctx, chunk], axis=1)
        p, st = sess.run(None, {'input': inp, 'state': st, 'sr': np.array(16000, dtype=np.int64)})
        out.append(float(p[0,0])); ctx = inp[:, -64:]
    return np.array(out), time.perf_counter()-t0
raw = subprocess.run(['ffmpeg','-v','error','-ss','0.24','-t','1.71','-i',r'out\fixtures\tts_a.mp4','-vn','-ac','1','-ar','16000','-f','f32le','-'], capture_output=True).stdout
x = np.frombuffer(raw, dtype=np.float32)
p,dt = prob16(x)
print('tts speech chunks', len(p), 'prob mean', round(float(p.mean()),3), 'min', round(float(p.min()),3), 'max', round(float(p.max()),3), 'sec', round(dt,4), 'realtime_x', round((len(x)/16000)/dt,1))
print(' probs', np.round(p,2).tolist())
d = np.load(r'out\baseline\energy_trim_cases.npz')
for key in ['a','b','c']:
    y = resample_poly(d[key].astype(np.float64), 1, 3).astype(np.float32)
    p,dt = prob16(y)
    print(key, 'chunks', len(p), 'prob mean', round(float(p.mean()),3), 'probs', np.round(p,2).tolist())
y = resample_poly(d['b'][:int(0.4*48000)].astype(np.float64),1,3).astype(np.float32)
p,dt = prob16(y); print('music-only prob', np.round(p,2).tolist())
