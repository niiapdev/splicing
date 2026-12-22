# -*- coding: utf-8 -*-
"""Генерация A/B-артефактов (WAV до/после, спектрограммы, метрики) в out/ab.
Запускать после build_cases.py и trim_probe.py (они создают входные кейсы)."""
import importlib.util, json, os, shutil, subprocess, sys, wave
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.signal import spectrogram

ROOT = Path(__file__).resolve().parents[2]
AB = ROOT / 'out' / 'ab'
QC = ROOT / 'out' / 'qc'
FIX = QC / 'sandbox' / 'out' / 'msg_1797833960'
BASE = ROOT / 'out' / 'baseline' / 'sandbox' / 'out' / 'msg_1797833180'
BASE_SPLICE = ROOT / 'out' / 'baseline' / 'sandbox' / 'out' / 'msg_1797830578'
FIX_SPLICE = AB / 'splice' / 'after'
MORPH_AFTER = AB / 'morph' / 'after_v_vdohnovenie'
TRIM = AB / 'trim'
ROOT_DEMO = ROOT / 'out' / 'msg_1797833990'
SR = 48000

os.environ['QWN_ROOT'] = str(QC / 'sandbox')
os.environ['QWN_OUT'] = str(QC / 'sandbox' / 'out')
os.environ['QWN_DB'] = str(QC / 'sandbox' / 'voice.db')
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('q', str(ROOT / 'qqqf.py'))
q = importlib.util.module_from_spec(spec); spec.loader.exec_module(q)
bspec = importlib.util.spec_from_file_location('qb', str(ROOT / 'out' / 'baseline' / 'sandbox' / 'qqqf.py'))
qb = importlib.util.module_from_spec(bspec); bspec.loader.exec_module(qb)


def jdump(obj, path):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=lambda o: float(o)
                                     if isinstance(o, (np.floating, np.integer)) else str(o)), encoding='utf-8')


def decode_f32(path, sr=SR):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(sr),
                        '-f', 'f32le', '-'], capture_output=True)
    return np.frombuffer(r.stdout, np.float32).copy()


def save_wav16(x, path, sr=SR):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    y = np.round(np.clip(np.asarray(x, dtype=np.float64), -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())


def extract_wav(media, out_wav, sr=SR, native=False):
    if native:
        pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                                        'stream=sample_rate', '-of', 'json', str(media)],
                                       capture_output=True, text=True).stdout)
        sr = int(pr['streams'][0]['sample_rate'])
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(media), '-vn', '-ac', '1', '-ar', str(sr),
                        '-f', 's16le', '-'], capture_output=True)
    x = np.frombuffer(r.stdout, '<i2')
    Path(out_wav).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.tobytes())
    return sr, len(x)


def spec_db(x, sr=SR, fmax=8000, max_frames=2600):
    f, t, S = spectrogram(x.astype(np.float64), fs=sr, nperseg=1024, noverlap=768, window='hann', mode='magnitude')
    Sdb = 20.0 * np.log10(S + 1e-7)
    m = f <= fmax
    dec = max(1, Sdb.shape[1] // max_frames)
    return f[m], t[::dec], Sdb[m][:, ::dec]


def plot_one_spec(x, sr, path, title, fmax=8000, vmin=-95, vmax=-15, mark=None):
    f, t, S = spec_db(x, sr, fmax)
    fig, ax = plt.subplots(figsize=(11.5, 3.6), dpi=110)
    im = ax.pcolormesh(t, f, S, shading='auto', cmap='magma', vmin=vmin, vmax=vmax)
    if mark:
        for t0, t1, lab in mark:
            ax.axvspan(t0, t1, color='cyan', alpha=0.10)
            ax.text((t0 + t1) / 2, fmax * 0.93, lab, color='cyan', fontsize=8, ha='center', va='top')
    ax.set_xlabel('время, с'); ax.set_ylabel('частота, Гц'); ax.set_title(title, fontsize=10)
    fig.colorbar(im, ax=ax, pad=0.01, label='дБ')
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def plot_spec_pair(xb, xa, sr, path, title_b, title_a, fmax=8000, vmin=-95, vmax=-15, marks_b=None, marks_a=None):
    fig, axes = plt.subplots(2, 1, figsize=(11.5, 6.2), dpi=110, sharex=False)
    for ax, x, title, marks in ((axes[0], xb, title_b, marks_b), (axes[1], xa, title_a, marks_a)):
        f, t, S = spec_db(x, sr, fmax)
        im = ax.pcolormesh(t, f, S, shading='auto', cmap='magma', vmin=vmin, vmax=vmax)
        if marks:
            for t0, t1, lab in marks:
                ax.axvspan(t0, t1, color='cyan', alpha=0.10)
                ax.text((t0 + t1) / 2, fmax * 0.93, lab, color='cyan', fontsize=8, ha='center', va='top')
        ax.set_ylabel('частота, Гц'); ax.set_title(title, fontsize=10)
        fig.colorbar(im, ax=ax, pad=0.01, label='дБ')
    axes[1].set_xlabel('время, с')
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


# ═══════════════════ 1. SYNC / 35 клипов ═══════════════════
def ab_sync():
    d = AB / 'sync'; d.mkdir(parents=True, exist_ok=True)
    sr_b, n_b = extract_wav(BASE / 'result.mp4', d / 'before_result_audio.wav')
    sr_a, n_a = extract_wav(FIX / 'result.mp4', d / 'after_result_audio.wav')
    xb = decode_f32(BASE / 'result.mp4'); xa = decode_f32(FIX / 'result.mp4')
    plot_spec_pair(xb, xa, SR, d / 'sync_spectrogram_before_after.png',
                   f'ДО: {n_b / SR:.3f} с (34 клипа, аудио 96 кГц, хвост −199 мс, дрейф до −260 мс)',
                   f'ПОСЛЕ: {n_a / SR:.3f} с (35 клипов, 48 кГц, дрейф границ ≤16.7 мс, хвост 0)')
    bq = json.loads((QC / 'baseline_qc.json').read_text(encoding='utf-8'))
    fq = json.loads((QC / 'fixed_qc_final.json').read_text(encoding='utf-8'))
    fplan = json.loads((FIX / 'plan.json').read_text(encoding='utf-8'))
    series_b = bq['drift']['series']
    series_a = []
    prev = 0
    for k, it in enumerate(fplan['items'], 1):
        de = (it['frame_end'] / fplan['fps'] - it['timeline_end_sample'] / fplan['sr']) * 1000.0
        ds = (it['frame_start'] / fplan['fps'] - it['start_sample'] / fplan['sr']) * 1000.0
        series_a.append({'clip': k, 'text': it['text'], 'drift_end_ms': round(de, 2), 'drift_start_ms': round(ds, 2)})
    fig, ax = plt.subplots(figsize=(11.5, 4.4), dpi=110)
    ax.axhspan(-33, 33, color='green', alpha=0.10, label='допуск ±33 мс')
    ax.axhline(0, color='gray', lw=0.8)
    ax.plot([s['clip'] for s in series_b], [s['drift_ms'] for s in series_b], '-o', ms=3.5, color='#d62728',
            label=f"ДО (34 клипа, 1 проход): макс {bq['drift']['worst_drift_ms']:.1f} мс, конец {bq['drift']['end_drift_ms']:.1f} мс")
    ax.plot([s['clip'] for s in series_a], [s['drift_end_ms'] for s in series_a], '-s', ms=3.5, color='#1f77b4',
            label=f"ПОСЛЕ (35 клипов): макс {fq['av']['max_boundary_drift_ms']:.1f} мс, конец {fq['av']['end_drift_ms']:.1f} мс")
    ax.set_xlabel('номер клипа'); ax.set_ylabel('накопленный A/V-дрейф, мс')
    ax.set_title('A/V-дрейф на стресс-ролике (79 слов, 34→35 клипов, 30 fps)')
    ax.grid(alpha=0.3); ax.legend(fontsize=8, loc='lower left')
    fig.tight_layout(); fig.savefig(d / 'sync_drift.png'); plt.close(fig)
    # waveform compare (first 12 s)
    fig, axes = plt.subplots(2, 1, figsize=(11.5, 4.2), dpi=110, sharex=True)
    n = 12 * SR
    t = np.arange(n) / SR
    axes[0].plot(t, xb[:n], lw=0.5, color='#d62728'); axes[0].set_title('ДО: аудио result.mp4 (первые 12 с; хвост 54.03 с обрезан до 53.83 с)', fontsize=9)
    axes[1].plot(t, xa[:n], lw=0.5, color='#1f77b4'); axes[1].set_title('ПОСЛЕ: аудио result.mp4 (первые 12 с; 55.30 с = 1659 кадров ровно)', fontsize=9)
    for ax in axes: ax.set_ylabel('амплитуда'); ax.grid(alpha=0.25)
    axes[1].set_xlabel('время, с')
    fig.tight_layout(); fig.savefig(d / 'sync_waveform_first12s.png'); plt.close(fig)
    shutil.copyfile(FIX / 'master.wav', d / 'after_master_float.wav')
    metrics = {
        'zone': 'sync_stress_79_tokens',
        'baseline': {'clips': bq['coverage']['items'], 'video_frames': int(bq['video']['nb_frames']),
                     'video_duration_s': float(bq['video']['duration']), 'audio_duration_s': float(bq['audio']['duration']),
                     'wav_duration_s': bq['clipping']['wav_duration'], 'audio_sr': int(bq['audio']['sample_rate']),
                     'max_abs_drift_ms': bq['drift']['max_abs_drift_ms'], 'end_drift_ms': bq['drift']['end_drift_ms'],
                     'clips_start_time_0.033': bq['drift']['clips_with_start_time_gt0'],
                     'container_duration_s': bq['container']['duration']},
        'fixed': {'clips': fq['clips'], 'subclips': fq['subclips'], 'video_frames': fq['video']['nb_frames'],
                  'video_duration_s': fq['video']['duration'], 'audio_duration_s': fq['audio']['duration'],
                  'wav_duration_s': fq['av']['wav_duration'], 'audio_sr': int(fq['audio']['sample_rate']),
                  'max_abs_drift_ms': fq['av']['max_boundary_drift_ms'], 'end_drift_ms': fq['av']['end_drift_ms'],
                  'planned_frames_match': fq['av']['planned_frames_match'],
                  'clips_start_time_0.033': sum(1 for c in FIX.glob('v*.mp4') if float(json.loads(
                      subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                      'stream=start_time', '-of', 'json', str(c)], capture_output=True, text=True).stdout
                  )['streams'][0].get('start_time', 0)) > 0.0005),
                  'container_duration_s': fq['container']['duration']},
        'clip_sequence_fixed': series_a,
        'clip_sequence_baseline': [{'clip': s['clip'], 'text': s['text'], 'drift_ms': s['drift_ms']} for s in series_b],
    }
    jdump(metrics, d / 'metrics.json')
    return metrics


# ═══════════════════ 2. SPLICE ═══════════════════
def ab_splice():
    d = AB / 'splice'; d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE_SPLICE / 'audio.wav', d / 'before_audio.wav')
    shutil.copyfile(FIX_SPLICE / 'audio.wav', d / 'after_audio.wav')
    extract_wav(BASE_SPLICE / 'result.mp4', d / 'before_result_audio.wav')
    extract_wav(FIX_SPLICE / 'result.mp4', d / 'after_result_audio.wav')
    xb, sr_b = q._read_wav_float(d / 'before_audio.wav')
    xa, sr_a = q._read_wav_float(d / 'after_audio.wav')
    # стыки ДО: по кускам базового плана
    items_b = [
        [(str(ROOT / r'out\baseline\sandbox\19427324005040.mp4'), 13.83, 14.10),
         (str(ROOT / r'out\baseline\sandbox\tts_a.mp4'), 7.745, 8.34)],
        [(str(ROOT / r'out\baseline\sandbox\tts_b.mp4'), 11.28, 11.64),
         (str(ROOT / r'out\baseline\sandbox\tts_c.mp4'), 22.86, 23.55)],
    ]
    joints_b, cur = [], 0
    for it in items_b:
        l0 = len(qb.process_audio_item([it[0]], 'splice'))
        y = qb.process_audio_item(it, 'splice')
        joints_b.append({'sample': cur + l0, 'item': len(joints_b), 'piece': 0})
        cur += len(y) + int(0.08 * sr_b)
    cb = q.click_stats(xb, joints_b, sr_b)
    plan_a = json.loads((FIX_SPLICE / 'plan.json').read_text(encoding='utf-8'))
    joints_a = plan_a['joints']
    ca = q.click_stats(xa, joints_a, sr_a)
    asr_b = q.run_vosk_file(BASE_SPLICE / 'result.mp4')
    asr_a = q.run_vosk_file(FIX_SPLICE / 'result.mp4')
    # график зума вокруг худшего стыка
    wb = cb['joints'][int(np.argmax([j['jump'] for j in cb['joints']]))]['sample']
    wa = ca['joints'][int(np.argmax([j['jump'] for j in ca['joints']]))]['sample']
    fig, axes = plt.subplots(2, 1, figsize=(11.5, 4.8), dpi=110)
    for ax, x, j, sr, title, col in (
            (axes[0], xb, wb, sr_b, f"ДО: стык «все»|«хорошо» (ориг.+TTS), сэмпл {wb}, |Δ|={cb['max_jump']:.4f} ({cb['max_jump_dbfs']} dBFS), {cb['max_ratio_p95']}×p95", '#d62728'),
            (axes[1], xa, wa, sr_a, f"ПОСЛЕ: стык «все»|«хорошо» (tts_a+tts_a, equal-power 5 мс), сэмпл {wa}, |Δ|={ca['max_jump']:.4f} ({ca['max_jump_dbfs']} dBFS), {ca['max_ratio_p95']}×p95", '#1f77b4')):
        k = int(0.015 * sr); tt = (np.arange(j - k, j + k) - j) * 1000.0 / sr
        ax.plot(tt, x[j - k:j + k], '-o', ms=2, lw=1.0, color=col)
        ax.axvline(0, color='gray', ls='--', lw=0.8); ax.axvspan(-2.5, 2.5, color='green', alpha=0.08)
        ax.set_title(title, fontsize=9); ax.set_ylabel('амплитуда'); ax.grid(alpha=0.3)
    axes[1].set_xlabel('относительно стыка, мс')
    fig.tight_layout(); fig.savefig(d / 'splice_zoom_joint.png'); plt.close(fig)
    plot_one_spec(xb, sr_b, d / 'splice_spec_before.png',
                  f"ДО: splice-выход, 2 клипа × 2 куска, max|Δ|={cb['max_jump']:.4f} ({cb['max_jump_dbfs']} dBFS)", mark=[(j['sample'] / sr_b - 0.02, j['sample'] / sr_b + 0.02, 'стык') for j in joints_b])
    plot_one_spec(xa, sr_a, d / 'splice_spec_after.png',
                  f"ПОСЛЕ: splice-выход, 2 клипа × 2 куска (один голос), max|Δ|={ca['max_jump']:.4f} ({ca['max_jump_dbfs']} dBFS)", mark=[(j['sample'] / sr_a - 0.02, j['sample'] / sr_a + 0.02, 'стык') for j in joints_a])
    metrics = {
        'zone': 'splice_click',
        'text': 'всехорошо всехорошо',
        'baseline': {'n_joints': cb['n_joints'], 'max_jump': cb['max_jump'], 'max_jump_dbfs': float(cb['max_jump_dbfs']),
                     'max_ratio_med': cb['max_ratio'], 'max_ratio_p95': cb['max_ratio_p95'],
                     'joints': cb['joints'], 'asr_text': ' '.join(asr_b),
                     'pieces': [['19427324005040.mp4:13.830-14.100 («все», ориг.)', 'tts_a.mp4:7.745-8.340 («хорошо» TTS)'],
                                ['tts_b.mp4:11.280-11.640 («все» TTS)', 'tts_c.mp4:22.860-23.550 («хорошо» TTS)']],
                     'audio_sr': sr_b, 'n_subclips': 2},
        'fixed': {'n_joints': ca['n_joints'], 'max_jump': ca['max_jump'], 'max_jump_dbfs': float(ca['max_jump_dbfs']),
                  'max_ratio_med': ca['max_ratio'], 'max_ratio_p95': ca['max_ratio_p95'],
                  'joints': ca['joints'], 'asr_text': ' '.join(asr_a),
                  'pieces': [[f"{s['file'].split(chr(92))[-1]}:{s['a']:.3f}-{s['b']:.3f}" for s in it['segs']] for it in plan_a['items']],
                  'audio_sr': sr_a, 'n_subclips': len(plan_a['subclips'])},
    }
    jdump(metrics, d / 'metrics.json')
    return metrics
