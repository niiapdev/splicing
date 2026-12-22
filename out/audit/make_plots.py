import importlib.util, wave, numpy as np, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import gridspec
from scipy import signal
from pathlib import Path

OUT = Path(r'out/audit'); OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({'font.size': 9, 'axes.grid': True, 'grid.alpha': 0.25})

def read_wav(p):
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        return x, w.getframerate()

def wave_spec(ax_w, ax_s, x, sr, title, marks=(), vlines=()):
    t = np.arange(len(x)) / sr
    ax_w.plot(t, x, lw=0.4, color='#1f4e79'); ax_w.set_xlim(0, t[-1] if len(t) else 1)
    ax_w.set_title(title); ax_w.set_ylabel('амплитуда')
    f, tt, S = signal.spectrogram(x, sr, nperseg=1024, noverlap=768, scaling='spectrum')
    Sdb = 10 * np.log10(S + 1e-12)
    ax_s.pcolormesh(tt, f / 1000, Sdb, shading='auto', cmap='magma', vmin=-110, vmax=-30)
    ax_s.set_ylim(0, min(12, sr / 2000)); ax_s.set_ylabel('кГц'); ax_s.set_xlabel('с')
    for m in vlines:
        for ax in (ax_w, ax_s): ax.axvline(m, color='cyan', lw=0.8, ls='--')
    for m, lab in marks:
        ax_w.axvline(m, color='red', lw=0.8)

# 1. root DEMO baseline
x, sr = read_wav(r'out/msg_1797830096/audio.wav')
fig, (aw, asx) = plt.subplots(2, 1, figsize=(11, 5.2), gridspec_kw={'height_ratios': [1, 2]})
wave_spec(aw, asx, x, sr, 'BASELINE DEMO_TEXT (исходный 19427324005040.mp4): audio.wav 0.546 c, 2 клипа; ASR: «сделать путём» (0/2)')
fig.tight_layout(); fig.savefig(OUT / 'baseline_root_demo_wave_spec.png', dpi=130); plt.close(fig)

# 2. stress 29 baseline + drift
x, sr = read_wav(r'out/baseline/sandbox/out/msg_1797830278/audio.wav')
fig, (aw, asx) = plt.subplots(2, 1, figsize=(14, 5.6), gridspec_kw={'height_ratios': [1, 2]})
wave_spec(aw, asx, x, sr, 'BASELINE stress 29 клипов: audio.wav 50.647 c; итог result.mp4: видео 50.533 c, аудио 50.527 c (хвост −120 мс)')
fig.tight_layout(); fig.savefig(OUT / 'baseline_stress_wave_spec.png', dpi=110); plt.close(fig)

# drift data recompute from saved plan using baseline funcs
spec = importlib.util.spec_from_file_location('qbase', r'out/baseline/sandbox/qqqf.py')
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
msg = Path(r'out/baseline/sandbox/out/msg_1797830278')
lines = (msg / 'plan.txt').read_text(encoding='utf-8').splitlines(); plan = []; i = 0
while i < len(lines):
    if not lines[i].strip() or lines[i].startswith('MISSING'): i += 1; continue
    k, ph, n = lines[i].split('\t')[:3]; n = int(n); segs = []
    for j in range(n):
        i += 1; a, b, f = lines[i].strip().split('\t'); segs.append((f, float(a), float(b)))
    plan.append((k, ph, segs)); i += 1
cuma = cumv = 0.0; xs = []; ds = []; maxd = 0
for idx, (k, ph, segs) in enumerate(plan):
    y = q.process_audio_item(segs, k); ad = len(y) / q.SR
    gap = (q.PHRASE_GAP_S if len(ph.split()) > 1 else q.WORD_GAP_S) if idx < len(plan) - 1 else 0.0
    cuma += ad + gap
    import subprocess
    nf = int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=nb_frames', '-of', 'csv=p=0', str(msg / f'v{idx:04d}.mp4')], capture_output=True, text=True).stdout.strip())
    cumv += nf / q.FPS
    xs.append(idx + 1); ds.append((cumv - cuma) * 1000); maxd = min(maxd, (cumv - cuma) * 1000)
fig, ax = plt.subplots(figsize=(11, 3.8))
ax.plot(xs, ds, 'o-', color='crimson')
ax.axhline(-33.3, color='gray', ls=':', label='1 кадр = 33.3 мс'); ax.axhline(0, color='black', lw=0.5)
ax.axvline(22, color='orange', ls='--', label=f'max |дрейф| = {abs(maxd):.1f} мс (клип 22)')
ax.set_xlabel('номер клипа'); ax.set_ylabel('видео − аудио, мс'); ax.set_title('BASELINE: накопленный A/V-дрейф границ (29 клипов, конец −114 мс + обрезание хвоста −shortest)')
ax.legend(); fig.tight_layout(); fig.savefig(OUT / 'baseline_av_drift.png', dpi=130); plt.close(fig)

# 3. splice joint zoom (msg_1797830578 audio.wav, first item audio len 0.27s; joint at 12960 samples)
x, sr = read_wav(r'out/baseline/sandbox/out/msg_1797830578/audio.wav')
joint = 12960
fig, axs = plt.subplots(2, 1, figsize=(11, 5.2), gridspec_kw={'height_ratios': [1.2, 1]})
lo = max(0, joint - 400); hi = min(len(x), joint + 400); tt = (np.arange(lo, hi) - joint) / sr * 1000
axs[0].plot(tt, x[lo:hi], color='#1f4e79'); axs[0].axvline(0, color='red', ls='--'); axs[0].axhline(0, color='k', lw=0.5)
axs[0].set_title('BASELINE splice-стык «все» (ориг., муж.) | «хорошо» (TTS, жен.): скачок |Δ|=0.0482 за 1 сэмпл (12.7× локальной медианы)')
axs[0].set_xlabel('мс от стыка'); axs[0].set_ylabel('амплитуда')
axs[0].annotate(f'y[j-1]={x[joint-1]:+.4f}', xy=(-0.02, x[joint-1]), xytext=(-4.2, x[joint-1] + 0.12), arrowprops=dict(arrowstyle='->'), fontsize=8)
axs[0].annotate(f'y[j]={x[joint]:+.4f}', xy=(0.02, x[joint]), xytext=(0.7, x[joint] - 0.14), arrowprops=dict(arrowstyle='->'), fontsize=8)
axs[1].plot(tt, x[lo:hi], color='#1f4e79'); axs[1].axvline(0, color='red', ls='--'); axs[1].set_xlim(-8.5, 8.5); axs[1].set_ylim(-0.08, 0.08)
axs[1].set_title('Тот же стык, окно ±8.5 мс: ступенька без кроссфейда/DC-компенсации'); axs[1].set_xlabel('мс от стыка')
fig.tight_layout(); fig.savefig(OUT / 'baseline_splice_joint.png', dpi=130); plt.close(fig)

# 4. energy_trim synthetic cases
d = np.load(r'out/baseline/energy_trim_cases.npz')
fig, axs = plt.subplots(2, 2, figsize=(12, 5.2))
for ax, key, keyt, title in [(axs[0, 0], 'a', 'ya', 'A: фрикативный хвост 90 мс (RMS −27 дБ) → срезано 78% (осталось 19.5 мс)'),
                              (axs[0, 1], 'b', 'yb', 'B: музыкальная подложка 0.4+0.4 с → energy_trim оставил все 1300 мс')]:
    xin = d[key]; xout = d[keyt]; t = np.arange(len(xin)) / 48000
    ax.plot(t, xin, color='gray', lw=0.5, label='вход'); ax.plot(np.arange(len(xout)) / 48000, xout, color='crimson', lw=0.8, label='energy_trim')
    ax.set_title(title, fontsize=8.5); ax.legend(fontsize=7); ax.set_xlabel('с')
# splice worst pair and rms/loudness bars
ax = axs[1, 0]
x2, sr2 = read_wav(r'out/baseline/sandbox/out/msg_1797830278/audio.wav') if False else (None, None)
ax.axis('off'); ax.text(0.0, 0.9, 'C: речь RMS 0.04 + музыка 0.007 (SNR 15.1 дБ)\nпосле rms_normalize: gain ×2.22, музыка 0.0155\n(уровень музыки вырос вместе с речью)', fontsize=9, va='top', family='DejaVu Sans')
ax.text(0.0, 0.45, 'D: 29 элементов, RMS≈0.090 у всех,\nно BS.1770 LUFS = −22.29…−19.56 (разброс 2.73 LU);\nфинал loudnorm: I=−16.6 LUFS, TP=−1.3 dBTP, 96 кГц', fontsize=9, va='top')
ax = axs[1, 1]
vals = [-22.29, -21.98, -21.74, -21.58, -21.5, -21.34, -20.58, -20.47, -20.44, -20.14, -19.56]
ax.barh(range(len(vals)), vals, color='#1f4e79'); ax.axvline(-16, color='red', ls='--', lw=1, label='цель −16 LUFS'); ax.set_yticks([]); ax.set_xlim(-23.5, -15)
ax.set_title('E: per-item LUFS при одинаковом RMS 0.09', fontsize=8.5); ax.legend(fontsize=7)
fig.tight_layout(); fig.savefig(OUT / 'baseline_energy_trim_loudness.png', dpi=130); plt.close(fig)
print('plots done')
