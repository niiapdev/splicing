import importlib.util, numpy as np
spec = importlib.util.spec_from_file_location('qbase', r'D:\splicing\out\baseline\sandbox\qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
rng = np.random.default_rng(7); SR = 48000
t = lambda d: np.arange(int(d*SR))/SR
def voiced(d, f0=160, amp=0.25, rms=0.12, seed=1):
    r = np.random.default_rng(seed); tt = t(d); x = np.zeros_like(tt)
    for h in range(1, 25):
        x += amp/h * np.sin(2*np.pi*f0*h*tt + r.uniform(0, 6.28))
    env = 0.6 + 0.4*np.sin(2*np.pi*4*tt)
    x = x*env; return (x / (np.sqrt(np.mean(x**2))+1e-9) * rms).astype(np.float32)
def fricative(d, amp=0.018, seed=2):
    r = np.random.default_rng(seed); x = r.standard_normal(int(d*SR))
    # high-pass by first difference (emphasis on high freq)
    x = np.diff(x, prepend=0); x = x / (np.sqrt(np.mean(x**2))+1e-9) * amp
    env = np.ones_like(x); env[:int(.01*SR)] = np.linspace(0,1,int(.01*SR)); env[-int(.01*SR):] = np.linspace(1,0,int(.01*SR))
    return (x*env).astype(np.float32)
def music(d, amp=0.02, seed=3):
    tt = t(d); x = (np.sin(2*np.pi*220*tt)+0.6*np.sin(2*np.pi*277.18*tt)+0.4*np.sin(2*np.pi*329.63*tt))
    return (x / (np.sqrt(np.mean(x**2))+1e-9) * amp).astype(np.float32)

# A: word ends with fricative
a = np.concatenate([voiced(0.30), fricative(0.09, amp=0.005)])
ya = q.energy_trim(a)
print('A fricative: input_ms', len(a)/48, 'trim_ms', len(ya)/48, 'fricative_kept_ms', max(0, (len(ya)-int(0.30*SR))/48), 'expected>=90ms')
# B: music intro/outro
b = np.concatenate([music(0.4), voiced(0.5), music(0.4)])
yb = q.energy_trim(b)
print('B music bed: input_ms', len(b)/48, 'trim_ms', len(yb)/48, 'music_kept_total_ms', (len(yb)/48 - 500), 'expected~500ms speech only')
# C: equal-ish RMS speech + music: effective signal-to-music ratio before/after rms_normalize
c = (voiced(0.5, rms=0.04) + music(0.5, amp=0.007)).astype(np.float32)
yc = q.rms_normalize(q.energy_trim(c))
snr_in = 20*np.log10(0.04/0.007); print('C speech+music: trim_ms', len(q.energy_trim(c))/48, 'after norm rms', round(float(np.sqrt(np.mean(yc.astype(float)**2))),4), 'gain x', round(float(np.sqrt(np.mean(yc.astype(float)**2))/np.sqrt(np.mean(c.astype(float)**2))),2), 'input SNR dB', round(snr_in,1), 'music_amp_after', round(float(np.sqrt(np.mean(yc.astype(float)**2))/np.sqrt(np.mean(c.astype(float)**2)))*0.007,4))
np.savez(r'out\baseline\energy_trim_cases.npz', a=a, b=b, c=c, ya=ya, yb=yb, yc=yc)
