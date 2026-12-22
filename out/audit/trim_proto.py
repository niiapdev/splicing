import numpy as np, onnxruntime as ort, time
from scipy.signal import resample_poly

SR = 48000
VAD_MODEL = r'models\silero_vad.onnx'
_sess = None

def get_vad():
    global _sess
    if _sess is None:
        _sess = ort.InferenceSession(VAD_MODEL, providers=['CPUExecutionProvider'])
    return _sess

def vad_probs(x, sr=SR):
    """x 48k mono -> 16k silero probs per 512 samples (32 ms), plus helper."""
    x16 = resample_poly(x.astype(np.float32), 16000, sr).astype(np.float32) if sr != 16000 else x.astype(np.float32)
    sess = get_vad()
    st = np.zeros((2, 1, 128), np.float32); ctx = np.zeros((1, 64), np.float32)
    probs = []
    n = len(x16)
    for i in range(0, n - 512 + 1, 512):
        chunk = x16[i:i + 512][None, :]
        inp = np.concatenate([ctx, chunk], axis=1)
        p, st = sess.run(None, {'input': inp, 'state': st, 'sr': np.array(16000, np.int64)})
        probs.append(float(p[0, 0])); ctx = inp[:, -64:]
    return np.array(probs, np.float32)

def frame_env(x, sr=SR, win_s=0.010, hop_s=0.005):
    win = max(1, int(win_s * sr)); hop = max(1, int(hop_s * sr))
    if len(x) < win:
        x = np.pad(x, (0, win - len(x)))
    x64 = x.astype(np.float64)
    x2 = x64 * x64
    # HF emphasis: first difference emphasises fricatives/affricates
    d = np.diff(x64, prepend=x64[0])
    h2 = d * d
    c2 = np.concatenate([[0.0], np.cumsum(x2)])
    ch = np.concatenate([[0.0], np.cumsum(h2)])
    centers = np.arange(0, len(x), hop)
    lo = np.maximum(0, centers - win // 2); hi = np.minimum(len(x), lo + win)
    rms = np.sqrt((c2[hi] - c2[lo]) / np.maximum(1, hi - lo) + 1e-12)
    hrms = np.sqrt((ch[hi] - ch[lo]) / np.maximum(1, hi - lo) + 1e-12)
    score = np.sqrt(rms * rms + (2.5 * hrms) ** 2)
    return centers, rms, score, win, hop

def trim_bounds(x, sr=SR, margin_s=0.010, use_vad=True, verbose=False):
    L = len(x)
    if L < int(sr * 0.06):
        return 0, L
    x = x - np.mean(x)
    centers, rms, score, win, hop = frame_env(x, sr)
    peak = float(score.max())
    if peak < 1e-5:
        return 0, L
    sel = score > 0.30 * peak
    ref = float(np.median(score[sel])) if sel.any() else peak
    thr = max(0.0025, 0.05 * ref)
    active = score > thr
    # VAD gating of edges
    allowed = np.ones(len(centers), bool)
    if use_vad:
        try:
            probs = vad_probs(x, sr)
            if len(probs):
                p_center = (np.arange(len(probs)) + 0.5) * 512 / 16000.0
                # speech region with hysteresis: p>0.5 seeds, grow while p>0.25 within 3 frames
                sp = probs > 0.5
                if sp.any():
                    lo_i = int(np.argmax(sp)); hi_i = len(sp) - 1 - int(np.argmax(sp[::-1]))
                    # extend over low-prob neighbors to keep fricatives: 5 frames = 160 ms
                    lo_i = max(0, lo_i - 5); hi_i = min(len(sp) - 1, hi_i + 5)
                    t0 = max(0.0, (lo_i * 512 / 16000.0) - 0.02)
                    t1 = (hi_i + 1) * 512 / 16000.0 + 0.02
                    tframe = centers / sr
                    allowed = (tframe >= t0) & (tframe <= t1)
                    if verbose: print('  VAD speech', round(t0,3), round(t1,3))
                else:
                    if verbose: print('  VAD none')
        except Exception as e:
            if verbose: print('  VAD fail', e)
    cand = active & allowed
    if not cand.any():
        cand = active
    fi = int(np.argmax(cand)); li = len(cand) - 1 - int(np.argmax(cand[::-1]))
    pad = int(margin_s * sr)
    first_s = max(0, int(centers[fi]) - win // 2 - pad)
    last_s = min(L, int(centers[li]) + win // 2 + pad)
    return first_s, last_s

if __name__ == '__main__':
    d = np.load(r'out\baseline\energy_trim_cases.npz')
    for key in ['a', 'b', 'c']:
        x = d[key]; a, b = trim_bounds(x, verbose=True)
        print(key, 'in', round(len(x)/SR, 3), 'out', round((b-a)/SR, 3), '[', round(a/SR, 3), round(b/SR, 3), ']')
    # real word from tts and source
    import subprocess
    def seg(src, a, b):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{a:.4f}', '-t', f'{b-a:.4f}', '-i', src, '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True).stdout
        return np.frombuffer(raw, dtype=np.float32)
    for src, a, b in [(r'out\fixtures\tts_a.mp4', 0.24, 0.87), (r'out\fixtures\tts_d.mp4', 16.56, 17.70), (r'out\fixtures\tts_a.mp4', 13.11, 13.20), (r'19427324005040.mp4', 9.90, 10.31), (r'19427324005040.mp4', 29.76, 30.12)]:
        x = seg(src, a, b); a0, b0 = trim_bounds(x, verbose=True)
        print(src.split('\\')[-1], a, b, 'in', round(len(x)/SR, 3), 'out', round((b0-a0)/SR, 3), '[', round(a0/SR, 3), round(b0/SR, 3), ']')
