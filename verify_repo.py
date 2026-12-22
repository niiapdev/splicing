# -*- coding: utf-8 -*-
"""Быстрая структурная проверка репозитория qqqf.py v4 (без ffmpeg/Vosk).
Запуск:  python verify_repo.py
Код возврата 0 — все проверки пройдены."""
import ast
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAILS = []


def check(name, ok, detail=""):
    print(f"  [{'OK' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILS.append(name)


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


print("== 1. Обязательные артефакты ==")
for rel in ["AUDIT.md", "qqqf.py", "CHANGELOG.md", "BENCH.md", "README.md",
            "requirements.txt", "verify_repo.py", "out/qc_report.json",
            "19427324005040.mp4", "voice.db",
            "models/silero_vad.onnx", "vosk-model-small-ru-0.22/am/final.mdl",
            "out/qc/baseline_qc.json", "out/qc/fixed_qc_final.json",
            "out/qc/root_demo_qc.json", "out/qc/bench_baseline.json",
            "out/qc/bench_fixed.json", "out/qc/final_cli_qc.json",
            "out/qc/sandbox/out/msg_1797833960/result.mp4",
            "out/baseline/sandbox/out/msg_1797833180/result.mp4",
            "out/msg_1797833990/result.mp4", "out/msg_1797833994/result.mp4",
            "out/msg_1797915459/result.mp4"]:
    check(rel, (ROOT / rel).exists())

print("== 2. A/B-артефакты (WAV/PNG/metrics) ==")
ab_required = {
    "sync": ["metrics.json", "before_result_audio.wav", "after_result_audio.wav",
             "after_master_float.wav", "sync_drift.png",
             "sync_spectrogram_before_after.png", "sync_waveform_first12s.png"],
    "splice": ["metrics.json", "before_audio.wav", "after_audio.wav",
               "splice_zoom_joint.png", "splice_spec_before.png", "splice_spec_after.png",
               "after/result.mp4", "after/plan.json"],
    "trim": ["metrics.json", "case_a_input.wav", "case_a_before.wav", "case_a_after.wav",
             "case_b_real_input.wav", "case_b_real_before.wav", "case_b_real_after.wav",
             "case_c_synth_input.wav", "case_c_synth_before.wav", "case_c_synth_after.wav",
             "trim_a_fricative.png", "trim_b_real_speech_music.png",
             "trim_c_synth_music.png"],
    "loudness": ["metrics.json", "before_audio.wav", "after_audio.wav",
                 "after_master.wav", "before_result_audio.wav", "after_result_audio.wav",
                 "loudness_spectrogram_before_after.png", "loudness_rms_envelope.png",
                 "loudness_item_hist.png"],
    "video": ["metrics.json", "loop_before.mp4", "loop_after.mp4",
              "loop_jump_contact_sheet.png"],
    "morph": ["metrics.json", "root_demo_before_audio.wav", "root_demo_after_audio.wav",
              "morph_after_audio.wav", "morph_after_result_audio.wav",
              "root_demo_before_spec.png", "root_demo_after_spec.png",
              "morph_after_spec.png", "asr_coverage_bars.png",
              "after_v_vdohnovenie/plan.json"],
}
for zone, files in ab_required.items():
    missing = [f for f in files if not (ROOT / "out" / "ab" / zone / f).exists()]
    check(f"out/ab/{zone}", not missing, "missing: " + ", ".join(missing) if missing else "")

print("== 3. out/qc_report.json ==")
rp = ROOT / "out" / "qc_report.json"
try:
    rep = json.loads(rp.read_text(encoding="utf-8"))
    check("JSON валиден", True)
except Exception as e:
    rep = {}
    check("JSON валиден", False, str(e))
check("все проверки PASS", rep.get("all_checks_pass") is True,
      f"{rep.get('passed')}/{rep.get('total_checks')}")
check("14 проверок", rep.get("passed") == 14 and rep.get("total_checks") == 14)
check("все checks[*].pass = True",
      bool(rep.get("checks")) and all(c.get("pass") is True for c in rep.get("checks", [])))
check("список checks полный",
      [c.get("id") for c in rep.get("checks", [])] == [
          "av_drift_end", "loudness_integrated", "true_peak", "zero_hard_clipping",
          "click_detector_joints", "asr_roundtrip", "coverage", "render_time",
          "peak_ram", "determinism", "video_single_encode", "energy_trim",
          "index_and_morph", "cli_and_db"])
meta = rep.get("meta", {})
src = ROOT / "19427324005040.mp4"
src_hash = sha256(src)
check("источник не изменён", src_hash == meta.get("source", {}).get("sha256")
      == "1dedcdfad28f53e2c032b032ed47ef114f8a4d47af32ec35d71cadc160fa046a", src_hash[:16] + "…")
check("sha256 qqqf.py совпадает с отчётом", sha256(ROOT / "qqqf.py") == meta.get("script", {}).get("sha256"))

print("== 4. qqqf.py / voice.db ==")
src_text = (ROOT / "qqqf.py").read_text(encoding="utf-8")
try:
    tree = ast.parse(src_text)
    funcs = sum(isinstance(n, ast.FunctionDef) for n in ast.walk(tree))
    check("qqqf.py парсится", True, f"{len(src_text.splitlines())} строк, {funcs} функций")
except Exception as e:
    check("qqqf.py парсится", False, str(e))
check("_resolve_src/_base_name есть", "def _resolve_src(" in src_text and "def _base_name(" in src_text)
con = sqlite3.connect(str(ROOT / "voice.db"))
tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
check("таблицы БД", {"words", "done", "files_v2", "file_meta", "meta"} <= tables, str(sorted(tables)))
meta_db = dict(con.execute("SELECT k, v FROM meta").fetchall())
words_n = con.execute("SELECT COUNT(*) FROM words").fetchone()[0]
files_n = con.execute("SELECT COUNT(*) FROM done").fetchone()[0]
con.close()
check("index_version=2", meta_db.get("index_version") == "2")
check("54 слова, 1 файл", words_n == 54 and files_n == 1, f"{words_n} слов, {files_n} файл")

print("== 5. Детерминизм (5 plan.json, seed=0) ==")
det = rep.get("determinism", {})
expected_sha = det.get("unique_plan_sha256")
plan_dirs = ["msg_1797833149", "msg_1797833211", "msg_1797833308",
             "msg_1797833705", "msg_1797833960"]
hashes = []
for d in plan_dirs:
    p = ROOT / "out" / "qc" / "sandbox" / "out" / d / "plan.json"
    hashes.append(sha256(p) if p.exists() else None)
expected_set = set(expected_sha) if isinstance(expected_sha, list) else {expected_sha}
check("5 plan.json существуют", all(h for h in hashes))
check("plan.json побайтово равны", len(set(hashes)) == 1 and hashes[0] in expected_set,
      (hashes[0] or "")[:16] + "…")

print("== 6. Ключевые числа отчёта ==")
try:
    fixed = rep["fixed"]["stress_79"]
    print(f"  stress fixed: {fixed['clips']} клипов, {fixed['video']['nb_frames']} кадров, "
          f"дрейф конца {fixed['av']['end_drift_ms']} мс, I={fixed['loudness']['result']['I']} LUFS, "
          f"TP={fixed['loudness']['result']['TP']} dBTP")
    check("дрейф конца ≤ 33 мс", abs(fixed["av"]["end_drift_ms"]) <= 33)
    check("I = −16.0 ± 0.5", abs(fixed["loudness"]["result"]["I"] + 16.0) <= 0.5)
    check("TP ≤ −1.5 dBTP", fixed["loudness"]["result"]["TP"] <= -1.5)
    check("клипнутых 0", fixed["clipping"]["result_clipped_samples_ge_0.9999"] == 0)
    bench = rep["bench"]
    check("время ≤ 1.5× baseline", bench["elapsed_ratio"] <= 1.5, f"{bench['elapsed_ratio']}×")
    check("RAM ≤ 12 ГБ", bench["fixed"]["peak_tree_rss_mb"] <= 12 * 1024,
          f"{bench['fixed']['peak_tree_rss_mb']} МБ")
except Exception as e:
    check("разбор ключевых чисел", False, repr(e))

print()
if FAILS:
    print(f"ИТОГ: ПРОВАЛ ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("ИТОГ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
sys.exit(0)
