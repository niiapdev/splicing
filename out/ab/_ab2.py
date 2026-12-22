# -*- coding: utf-8 -*-
"""Генерация всех A/B-артефактов в out/ab: sync, splice, trim, loudness, video, morph.
Запуск: python out/ab/_ab2.py [zone ...]  (без аргументов — все зоны)."""
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

AB = Path(__file__).resolve().parent
ROOT = AB.parents[1]
sys.path.insert(0, str(AB))
spec_ab = importlib.util.spec_from_file_location('ab1', str(AB / '_ab1.py'))
ab1 = importlib.util.module_from_spec(spec_ab)
spec_ab.loader.exec_module(ab1)
q = ab1.q
qb = ab1.qb
jdump = ab1.jdump
decode_f32 = ab1.decode_f32
extract_wav = ab1.extract_wav
save_wav16 = ab1.save_wav16
plot_spec_pair = ab1.plot_spec_pair
plot_one_spec = ab1.plot_one_spec

QC = ab1.QC
SR = 48000
FIX = ab1.FIX
BASE = ab1.BASE
TRIM = ab1.TRIM


def _ff(args):
    r = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.stdout + r.stderr


# ══════════════════════════ 3. ENERGY_TRIM ══════════════════════════
def ab_trim():
    d = TRIM
    d.mkdir(parents=True, exist_ok=True)
    cases = {}
    for key, fname, title in (
            ('a_fricative', 'case_a', 'A: тихий фрикатив 90 мс (RMS 0.005) после гласной 300 мс'),
            ('b_real_speech_music', 'case_b_real', 'B (реальная TTS-речь «собрались здесь чтобы сказать» в музыкальной подложке 0.5 с + 0.5 с)'),
            ('c_synth_music', 'case_c_synth', 'C: синтетика (музыка+тон+музыка) — VAD не видит речи, честный фолбэк')):
        xi, sr = q._read_wav_float(d / f'{fname}_input.wav')
        xb, _ = q._read_wav_float(d / f'{fname}_before.wav')
        xa, _ = q._read_wav_float(d / f'{fname}_after.wav')
        # график: вход / ДО / ПОСЛЕ
        fig, axes = plt.subplots(3, 1, figsize=(11.5, 5.6), dpi=110)
        for ax, x, lab, col in ((axes[0], xi, 'вход (фикстура)', '#444444'),
                                (axes[1], xb, 'ДО: energy_trim (медиана 15%)', '#d62728'),
                                (axes[2], xa, 'ПОСЛЕ: VAD Silero + абсолютный пол + margin 30 мс', '#1f77b4')):
            t = np.arange(len(x)) / sr
            ax.plot(t, x, lw=0.45, color=col)
            ax.set_xlim(0, max(0.05, len(xi) / sr))
            ax.set_title(f'{lab} — {len(x) / sr * 1000:.1f} мс', fontsize=9, loc='left')
            ax.set_ylabel('амплитуда'); ax.grid(alpha=0.25)
        if key == 'a_fricative':
            for ax in axes:
                ax.axvspan(0.300, 0.390, color='orange', alpha=0.15)
        if key == 'b_real_speech_music':
            for ax in axes:
                ax.axvspan(0.500, 3.110, color='green', alpha=0.10)
                ax.text(1.8, ax.get_ylim()[1] * 0.8 if ax.get_ylim()[1] > 0 else 0.05, 'речь (истинные границы 0.50–3.11 с)',
                        ha='center', fontsize=7.5, color='green')
        axes[2].set_xlabel('время, с')
        fig.suptitle(title, fontsize=10)
        fig.tight_layout(); fig.savefig(d / f'trim_{key}.png'); plt.close(fig)
        cases[key] = {'input_ms': round(len(xi) / sr * 1000, 1), 'before_ms': round(len(xb) / sr * 1000, 1),
                      'after_ms': round(len(xa) / sr * 1000, 1), 'sr': sr}

    # детальные метрики
    # A: сколько фрикатива сохранено (после 300 мс гласной)
    xb, sr = q._read_wav_float(d / 'case_a_before.wav')
    xa, _ = q._read_wav_float(d / 'case_a_after.wav')
    cases['a_fricative'].update({
        'fricative_true_ms': 90.0,
        'fricative_kept_before_ms': round(max(0.0, len(xb) / sr * 1000 - 300.0), 1),
        'fricative_kept_after_ms': round(max(0.0, len(xa) / sr * 1000 - 300.0), 1),
        'asr_note': 'синтетический тон+шум, ASR неприменим'})
    # B: где речь в after (нормированная корреляция с исходным сегментом речи)
    xi, sr = q._read_wav_float(d / 'case_b_real_input.wav')
    xb, _ = q._read_wav_float(d / 'case_b_real_before.wav')
    xa, _ = q._read_wav_float(d / 'case_b_real_after.wav')
    s0, s1 = int(0.500 * sr), int(3.110 * sr)
    seg = xi[s0:s1].astype(np.float64)
    seg = seg - seg.mean()
    ya = xa.astype(np.float64)
    if len(ya) >= len(seg):
        c = np.correlate(ya, seg, 'valid')
        k = int(np.argmax(c))
        e = np.sqrt(np.convolve(ya ** 2, np.ones(len(seg)), 'valid') + 1e-12)
        corr = float(c[k] / (np.linalg.norm(seg) * e[k] + 1e-12))
        extra_before_ms = k / sr * 1000
        extra_after_ms = (len(ya) - k - len(seg)) / sr * 1000
    else:
        k, corr, extra_before_ms, extra_after_ms = -1, 0.0, None, None
    rms = lambda x: float(np.sqrt(np.mean(np.asarray(x[:int(0.1 * sr)], dtype=np.float64) ** 2)))
    cases['b_real_speech_music'].update({
        'speech_true_bounds_s': [0.5, 3.11], 'speech_true_ms': 2610.0,
        'speech_found_in_after_at_s': round(k / sr, 3) if k >= 0 else None,
        'speech_corr_after': round(corr, 5),
        'music_before_ms': 1000.0,
        'music_after_ms': round((extra_before_ms or 0) + (extra_after_ms or 0), 1),
        'music_removed_pct': round(100.0 * (1.0 - ((extra_before_ms or 0) + (extra_after_ms or 0)) / 1000.0), 1),
        'music_rms_first_100ms_input': round(rms(xi), 4),
        'music_rms_first_100ms_before': round(rms(xb), 4),
        'music_rms_first_100ms_after': round(rms(xa), 4),
        'asr_input': ' '.join(q.run_vosk_file(d / 'case_b_real_input.wav')),
        'asr_before': ' '.join(q.run_vosk_file(d / 'case_b_real_before.wav')),
        'asr_after': ' '.join(q.run_vosk_file(d / 'case_b_real_after.wav')),
    })
    xc, sr = q._read_wav_float(d / 'case_c_synth_input.wav')
    xcb, _ = q._read_wav_float(d / 'case_c_synth_before.wav')
    xca, _ = q._read_wav_float(d / 'case_c_synth_after.wav')
    probs = q._vad_probs(xc, sr)
    cases['c_synth_music'].update({
        'vad_max_prob': None if probs is None else round(float(np.max(probs)), 4),
        'vad_speech_frames': None if probs is None else int(np.sum(probs > 0.5)),
        'before_equals_input': bool(len(xcb) == len(xc) and np.allclose(xcb, xc, atol=1e-4)),
        'after_equals_input': bool(len(xca) == len(xc) and np.allclose(xca, xc, atol=1e-4)),
        'note': 'VAD не нашёл речь → фолбэк: границы не трогаются (честный отказ от обрезки)'})
    jdump(cases, d / 'metrics.json')
    return cases


# ══════════════════════════ 4. LOUDNESS ══════════════════════════
def ab_loudness():
    import pyloudnorm as pyln
    d = AB / 'loudness'; d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE / 'audio.wav', d / 'before_audio.wav')
    shutil.copyfile(FIX / 'audio.wav', d / 'after_audio.wav')
    shutil.copyfile(FIX / 'master.wav', d / 'after_master.wav')
    extract_wav(BASE / 'result.mp4', d / 'before_result_audio.wav')
    extract_wav(FIX / 'result.mp4', d / 'after_result_audio.wav')
    xb = decode_f32(BASE / 'result.mp4')
    xa = decode_f32(FIX / 'result.mp4')
    bq = json.loads((QC / 'baseline_qc.json').read_text(encoding='utf-8'))
    fq = json.loads((QC / 'fixed_qc_final.json').read_text(encoding='utf-8'))
    plot_spec_pair(xb, xa, SR, d / 'loudness_spectrogram_before_after.png',
                   f"ДО: result.mp4 audio 96 кГц, I={bq['loudness']['result']['I']} LUFS, TP={bq['loudness']['result']['TP']} dBTP",
                   f"ПОСЛЕ: result.mp4 audio 48 кГц, I={fq['loudness']['result']['I']} LUFS, TP={fq['loudness']['result']['TP']} dBTP")
    # RMS-огибающая 100 мс
    def env(x, win=4800):
        n = len(x) // win
        return np.arange(n) * win / SR, 20 * np.log10(np.sqrt(np.mean(x[:n * win].reshape(n, win).astype(np.float64) ** 2, axis=1)) + 1e-9)
    tb, eb = env(xb); ta, ea = env(xa)
    fig, ax = plt.subplots(figsize=(11.5, 3.8), dpi=110)
    ax.plot(tb, eb, lw=0.8, color='#d62728', label='ДО: result.mp4 (96 кГц)')
    ax.plot(ta, ea, lw=0.8, color='#1f77b4', alpha=0.85, label='ПОСЛЕ: result.mp4 (48 кГц)')
    ax.set_xlabel('время, с'); ax.set_ylabel('RMS, dBFS (окно 100 мс)')
    ax.set_title('RMS-огибающая итогового аудио: baseline (loudnorm 1 pass, 34 клипа) vs фикс (volume+alimiter, 35 клипов)')
    ax.grid(alpha=0.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(d / 'loudness_rms_envelope.png'); plt.close(fig)

    # по-элементная K-взвешенная громкость (pyloudnorm) ДО и ПОСЛЕ
    def item_loudness(plan_items, proc, kindkey='kind', segs_is_dict=False):
        meter = pyln.Meter(48000)
        rows = []
        for ph, segs, kind in plan_items:
            if segs_is_dict:
                arg = [(s['file'], float(s['a']), float(s['b'])) for s in segs]
            else:
                arg = segs
            y = proc(arg, kind)
            if isinstance(y, tuple):
                y = y[0]
            if y is None:
                continue
            rms = float(np.sqrt(np.mean(np.asarray(y, dtype=np.float64) ** 2)))
            pk = float(np.max(np.abs(y)))
            l = float(meter.integrated_loudness(y.astype(np.float64))) if len(y) >= int(0.4 * 48000) else None
            rows.append({'text': ph, 'dur_s': round(len(y) / 48000.0, 3), 'rms': round(rms, 4),
                         'peak': round(pk, 4), 'lufs': None if l is None or math.isnan(l) else round(l, 2)})
        return rows

    # baseline plan.txt 34 элемента
    lines = (BASE / 'plan.txt').read_text(encoding='utf-8').splitlines()
    bitems, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip() or ln.startswith('MISSING'):
            i += 1; continue
        kind, ph, n = ln.split('\t')[:3]
        segs = []
        for k in range(int(n)):
            i += 1
            a, b, f = lines[i].strip().split('\t')
            segs.append((f, float(a), float(b)))
        bitems.append((ph, segs, kind)); i += 1
    brows = item_loudness(bitems, qb.process_audio_item)
    fplan = json.loads((FIX / 'plan.json').read_text(encoding='utf-8'))
    fitems = [(it['text'], it['segs'], it['kind']) for it in fplan['items']]
    frows = item_loudness(fitems, q.process_audio_item, segs_is_dict=True)
    bl = [r['lufs'] for r in brows if r['lufs'] is not None]
    fl = [r['lufs'] for r in frows if r['lufs'] is not None]

    def spread(v):
        return {'n_measurable': len(v), 'min': round(min(v), 2), 'max': round(max(v), 2),
                'range_lu': round(max(v) - min(v), 2), 'std_lu': round(float(np.std(v)), 2),
                'mean_lufs': round(float(np.mean(v)), 2)}
    # график распределения
    fig, ax = plt.subplots(figsize=(9.5, 3.6), dpi=110)
    ax.hist(bl, bins=np.arange(-23.0, -16.6, 0.25), color='#d62728', alpha=0.6, label=f'ДО: RMS-норма (разброс {max(bl) - min(bl):.2f} LU)')
    ax.hist(fl, bins=np.arange(-23.0, -16.6, 0.25), color='#1f77b4', alpha=0.6, label=f'ПОСЛЕ: K-взвеш. норма (разброс {max(fl) - min(fl):.2f} LU)')
    ax.set_xlabel('громкость элемента, LUFS (pyloudnorm BS.1770)'); ax.set_ylabel('число элементов')
    ax.set_title('Громкость элементов плана до/после: RMS 0.09 не равен LUFS')
    ax.grid(alpha=0.3); ax.legend(fontsize=8); fig.tight_layout()
    fig.savefig(d / 'loudness_item_hist.png'); plt.close(fig)
    metrics = {
        'zone': 'loudness',
        'baseline': {'integrated_lufs': bq['loudness']['result']['I'], 'true_peak_dbtp': bq['loudness']['result']['TP'],
                     'lra': bq['loudness']['result']['LRA'], 'audio_sr': int(bq['audio']['sample_rate']),
                     'result_clipped_samples': bq['clipping']['result_clipped_samples_ge_0.9999'],
                     'wav_max_abs': bq['clipping']['wav_max_abs'],
                     'items_loudness': spread(bl), 'items': brows},
        'fixed': {'integrated_lufs': fq['loudness']['result']['I'], 'true_peak_dbtp': fq['loudness']['result']['TP'],
                  'lra': fq['loudness']['result']['LRA'], 'audio_sr': int(fq['audio']['sample_rate']),
                  'result_clipped_samples': fq['clipping']['result_clipped_samples_ge_0.9999'],
                  'wav_max_abs': fq['clipping']['wav_max_abs'], 'master_max_abs': fq['clipping'].get('master_max_abs'),
                  'master_clipped_at_1.0': fq['clipping'].get('master_clipped_at_1.0'),
                  'items_loudness': spread(fl), 'items': frows},
        'target': {'integrated_lufs': -16.0, 'tolerance_lu': 0.5, 'true_peak_dbtp_max': -1.5},
    }
    jdump(metrics, d / 'metrics.json')
    return metrics


# ══════════════════════════ 5. VIDEO ══════════════════════════
def _ffmpeg_ssim(main, ref):
    out = _ff(['ffmpeg', '-hide_banner', '-i', str(main), '-i', str(ref), '-lavfi',
               '[0:v][1:v]ssim', '-f', 'null', '-'])
    m = re.findall(r'SSIM.*?All:\s*([0-9.]+)', out)
    return float(m[-1]) if m else None


def _ffmpeg_psnr(main, ref):
    out = _ff(['ffmpeg', '-hide_banner', '-i', str(main), '-i', str(ref), '-lavfi',
               '[0:v][1:v]psnr', '-f', 'null', '-'])
    m = re.findall(r'PSNR.*?average:([0-9.inf]+)', out)
    return float(m[-1]) if m else None


def _scene_changes(clip):
    out = _ff(['ffmpeg', '-hide_banner', '-i', str(clip), '-vf',
               "select='gt(scene,0.25)',metadata=print:file=-", '-an', '-f', 'null', '-'])
    ts = [float(x) for x in re.findall(r'pts_time:([0-9.]+)', out)]
    return sorted(set(round(t, 3) for t in ts))


def _grab_frame(clip, t, path, w=480):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', str(clip), '-frames:v', '1',
                    '-vf', f'scale={w}:-2', str(path)], capture_output=True)
    return path.exists()


def ab_video():
    d = AB / 'video'; d.mkdir(parents=True, exist_ok=True)
    tmp = ROOT / 'out' / 'audit' / 'tmp'
    ref = tmp / 'real_ref.mkv'; pass1 = tmp / 'real_clip.mp4'; pass2 = tmp / 'real_reenc.mp4'
    # 1) двойное кодирование: SSIM к lossless-референсу и PSNR pass2/pass1
    de = {}
    if ref.exists() and pass1.exists() and pass2.exists():
        de = {'ref_bytes': ref.stat().st_size, 'pass1_bytes': pass1.stat().st_size, 'pass2_bytes': pass2.stat().st_size,
              'ssim_pass1_vs_ref': _ffmpeg_ssim(pass1, ref), 'ssim_pass2_vs_ref': _ffmpeg_ssim(pass2, ref),
              'psnr_pass2_vs_pass1_db': _ffmpeg_psnr(pass2, pass1),
              'size_growth_pass2_pct': round(100.0 * (pass2.stat().st_size - pass1.stat().st_size) / pass1.stat().st_size, 1)}
    # 2) одно кодирование в фиксе: покадровый framemd5 result == конкатенация v*.mp4
    def framemd5(path):
        out = _ff(['ffmpeg', '-hide_banner', '-v', 'error', '-i', str(path), '-map', '0:v:0', '-f', 'framemd5', '-'])
        return [ln.split(',')[-1].strip() for ln in out.splitlines() if ln and not ln.startswith('#')]
    md5_res = framemd5(FIX / 'result.mp4')
    md5_clips = []
    for c in sorted(FIX.glob('v*.mp4')):
        md5_clips += framemd5(c)
    same = sum(1 for a, b in zip(md5_res, md5_clips) if a == b)
    fq = json.loads((QC / 'fixed_qc_final.json').read_text(encoding='utf-8'))
    bq = json.loads((QC / 'baseline_qc.json').read_text(encoding='utf-8'))
    single_pass = {'result_frames': len(md5_res), 'concat_clip_frames': len(md5_clips),
                   'frames_bit_exact': same, 'equal': bool(md5_res == md5_clips)}
    # 3) loop vs tpad: сегмент у конца исходника (29.5 с), цель 90 кадров = 3.0 с
    src = ROOT / '19427324005040.mp4'
    before_clip = d / 'loop_before.mp4'; after_clip = d / 'loop_after.mp4'
    _ff(['ffmpeg', '-v', 'error', '-y', '-ss', '29.500', '-stream_loop', '-1', '-i', str(src), '-t', '3.0', '-an',
         '-vf', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30',
         '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p',
         '-video_track_timescale', '30000', str(before_clip)])
    q._SEEK_CORR[str(src)] = 0.0
    q.render_video_item(0, (str(src), 29.5, 30.10), 90, d)   # создаст v0000.mp4
    shutil.move(str(d / 'v0000.mp4'), str(after_clip))
    def probe_v(p):
        st = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                        'stream=nb_frames,start_time,duration', '-of', 'json', str(p)],
                                       capture_output=True, text=True).stdout)['streams'][0]
        return {'nb_frames': int(st['nb_frames']), 'start_time': st.get('start_time'),
                'duration': float(st.get('duration', 0))}
    pv_b, pv_a = probe_v(before_clip), probe_v(after_clip)
    sc_b, sc_a = _scene_changes(before_clip), _scene_changes(after_clip)
    times = [0.2, 0.75, 1.5, 2.5]
    fig, axes = plt.subplots(2, len(times), figsize=(13.2, 4.6), dpi=105)
    for r, (clip, lab) in enumerate(((before_clip, f'ДО: -ss 29.5 -stream_loop -1 -t 3.0 (кадров {pv_b["nb_frames"]}, start_time {pv_b["start_time"]}, склеек сцены: {len(sc_b)})'),
                                     (after_clip, f'ПОСЛЕ: точный сегмент + tpad=clone (кадров {pv_a["nb_frames"]}, start_time {pv_a["start_time"]}, склеек сцены: {len(sc_a)})'))):
        for c, t in enumerate(times):
            fp = d / f'_f_{r}_{c}.png'
            _grab_frame(clip, t, fp)
            im = plt.imread(str(fp))
            axes[r, c].imshow(im); axes[r, c].set_xticks([]); axes[r, c].set_yticks([])
            axes[r, c].set_title(f't = {t:.2f} с', fontsize=9)
            if c == 0:
                axes[r, c].set_ylabel(lab, fontsize=7.5)
        fp and None
    fig.suptitle('B8: зацикливание всего файла (-stream_loop) vs клонирование последнего кадра (tpad=clone); seek 29.5 с у конца 30.1-с исходника', fontsize=10)
    fig.tight_layout(); fig.savefig(d / 'loop_jump_contact_sheet.png'); plt.close(fig)
    for fp in d.glob('_f_*.png'):
        fp.unlink()
    metrics = {
        'zone': 'video_double_encode_loop',
        'encoding': {
            'baseline': {'video_encode_passes': 2, 'preset_crf': 'veryfast crf22 -> medium crf20',
                         'clip_encoder': 'veryfast/crf22', 'final_encoder': 'medium/crf20 + AAC 192k',
                         'final_cmd_inputs_stress': bq['final_cmd']['n_inputs'],
                         'final_cmd_chars_stress': bq['final_cmd']['chars'],
                         'video_bitrate_bps': int(bq['video']['bit_rate']), 'container_bytes': bq['container']['size_bytes'],
                         'time_base': bq['video']['time_base'], 'clips_start_time_0.033': bq['drift']['clips_with_start_time_gt0']},
            'fixed': {'video_encode_passes': 1, 'preset_crf': 'veryfast crf22 -> copy',
                      'clip_encoder': 'veryfast/crf22', 'final_mux': 'concat demuxer -c:v copy + AAC 192k -ar 48000 -ac 1',
                      'final_cmd_inputs_stress': 2, 'final_cmd_chars_stress': bq['fixed_cmd_estimate']['chars'],
                      'video_bitrate_bps': int(fq['video']['bit_rate']), 'container_bytes': fq['container']['size_bytes'],
                      'time_base': fq['video']['time_base'], 'clips_start_time_0.033': 0},
            'double_encode_measure': de,
            'single_pass_proof': single_pass,
        },
        'loop_vs_tpad': {
            'source': '19427324005040.mp4', 'seek_s': 29.5, 'target_frames': 90,
            'baseline': {'command': '-ss 29.5 -stream_loop -1 -i src -t 3.0 (veryfast crf22)',
                         **pv_b, 'scene_changes': sc_b},
            'fixed': {'command': 'render_video_item: -ss 29.5 -t segdur -i src + tpad=stop_mode=clone,trim=end_frame=90',
                      **pv_a, 'scene_changes': sc_a},
            'contact_sheet': 'loop_jump_contact_sheet.png',
        },
    }
    jdump(metrics, d / 'metrics.json')
    return metrics


# ══════════════════════════ 6. MORPH / ASR / DETERMINISM ══════════════════════════
def ab_morph():
    d = AB / 'morph'; d.mkdir(parents=True, exist_ok=True)
    bq = json.loads((QC / 'baseline_qc.json').read_text(encoding='utf-8'))
    fq = json.loads((QC / 'fixed_qc_final.json').read_text(encoding='utf-8'))
    base_root = ROOT / 'out' / 'msg_1797830096'
    fix_root = ab1.ROOT_DEMO
    # WAV + спектрограммы корневого DEMO
    extract_wav(base_root / 'result.mp4', d / 'root_demo_before_audio.wav')
    extract_wav(fix_root / 'result.mp4', d / 'root_demo_after_audio.wav')
    xb = decode_f32(base_root / 'result.mp4'); xa = decode_f32(fix_root / 'result.mp4')
    asr_b = q.run_vosk_file(base_root / 'result.mp4')
    asr_a = q.run_vosk_file(fix_root / 'result.mp4')
    raw_exp = (ROOT / 'out' / 'baseline' / 'root_expected.txt').read_text(encoding='utf-8-sig')
    exp_root = re.sub(r'[^а-яёa-z0-9]+', ' ', raw_exp.lower().replace('ё', 'е')).split()
    lcs_b, _, _ = q._lcs_match(exp_root, asr_b)
    lcs_a, _, _ = q._lcs_match(exp_root, asr_a)
    plot_one_spec(xb, SR, d / 'root_demo_before_spec.png',
                  f"ДО: корневой demo, {len(xb) / SR:.3f} с, 2 клипа, покрытие 2/11, ASR LCS {lcs_b}/{len(exp_root)}: «{' '.join(asr_b)}»", fmax=8000)
    plot_one_spec(xa, SR, d / 'root_demo_after_spec.png',
                  f"ПОСЛЕ: корневой demo, {len(xa) / SR:.3f} с, 6 клипов (14 субклипов), покрытие 6/11, ASR LCS {lcs_a}/{len(exp_root)}: «{' '.join(asr_a)}»", fmax=8000)
    # baseline root demo plan info
    bplan = (base_root / 'plan.txt').read_text(encoding='utf-8')
    fplan_root = json.loads((fix_root / 'plan.json').read_text(encoding='utf-8'))
    # фикс: «в вдохновение»
    morph_fix = json.loads((ab1.MORPH_AFTER / 'plan.json').read_text(encoding='utf-8'))
    morph_asr = ' '.join(q.run_vosk_file(ab1.MORPH_AFTER / 'result.mp4'))
    shutil.copyfile(ab1.MORPH_AFTER / 'audio.wav', d / 'morph_after_audio.wav')
    extract_wav(ab1.MORPH_AFTER / 'result.mp4', d / 'morph_after_result_audio.wav')
    xm, _ = q._read_wav_float(ab1.MORPH_AFTER / 'audio.wav')
    plot_one_spec(xm, SR, d / 'morph_after_spec.png',
                  f"ПОСЛЕ: «в вдохновение» — найдены оба слова (tts_a 13.11–13.20 + tts_c 14.04–15.12, conf 0.512), ASR: «{morph_asr}»", fmax=8000)
    # детерминизм: все фиксированные стресс-прогоны seed=0 в песочнице
    runs = []
    for md in sorted((QC / 'sandbox' / 'out').glob('msg_*')):
        pj = md / 'plan.json'
        if not pj.exists():
            continue
        try:
            pl = json.loads(pj.read_text(encoding='utf-8'))
        except Exception:
            continue
        if pl.get('version') == 4 and pl.get('seed') == 0 and len(pl.get('input_tokens', [])) == 79:
            runs.append({'dir': md.name, 'sha256': hashlib.sha256(pj.read_bytes()).hexdigest(),
                         'bytes': pj.stat().st_size, 'clips': len(pl['items']), 'total_frames': pl['total_frames']})
    hashes = sorted({r['sha256'] for r in runs})
    # график ASR/покрытие
    cases = ['стресс 79 слов', 'корневой demo (11 слов)', 'splice «всехорошо»']
    asr_base = [bq['asr_roundtrip']['lcs'] / bq['asr_roundtrip']['expected_words'],
                lcs_b / max(1, len(exp_root)), 2 / 2]
    asr_fix = [fq['asr_roundtrip']['lcs'] / fq['asr_roundtrip']['expected_words'],
               lcs_a / max(1, len(exp_root)), 2 / 2]
    cov_base = [bq['coverage']['coverage'], 2 / 11, 1.0]
    cov_fix = [fq['coverage']['coverage'], 6 / 11, 1.0]
    x = np.arange(len(cases)); w = 0.2
    fig, ax = plt.subplots(figsize=(10.5, 3.8), dpi=110)
    ax.bar(x - 1.5 * w, asr_base, w, color='#d62728', label='ASR LCS: ДО')
    ax.bar(x - 0.5 * w, asr_fix, w, color='#1f77b4', label='ASR LCS: ПОСЛЕ')
    ax.bar(x + 0.5 * w, cov_base, w, color='#ff9896', label='покрытие слов планом: ДО')
    ax.bar(x + 1.5 * w, cov_fix, w, color='#aec7e8', label='покрытие слов планом: ПОСЛЕ')
    for i in range(len(cases)):
        for off, val in ((-1.5, asr_base[i]), (-0.5, asr_fix[i]), (0.5, cov_base[i]), (1.5, cov_fix[i])):
            ax.text(x[i] + off * w, val + 0.015, f'{val:.2f}', ha='center', fontsize=7)
    ax.set_xticks(x); ax.set_xticklabels(cases, fontsize=8.5); ax.set_ylim(0, 1.16)
    ax.set_ylabel('доля от ожидаемых слов'); ax.set_title('ASR-round-trip (Vosk small-ru) и покрытие слов: ДО vs ПОСЛЕ')
    ax.grid(alpha=0.25, axis='y'); ax.legend(fontsize=7.5, loc='lower right', ncol=2); fig.tight_layout()
    fig.savefig(d / 'asr_coverage_bars.png'); plt.close(fig)
    metrics = {
        'zone': 'morphology_asr_determinism',
        'stress_79': {
            'baseline': {'asr_lcs': bq['asr_roundtrip']['lcs'], 'expected': bq['asr_roundtrip']['expected_words'],
                         'match_rate': bq['asr_roundtrip']['match_rate'],
                         'not_matched': bq['asr_roundtrip']['expected_not_matched'],
                         'asr_text': bq['asr_roundtrip']['asr_text'],
                         'clips': bq['coverage']['items'], 'coverage': bq['coverage']['coverage']},
            'fixed': {'asr_lcs': fq['asr_roundtrip']['lcs'], 'expected': fq['asr_roundtrip']['expected_words'],
                      'match_rate': fq['asr_roundtrip']['match_rate'],
                      'not_matched': fq['asr_roundtrip']['expected_not_matched'],
                      'asr_text': fq['asr_roundtrip']['asr_text'],
                      'clips': fq['clips'], 'coverage': fq['coverage']['coverage']}},
        'root_demo': {
            'expected_words': exp_root,
            'baseline': {'clips': 2, 'duration_s': round(len(xb) / SR, 3), 'coverage_tokens': 2, 'coverage': round(2 / 11, 4),
                         'asr_lcs': int(lcs_b), 'asr_text': ' '.join(asr_b), 'plan': bplan},
            'fixed': {'clips': len(fplan_root['items']), 'subclips': len(fplan_root['subclips']),
                      'duration_s': round(fplan_root['total_duration'], 3), 'coverage_tokens': 6, 'coverage': round(6 / 11, 4),
                      'asr_lcs': int(lcs_a), 'asr_text': ' '.join(asr_a),
                      'items': [{'text': it['text'], 'kind': it['kind']} for it in fplan_root['items']],
                      'skipped_or_missing': fplan_root.get('skipped', [])}},
        'splice_case': {
            'baseline': {'asr_text': 'все хорошо все хорошо', 'lcs': 2, 'expected': 2},
            'fixed': {'asr_text': 'все хорошо все хорошо', 'lcs': 2, 'expected': 2}},
        'morph_v_vdohnovenie': {
            'baseline': {'found': [], 'note': 'в старой БД слова «в» и «вдохновение» отсутствуют: пороги conf 0.90/0.75 и dur 0.12 (B17)',
                         'asr_text': None},
            'fixed': {'items': [{'text': it['text'], 'kind': it['kind'],
                                 'segs': [(s['file'].split('\\')[-1], s['a'], s['b']) for s in it['segs']]}
                                for it in morph_fix['items']],
                      'asr_text': morph_asr}},
        'determinism': {
            'description': 'все прогоны стресс-текста (79 токенов) с seed=0 на одной и той же БД песочницы',
            'runs': runs, 'unique_plan_sha256': hashes, 'identical': len(hashes) == 1 and len(runs) >= 2,
            'note': 'seed=1 даёт другой план (см. out/qc/splice_probe.log: «празднике» seed 0 → «праздник и», seed 1 → «праздник»)'},
    }
    jdump(metrics, d / 'metrics.json')
    return metrics


ZONES = {'sync': ab1.ab_sync, 'splice': ab1.ab_splice, 'trim': ab_trim,
         'loudness': ab_loudness, 'video': ab_video, 'morph': ab_morph}


def main():
    want = [a for a in sys.argv[1:] if a in ZONES] or list(ZONES)
    summary = {}
    for z in want:
        print(f'===== A/B zone: {z} =====', flush=True)
        res = ZONES[z]()
        summary[z] = 'ok'
        print(f'  ok, metrics saved to out/ab/...', flush=True)
    (AB / 'summary.json').write_text(json.dumps({'zones': summary}, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
