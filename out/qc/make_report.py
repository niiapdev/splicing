# -*- coding: utf-8 -*-
"""Агрегация всех измерений в out/qc_report.json (единый приёмочный отчёт)."""
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / 'out' / 'qc'
AB = ROOT / 'out' / 'ab'


def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


bq = load(QC / 'baseline_qc.json')
fq = load(QC / 'fixed_qc_final.json')
rq = load(QC / 'root_demo_qc.json')
sq = load(QC / 'splice_after_qc.json')
mq = load(QC / 'morph_after_qc.json')
bb = load(QC / 'bench_baseline.json')
bf = load(QC / 'bench_fixed.json')
ab = {z: load(AB / z / 'metrics.json') for z in ('sync', 'splice', 'trim', 'loudness', 'video', 'morph')}

def first_line(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
        return (r.stdout or r.stderr).strip().splitlines()[0]
    except Exception as e:
        return f'error: {e}'

ffver = first_line(['ffmpeg', '-version'])
pyver = platform.python_version()
con = sqlite3.connect(str(ROOT / 'voice.db'))
root_db = {
    'tables': [r[0] for r in con.execute("select name from sqlite_master where type='table' order by name")],
    'meta': dict(con.execute('select k, v from meta').fetchall()),
    'words_total': con.execute('select count(*) from words').fetchone()[0],
    'words_distinct': con.execute('select count(distinct w) from words').fetchone()[0],
    'files': [r[0] for r in con.execute('select file from done')],
}
src = ROOT / '19427324005040.mp4'
src_copy = ROOT / 'out' / 'baseline' / 'sandbox' / '19427324005040.mp4'
src_hash = sha(src)
root_files = sorted(p.name for p in ROOT.iterdir() if p.is_file())

drift_b = ab['sync']['baseline']
drift_f = ab['sync']['fixed']
spl_b = ab['splice']['baseline']
spl_f = ab['splice']['fixed']
trim = ab['trim']
loud = ab['loudness']
vid = ab['video']
morph = ab['morph']
wd = ab['video']['loop_vs_tpad']
de = ab['video']['encoding']['double_encode_measure']
sp = ab['video']['encoding']['single_pass_proof']

checks = []


def add(cid, criterion, target, baseline, fixed, ok, evidence, note=None):
    d = {'id': cid, 'criterion': criterion, 'target': target, 'baseline': baseline, 'fixed': fixed,
         'pass': bool(ok), 'evidence': evidence}
    if note:
        d['note'] = note
    checks.append(d)


add('av_drift_end',
    'A/V-дрейф в конце result.mp4 на 30+ клипах (видео − аудио/таймлайн)',
    '≤ 33 мс (и на границах клипов)',
    {'clips': drift_b['clips'], 'end_drift_ms': drift_b['end_drift_ms'], 'max_abs_drift_ms': drift_b['max_abs_drift_ms']},
    {'clips': drift_f['clips'], 'subclips': drift_f['subclips'], 'end_drift_ms': drift_f['end_drift_ms'],
     'max_boundary_drift_ms': drift_f['max_abs_drift_ms'], 'planned_frames_match': drift_f['planned_frames_match'],
     'video_frames': drift_f['video_frames'], 'planned_frames': fq['planned_frames'],
     'video_duration_s': drift_f['video_duration_s'], 'audio_duration_s': drift_f['audio_duration_s'],
     'wav_duration_s': drift_f['wav_duration_s']},
    drift_f['clips'] >= 30 and drift_f['end_drift_ms'] <= 33 and drift_f['max_abs_drift_ms'] <= 33,
    'out/ab/sync/metrics.json; out/ab/sync/sync_drift.png; out/ab/sync/sync_spectrogram_before_after.png',
    'baseline: 34 клипа, ошибка копится (макс −260.5 мс, конец −199.2 мс); fixed: 35 клипов, кадры round(cum*30), '
    'последний клип без лишнего gap, WAV добит до total_frames*1600')

add('loudness_integrated',
    'Integrated громкость result.mp4 (ffmpeg ebur128)',
    '−16.0 ± 0.5 LUFS',
    {'I': bq['loudness']['result']['I'], 'LRA': bq['loudness']['result']['LRA'], 'sample_rate': int(bq['audio']['sample_rate'])},
    {'I': fq['loudness']['result']['I'], 'LRA': fq['loudness']['result']['LRA'], 'sample_rate': int(fq['audio']['sample_rate'])},
    abs(fq['loudness']['result']['I'] + 16.0) <= 0.5,
    'out/qc/fixed_qc_final.json; out/ab/loudness/metrics.json; out/ab/loudness/loudness_spectrogram_before_after.png',
    'плюс по-элементный разброс LUFS: 2.73 LU (RMS-норма) → 1.99 LU (K-взвешенная норма, потолок 0.85)')

add('true_peak',
    'True Peak result.mp4 (ffmpeg ebur128)',
    '≤ −1.5 dBTP',
    {'TP': bq['loudness']['result']['TP']},
    {'TP': fq['loudness']['result']['TP']},
    fq['loudness']['result']['TP'] <= -1.5,
    'out/qc/fixed_qc_final.json; out/ab/loudness/metrics.json')

add('zero_hard_clipping',
    'Жёстко клиппированные сэмплы (|x| ≥ 0.9999) в result.mp4, master.wav, audio.wav',
    '0 сэмплов',
    {'result_clipped': bq['clipping']['result_clipped_samples_ge_0.9999'], 'result_max_abs': bq['clipping']['result_max_abs']},
    {'result_clipped': fq['clipping']['result_clipped_samples_ge_0.9999'],
     'result_max_abs': fq['clipping']['result_max_abs'],
     'wav_clipped': fq['clipping']['wav_clipped_samples_ge_0.9999'],
     'wav_max_abs': fq['clipping']['wav_max_abs'],
     'master_clipped': fq['clipping'].get('master_clipped_samples_ge_0.9999'),
     'master_max_abs': fq['clipping'].get('master_max_abs')},
    fq['clipping']['result_clipped_samples_ge_0.9999'] == 0 and fq['clipping']['wav_clipped_samples_ge_0.9999'] == 0
    and fq['clipping'].get('master_clipped_samples_ge_0.9999') == 0,
    'out/qc/fixed_qc_final.json; out/qc/root_demo_qc.json',
    'hard clip ±0.99 в baseline на корпусе не проявлялся (0/164 строк БД) — латентный дефект, закрыт потолком 0.85 и alimiter limit=0.75')

add('click_detector_joints',
    'Детектор щелчков на splice-стыках: max |Δsample| и кратность локальному p95 |Δ| (окно ±10 мс)',
    'нет аномалии: |Δ| ≤ 1.5× локального p95 (эталон щелчка аудита: 2.29×p95)',
    {'case': 'всехорошо всехорошо (2 splice-клипа)', 'max_jump': spl_b['max_jump'],
     'max_jump_dbfs': spl_b['max_jump_dbfs'], 'ratio_med': spl_b['max_ratio_med'],
     'ratio_p95': spl_b['max_ratio_p95'], 'joints': spl_b['joints']},
    {'case': 'всехорошо всехорошо (2 splice-клипа, один голос)', 'max_jump': spl_f['max_jump'],
     'max_jump_dbfs': spl_f['max_jump_dbfs'], 'ratio_med': spl_f['max_ratio_med'],
     'ratio_p95': spl_f['max_ratio_p95'], 'joints': spl_f['joints'],
     'root_demo_8_joints': {'max_jump': rq['clicks']['premaster_wav']['max_jump'],
                            'max_jump_dbfs': rq['clicks']['premaster_wav']['max_jump_dbfs'],
                            'ratio_med': rq['clicks']['premaster_wav']['max_ratio'],
                            'ratio_p95': rq['clicks']['premaster_wav']['max_ratio_p95']}},
    spl_f['max_ratio_p95'] <= 1.5 and rq['clicks']['premaster_wav']['max_ratio_p95'] <= 1.5
    and all(c['splice_joints_clean_premaster'] for c in (sq['checks'], rq['checks'])),
    'out/ab/splice/{before,after}_audio.wav; out/ab/splice/splice_zoom_joint.png; out/ab/splice/splice_spec_{before,after}.png; out/qc/root_demo_qc.json',
    'premaster WAV (audio.wav) до мастеринга; в AAC-декоде природные ВЧ-колебания фрикативов дают |Δ| до 0.32, это не щелчок')

add('asr_roundtrip',
    'ASR-round-trip Vosk small-ru против монтажного листа (LCS)',
    'не ниже baseline',
    {'stress_79': {'lcs': bq['asr_roundtrip']['lcs'], 'expected': bq['asr_roundtrip']['expected_words'],
                   'rate': bq['asr_roundtrip']['match_rate'], 'not_matched': bq['asr_roundtrip']['expected_not_matched']},
     'root_demo': {'lcs': morph['root_demo']['baseline']['asr_lcs'], 'expected': 2,
                   'asr_text': morph['root_demo']['baseline']['asr_text']},
     'splice': morph['splice_case']['baseline']},
    {'stress_79': {'lcs': fq['asr_roundtrip']['lcs'], 'expected': fq['asr_roundtrip']['expected_words'],
                   'rate': fq['asr_roundtrip']['match_rate'], 'not_matched': fq['asr_roundtrip']['expected_not_matched']},
     'root_demo': {'lcs': morph['root_demo']['fixed']['asr_lcs'], 'expected': 2,
                   'asr_text': morph['root_demo']['fixed']['asr_text']},
     'splice': morph['splice_case']['fixed'],
     'morph_v_vdohnovenie': {'found': [i['text'] for i in morph['morph_v_vdohnovenie']['fixed']['items']],
                             'asr_text': morph['morph_v_vdohnovenie']['fixed']['asr_text']}},
    fq['asr_roundtrip']['lcs'] >= bq['asr_roundtrip']['lcs']
    and morph['root_demo']['fixed']['asr_lcs'] >= morph['root_demo']['baseline']['asr_lcs'],
    'out/ab/morph/metrics.json; out/ab/morph/asr_coverage_bars.png; out/qc/baseline_qc.json; out/qc/fixed_qc_final.json',
    'остаточные ошибки fixed на стрессе: «празднике»→«праздник» (stem), «улыбайся»→«улыбаясь»; baseline также терял «привет»')

add('coverage',
    'Покрытие слов входного текста монтажным листом',
    'не ниже baseline',
    {'stress_79': bq['coverage']['coverage'], 'root_demo': morph['root_demo']['baseline']['coverage']},
    {'stress_79': fq['coverage']['coverage'], 'root_demo': morph['root_demo']['fixed']['coverage'],
     'morph_v_vdohnovenie': {'input': 2, 'covered': mq['coverage']['covered_tokens']}},
    fq['coverage']['coverage'] >= bq['coverage']['coverage']
    and morph['root_demo']['fixed']['coverage'] >= morph['root_demo']['baseline']['coverage'],
    'out/ab/morph/metrics.json; out/qc/fixed_qc_final.json; out/qc/root_demo_qc.json',
    'корневой demo: 2/11 → 6/11 (слова «я, сюда, да, хорошо» отсутствуют в единственном исходнике — потолок библиотеки)')

add('render_time',
    'Время рендера стресс-ролика (79 слов, 35 клипов) относительно baseline',
    '≤ 1.5× baseline',
    {'elapsed_s': bb['elapsed_sec'], 'wall_s': bb['wall_sec']},
    {'elapsed_s': bf['elapsed_sec'], 'wall_s': bf['wall_sec'],
     'elapsed_ratio': round(bf['elapsed_sec'] / bb['elapsed_sec'], 3),
     'wall_ratio': round(bf['wall_sec'] / bb['wall_sec'], 3)},
    bf['elapsed_sec'] <= 1.5 * bb['elapsed_sec'],
    'out/qc/bench_baseline.json; out/qc/bench_fixed.json; BENCH.md',
    'третий прогон fixed: 13.634 с (0.883×); baseline 15.432 с')

add('peak_ram',
    'Пик RAM дерева процессов (psutil, опрос 50 мс) и бюджет',
    '≤ 12 ГБ',
    {'peak_tree_rss_mb': bb['peak_tree_rss_mb']},
    {'peak_tree_rss_mb': bf['peak_tree_rss_mb'], 'ratio': round(bf['peak_tree_rss_mb'] / bb['peak_tree_rss_mb'], 3)},
    bf['peak_tree_rss_mb'] <= 12 * 1024,
    'out/qc/bench_fixed.json; BENCH.md')

det = morph['determinism']
add('determinism',
    'Два (и более) прогона с одним seed → идентичный монтажный лист',
    'plan.json побайтово совпадает',
    {'note': 'baseline: 3 прогона без seed → 3 разных плана (B11)'},
    {'runs': len(det['runs']), 'sha256': det['unique_plan_sha256'], 'bytes': det['runs'][0]['bytes'],
     'identical': det['identical'], 'clips': det['runs'][0]['clips'], 'total_frames': det['runs'][0]['total_frames']},
    det['identical'] and len(det['runs']) >= 2,
    'out/ab/morph/metrics.json → determinism; plan.json прогонов msg_1797833149/3211/3308/3705/3960',
    'seed по умолчанию 0; seed=1 даёт другой план (splice_probe.log)')

add('video_single_encode',
    'Одно кодирование видео в финале (без второго поколения) и без прыжка -stream_loop',
    '1 проход; кадры result = кадры клипов; start_time=0; ровно N кадров',
    {'encode_passes': 2, 'pass1_bytes': de['pass1_bytes'], 'pass2_bytes': de['pass2_bytes'],
     'size_growth_p2_pct': de['size_growth_pass2_pct'], 'ssim_pass1': de['ssim_pass1_vs_ref'],
     'ssim_pass2': de['ssim_pass2_vs_ref'], 'psnr_p2_vs_p1_db': de['psnr_pass2_vs_pass1_db'],
     'loop_nb_frames': wd['baseline']['nb_frames'], 'loop_start_time': wd['baseline']['start_time'],
     'loop_scene_changes': wd['baseline']['scene_changes'],
     'clips_start_time_0.033': vid['encoding']['baseline']['clips_start_time_0.033']},
    {'encode_passes': 1, 'frames_bit_exact': sp['frames_bit_exact'], 'of_frames': sp['result_frames'],
     'equal': sp['equal'], 'loop_nb_frames': wd['fixed']['nb_frames'], 'loop_start_time': wd['fixed']['start_time'],
     'loop_scene_changes': wd['fixed']['scene_changes'],
     'clips_start_time_0.033': vid['encoding']['fixed']['clips_start_time_0.033'],
     'final_cmd_inputs': vid['encoding']['fixed']['final_cmd_inputs_stress'],
     'final_cmd_chars': vid['encoding']['fixed']['final_cmd_chars_stress'],
     'bitrate_bps': vid['encoding']['fixed']['video_bitrate_bps']},
    sp['equal'] and wd['fixed']['nb_frames'] == 90 and len(wd['fixed']['scene_changes']) == 0,
    'out/ab/video/metrics.json; out/ab/video/loop_jump_contact_sheet.png; out/ab/video/loop_{before,after}.mp4',
    'baseline: 2 прохода (veryfast crf22 → medium crf20), +11.5% размера, SSIM 0.96558→0.96507 (ffmpeg ssim без масштабирования); '
    'loop: 89 кадров/start_time 0.033/5 склеек сцены → 90 кадров/start_time 0/0 склеек')

add('energy_trim',
    'energy_trim: сохранение тихих фрикативов и удаление музыки вокруг речи',
    'фрикатив сохранён; музыка срезана; ASR речи не хуже',
    {'fricative_kept_ms': trim['a_fricative']['fricative_kept_before_ms'],
     'music_after_ms': trim['b_real_speech_music']['music_before_ms'],
     'music_removed_pct': 0.0, 'asr': trim['b_real_speech_music']['asr_before']},
    {'fricative_kept_ms': trim['a_fricative']['fricative_kept_after_ms'],
     'music_after_ms': trim['b_real_speech_music']['music_after_ms'],
     'music_removed_pct': trim['b_real_speech_music']['music_removed_pct'],
     'asr': trim['b_real_speech_music']['asr_after'],
     'synth_fallback': trim['c_synth_music']['after_equals_input']},
    trim['a_fricative']['fricative_kept_after_ms'] >= 85 and trim['b_real_speech_music']['music_removed_pct'] > 50
    and trim['b_real_speech_music']['asr_after'] == trim['b_real_speech_music']['asr_before'],
    'out/ab/trim/{case_a,case_b_real,case_c_synth}_{input,before,after}.wav; out/ab/trim/trim_*.png; out/ab/trim/metrics.json',
    'B (реальная TTS-речь «собрались здесь чтобы сказать» + музыка): удалено 66.5% музыки (1000→335 мс), ASR без изменений; '
    'C (синтетика): VAD не видит речи → честный фолбэк, границы не тронуты')

add('index_and_morph',
    'Индексация коротких слов и морфология: найдены «в» (0.09 с) и «вдохновение» (conf 0.512)',
    'слова не теряются из-за порогов conf/dur; чужие stem не подменяют слово',
    {'v_vdohnovenie_plan': 'не нашлось совсем: в, вдохновение'},
    {'v_vdohnovenie_plan': [{'text': i['text'], 'kind': i['kind'], 'segs': i['segs']}
                            for i in morph['morph_v_vdohnovenie']['fixed']['items']],
     'asr_text': morph['morph_v_vdohnovenie']['fixed']['asr_text'],
     'root_db_words': root_db['words_total'], 'root_db_index_version': root_db['meta'].get('index_version')},
    len(morph['morph_v_vdohnovenie']['fixed']['items']) == 2,
    'out/ab/morph/metrics.json; out/ab/morph/morph_after_spec.png; out/qc/sandbox/voice.db; voice.db',
    'в финальном ролике «в вдохновение» Vosk слышит «вдохновение» (короткое «в» 0.09 с не распознаётся)')

add('cli_and_db',
    'Совместимость CLI (stats/index/demo/stdin/--text/--seed) и миграция существующей voice.db без потери данных',
    'старые команды работают; исходные видео не изменены',
    {'root_db_orig': {'backup': 'out/baseline/voice_root_backup.db', 'words': 37, 'tables': ['words', 'done']}},
    {'root_db_now': root_db, 'source_sha256': src_hash, 'source_matches_baseline_copy': src_hash == sha(src_copy),
     'root_files': root_files,
     'demo': {'clips': rq['clips'], 'subclips': rq['subclips'], 'frames': rq['video']['nb_frames'],
              'end_drift_ms': rq['av']['end_drift_ms'], 'I': rq['loudness']['result']['I'],
              'TP': rq['loudness']['result']['TP'], 'clipped': rq['clipping']['result_clipped_samples_ge_0.9999']},
     'stdin': {'text': 'добро пожаловать все хорошо', 'result': 'out/msg_1797833994 (2 клипа: «добро пожаловать» + «все»; «хорошо» нет в корневой БД)'}},
    src_hash == sha(src_copy) and root_db['words_total'] >= 37 and root_db['meta'].get('index_version') == '2',
    'out/qc/root_demo_qc.json; out/qc/root_demo.log; out/qc/root_stdin.log; out/qc/root_index.log; out/qc/root_stats.log; out/qc/inspect_root.py',
    'миграция: только новые таблицы files_v2/file_meta/meta; старая таблица words/done сохранена; '
    'в корне words 37→54 (переиндексация v2 с новыми порогами); «хвост»-сироты при смене пути файла не чистятся (латентно, в корне не возникло)')

report = {
    'meta': {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'machine': {'cpu': 'Intel Core i3-10100 (4C/8T)', 'ram_gb': 15.83, 'os': f'Windows {platform.release()}',
                    'python': pyver, 'ffmpeg': ffver},
        'source': {'file': '19427324005040.mp4', 'sha256': src_hash, 'bytes': src.stat().st_size,
                   'unchanged': src_hash == sha(src_copy)},
        'script': {'file': 'qqqf.py', 'lines': sum(1 for _ in open(ROOT / 'qqqf.py', encoding='utf-8')),
                   'sha256': sha(ROOT / 'qqqf.py'), 'audit': 'AUDIT.md', 'change_log': 'CHANGELOG.md'},
        'seed_default': 0,
        'stress_case': {'text_file': 'out/qc/stress_text.txt', 'tokens': 79,
                        'sandbox_db': 'out/qc/sandbox/voice.db (5 видео: исходник + tts_a..d, 188 слов)'},
        'artifacts': {
            'fixed_stress_run': 'out/qc/sandbox/out/msg_1797833960/',
            'baseline_stress_run': 'out/baseline/sandbox/out/msg_1797833180/',
            'fixed_root_demo': 'out/msg_1797833990/', 'baseline_root_demo': 'out/msg_1797830096/',
            'fixed_splice': 'out/ab/splice/after/', 'baseline_splice': 'out/baseline/sandbox/out/msg_1797830578/',
            'fixed_morph': 'out/ab/morph/after_v_vdohnovenie/', 'ab_dir': 'out/ab/', 'bench': 'BENCH.md'},
    },
    'checks': checks,
    'all_checks_pass': all(c['pass'] for c in checks),
    'passed': sum(1 for c in checks if c['pass']), 'total_checks': len(checks),
    'baseline': {
        'root_demo': {'dir': 'out/msg_1797830096', 'clips': 2, 'duration_s': 0.546, 'coverage': '2/11',
                      'asr_lcs': 0, 'asr_text': 'сделать путём', 'plan': 'splice×1 дела 9.913–10.207 (из «сделать») + word все 1.920–2.093'},
        'stress_79': {'qc': 'out/qc/baseline_qc.json', 'clips': bq['coverage']['items'],
                      'video_frames': int(bq['video']['nb_frames']), 'video_duration_s': float(bq['video']['duration']),
                      'audio_duration_s': float(bq['audio']['duration']), 'wav_duration_s': bq['clipping']['wav_duration'],
                      'audio_sr': int(bq['audio']['sample_rate']), 'I': bq['loudness']['result']['I'],
                      'TP': bq['loudness']['result']['TP'], 'LRA': bq['loudness']['result']['LRA'],
                      'clipped_samples': bq['clipping']['result_clipped_samples_ge_0.9999'],
                      'end_drift_ms': bq['drift']['end_drift_ms'], 'max_abs_drift_ms': bq['drift']['max_abs_drift_ms'],
                      'clips_start_time_0.033': bq['drift']['clips_with_start_time_gt0'],
                      'asr_lcs': bq['asr_roundtrip']['lcs'], 'asr_expected': bq['asr_roundtrip']['expected_words'],
                      'asr_not_matched': bq['asr_roundtrip']['expected_not_matched'],
                      'coverage': bq['coverage']['coverage'], 'final_cmd_inputs': bq['final_cmd']['n_inputs'],
                      'final_cmd_chars': bq['final_cmd']['chars'], 'video_encode_passes': 2},
        'splice': spl_b, 'determinism_note': '3 прогона без seed → 3 разных плана (AUDIT.md B11)'},
    'fixed': {
        'stress_79': {'qc': 'out/qc/fixed_qc_final.json', 'run': fq['msg_dir'], 'seed': fq['seed'],
                      'clips': fq['clips'], 'subclips': fq['subclips'], 'planned_frames': fq['planned_frames'],
                      'video': fq['video'], 'audio': fq['audio'], 'container': fq['container'], 'av': fq['av'],
                      'loudness': fq['loudness'], 'clipping': fq['clipping'],
                      'clicks': {k: v for k, v in fq['clicks']['premaster_wav'].items() if k != 'joints'},
                      'coverage': fq['coverage'],
                      'asr': {k: v for k, v in fq['asr_roundtrip'].items() if k != 'asr_text'},
                      'asr_text': fq['asr_roundtrip']['asr_text'], 'checks': fq['checks']},
        'root_demo': {'qc': 'out/qc/root_demo_qc.json', 'run': rq['msg_dir'], 'clips': rq['clips'], 'subclips': rq['subclips'],
                      'frames': rq['video']['nb_frames'], 'end_drift_ms': rq['av']['end_drift_ms'],
                      'max_boundary_drift_ms': rq['av']['max_boundary_drift_ms'],
                      'I': rq['loudness']['result']['I'], 'TP': rq['loudness']['result']['TP'],
                      'clipped': rq['clipping']['result_clipped_samples_ge_0.9999'],
                      'clicks': {k: v for k, v in rq['clicks']['premaster_wav'].items() if k != 'joints'},
                      'coverage': rq['coverage'], 'asr_lcs': rq['asr_roundtrip']['lcs'],
                      'asr_expected': rq['asr_roundtrip']['expected_words'],
                      'asr_text': rq['asr_roundtrip']['asr_text'], 'checks': rq['checks']},
        'splice_after': {'qc': 'out/qc/splice_after_qc.json', 'clips': sq['clips'], 'subclips': sq['subclips'],
                         'end_drift_ms': sq['av']['end_drift_ms'], 'max_boundary_drift_ms': sq['av']['max_boundary_drift_ms'],
                         'I': sq['loudness']['result']['I'], 'TP': sq['loudness']['result']['TP'],
                         'clipped': sq['clipping']['result_clipped_samples_ge_0.9999'],
                         'clicks': {k: v for k, v in sq['clicks']['premaster_wav'].items() if k != 'joints'},
                         'checks': sq['checks']},
        'morph_after': {'qc': 'out/qc/morph_after_qc.json', 'clips': mq['clips'],
                        'I': mq['loudness']['result']['I'], 'TP': mq['loudness']['result']['TP'],
                        'clipped': mq['clipping']['result_clipped_samples_ge_0.9999'],
                        'coverage': mq['coverage'], 'asr_lcs': mq['asr_roundtrip']['lcs'],
                        'asr_text': mq['asr_roundtrip']['asr_text'], 'checks': mq['checks']},
    },
    'determinism': det,
    'bench': {
        'baseline': {k: bb[k] for k in ('cmd', 'wall_sec', 'elapsed_sec', 'peak_tree_rss_mb')},
        'fixed': {k: bf[k] for k in ('cmd', 'wall_sec', 'elapsed_sec', 'peak_tree_rss_mb')},
        'elapsed_ratio': round(bf['elapsed_sec'] / bb['elapsed_sec'], 3),
        'wall_ratio': round(bf['wall_sec'] / bb['wall_sec'], 3),
        'ram_ratio': round(bf['peak_tree_rss_mb'] / bb['peak_tree_rss_mb'], 3),
        'report': 'BENCH.md'},
    'ab': {
        'sync': {'metrics': 'out/ab/sync/metrics.json', 'files': ['after_master_float.wav', 'after_result_audio.wav',
                                                                  'before_result_audio.wav', 'sync_drift.png',
                                                                  'sync_spectrogram_before_after.png', 'sync_waveform_first12s.png']},
        'splice': {'metrics': 'out/ab/splice/metrics.json', 'baseline': spl_b, 'fixed': spl_f},
        'trim': {'metrics': 'out/ab/trim/metrics.json', 'summary': trim},
        'loudness': {'metrics': 'out/ab/loudness/metrics.json',
                     'baseline': {k: loud['baseline'][k] for k in ('integrated_lufs', 'true_peak_dbtp', 'lra', 'audio_sr', 'items_loudness')},
                     'fixed': {k: loud['fixed'][k] for k in ('integrated_lufs', 'true_peak_dbtp', 'lra', 'audio_sr', 'items_loudness')}},
        'video': vid,
        'morph': {'metrics': 'out/ab/morph/metrics.json', 'stress_79': morph['stress_79'], 'root_demo': morph['root_demo'],
                  'splice_case': morph['splice_case'], 'morph_v_vdohnovenie': morph['morph_v_vdohnovenie']},
    },
    'not_confirmed_and_limitations': [
        'Hard clip ±0.99 (B6): на корпусе 164 строк не подтверждён (0 клипнутых, пик 0.753) — механизм латентный, закрыт потолком 0.85 и alimiter limit=0.75; на стресс-ролике 0 клипнутых.',
        'B18 (гэпы фраз ≤0.45 с тащат вдохи/музыку): на TTS-корпусе гэпы — тишина (RMS −69.6…−67.9 dBFS), вред не подтверждён; внутренние паузы фраз VAD не чистятся (VAD применяется к целому элементу). На реальном аниме с BGM — остаточный риск.',
        'Морфология: «празднике»→stem «праздник» (tts_b; слово-префикс берётся целиком со штрафом 0.55), «улыбайся»→срез хвоста (|Δlen|=1, штраф 0.70 + энергоснап) — ASR слышит «праздник»/«улыбаясь», 2/79 не совпали (baseline 3/79). Сборка суффиксов из односимвольных кусков не реализована; запрет подмены целым чужим stem и срез по энерговпадине работают.',
        'Корневой demo: ASR 3/6 («привет как дела и люди») при покрытии 6/11; «сказал» (splice×4) и «иди» (splice×3) распознаны неверно/не распознаны, «все» не распознано. Это выше baseline (0/2), но splice-слова из коротких кусков остаются менее разборчивы.',
        '«в вдохновение»: оба слова найдены в плане, но ASR финального ролика слышит только «вдохновение» (краткое «в» 0.09 с Vosk не распознаёт).',
        'Vosk-индексация слегка нестабильна между запусками (тайминги ±3 мс, conf ±0.001–0.03) — монтажный лист детерминирован при фиксированной БД; после переиндексации возможны отличия.',
        'AAC-кодек: декодированный пик может превышать пик master (0.763 vs 0.750), но < 1.0; ebur128 TP = −2.1 dBTP ≤ −1.5.',
        'Миграция: при переносе/смене пути уже проиндексированного файла старые строки words остаются сиротами (в корне путь не менялся; на реальной БД не проявилось).',
        'Плавающая задержка alimiter (lookahead 5 мс) устранена параметром latency=1; встроенный QC проверяет кросс-корреляцию master.wav vs audio.wav (master_lag_samples=0).',
    ],
}

out = ROOT / 'out' / 'qc_report.json'
out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=lambda o: float(o) if hasattr(o, 'item') else str(o)), encoding='utf-8')
print('written', out, out.stat().st_size, 'bytes')
print('checks', report['passed'], '/', report['total_checks'], 'all_pass', report['all_checks_pass'])
for c in checks:
    print(' ', 'PASS' if c['pass'] else 'FAIL', c['id'])
