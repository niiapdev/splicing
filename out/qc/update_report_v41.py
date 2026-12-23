# -*- coding: utf-8 -*-
"""Обновление out/qc_report.json после фиксов v4.1 (splice/find_stem/видео/индексация).

Старые v4-числа сохраняются там, где они остаются доказательством v4 (baseline,
5 sandbox plan.json, bench v4 в bench.v4_acceptance); поля fixed/checks и блок
v41_post_fix обновляются на честные результаты финального кода.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / "out" / "qc"
ABQ = ROOT / "out" / "ab" / "quality_v41"

rp = ROOT / "out" / "qc_report.json"
rep = json.loads(rp.read_text(encoding="utf-8"))

qq = ROOT / "qqqf.py"
qq_bytes = qq.read_bytes()
qq_sha = hashlib.sha256(qq_bytes).hexdigest()
qq_lines = len(qq_bytes.decode("utf-8").splitlines())
old_sha = rep["meta"]["script"]["sha256"]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


stress = load(QC / "v41_stress_qc.json")
demo = load(QC / "v41_root_demo_qc.json")
splice = load(QC / "v41_splice_qc.json")
morph = load(QC / "v41_morph_qc.json")
v41_bench = load(QC / "v41_bench_fixed.json")
single_pass = load(QC / "v41_video_single_pass.json")
quality = load(ABQ / "metrics.json")

# --- meta -------------------------------------------------------------
rep["meta"]["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
rep["meta"]["script"].update({
    "lines": qq_lines,
    "sha256": qq_sha,
    "v4_acceptance_sha256": old_sha,
    "note": ("sha256 — финальный код v4.1; v4-приёмочный отчёт 14/14 (fixed_qc_final, "
             "bench_fixed, 5 sandbox plan.json) снят на предыдущей ревизии "
             f"{old_sha}; изменения v4.1 и их проверки — в v41_post_fix."),
})
rep["meta"]["artifacts"].update({
    "v41_quality_ab": "out/ab/quality_v41/",
    "v41_stress_run": "out/repro/stress_final/msg_1798001331/",
    "v41_stress_qc": "out/qc/v41_stress_qc.json",
    "v41_root_demo": "out/ab/quality_v41/root_demo_v41/",
    "v41_root_demo_qc": "out/qc/v41_root_demo_qc.json",
    "v41_splice": "out/ab/quality_v41/splice/",
    "v41_splice_qc": "out/qc/v41_splice_qc.json",
    "v41_morph": "out/ab/quality_v41/morph/",
    "v41_morph_qc": "out/qc/v41_morph_qc.json",
    "v41_determinism": "out/ab/quality_v41/determinism/",
    "v41_video_single_pass": "out/qc/v41_video_single_pass.json",
    "v41_bench": "out/qc/v41_bench_fixed.json",
})


def clicks_summary(qj):
    cl = qj.get("clicks", {})
    pw = cl.get("premaster_wav") or cl.get("result_aac") or {}
    return {
        "n_joints": pw.get("n_joints", cl.get("n_planned_joints", 0)),
        "max_jump": pw.get("max_jump"),
        "max_jump_dbfs": pw.get("max_jump_dbfs"),
        "max_ratio": pw.get("max_ratio"),
        "max_ratio_p95": pw.get("max_ratio_p95"),
        "joints": pw.get("joints", []),
    }


# --- fixed.stress_79 --------------------------------------------------
st_asr = stress["asr_roundtrip"]
rep["fixed"]["stress_79"] = {
    "qc": "out/qc/v41_stress_qc.json",
    "run": stress["msg_dir"],
    "seed": stress["seed"],
    "clips": stress["clips"],
    "subclips": stress["subclips"],
    "planned_frames": stress["planned_frames"],
    "video": stress["video"],
    "audio": stress["audio"],
    "container": stress["container"],
    "av": stress["av"],
    "loudness": stress["loudness"],
    "clipping": stress["clipping"],
    "clicks": clicks_summary(stress),
    "coverage": stress["coverage"],
    "asr": {k: st_asr[k] for k in ("enabled", "expected_words", "recognized_words",
                                   "lcs", "match_rate", "expected_not_matched")},
    "asr_text": st_asr["asr_text"],
    "checks": stress["checks"],
}

# --- fixed.root_demo --------------------------------------------------
dm_asr = demo["asr_roundtrip"]
rep["fixed"]["root_demo"] = {
    "qc": "out/qc/v41_root_demo_qc.json",
    "run": "out/ab/quality_v41/root_demo_v41",
    "clips": demo["clips"],
    "subclips": demo["subclips"],
    "frames": demo["video"]["nb_frames"],
    "end_drift_ms": demo["av"]["end_drift_ms"],
    "max_boundary_drift_ms": demo["av"]["max_boundary_drift_ms"],
    "I": demo["loudness"]["result"]["I"],
    "TP": demo["loudness"]["result"]["TP"],
    "clipped": demo["clipping"]["result_clipped_samples_ge_0.9999"],
    "clicks": clicks_summary(demo),
    "coverage": demo["coverage"],
    "asr_lcs": dm_asr["lcs"],
    "asr_expected": dm_asr["expected_words"],
    "asr_text": dm_asr["asr_text"],
    "checks": demo["checks"],
}

# --- fixed.splice_after -----------------------------------------------
sp_asr = splice["asr_roundtrip"]
rep["fixed"]["splice_after"] = {
    "qc": "out/qc/v41_splice_qc.json",
    "clips": splice["clips"],
    "subclips": splice["subclips"],
    "end_drift_ms": splice["av"]["end_drift_ms"],
    "max_boundary_drift_ms": splice["av"]["max_boundary_drift_ms"],
    "I": splice["loudness"]["result"]["I"],
    "TP": splice["loudness"]["result"]["TP"],
    "clipped": splice["clipping"]["result_clipped_samples_ge_0.9999"],
    "clicks": clicks_summary(splice),
    "asr_lcs": sp_asr["lcs"],
    "asr_expected": sp_asr["expected_words"],
    "asr_text": sp_asr["asr_text"],
    "coverage": splice["coverage"],
    "checks": splice["checks"],
}

# --- fixed.morph_after ------------------------------------------------
mo_asr = morph["asr_roundtrip"]
rep["fixed"]["morph_after"] = {
    "qc": "out/qc/v41_morph_qc.json",
    "clips": morph["clips"],
    "subclips": morph["subclips"],
    "end_drift_ms": morph["av"]["end_drift_ms"],
    "max_boundary_drift_ms": morph["av"]["max_boundary_drift_ms"],
    "I": morph["loudness"]["result"]["I"],
    "TP": morph["loudness"]["result"]["TP"],
    "clipped": morph["clipping"]["result_clipped_samples_ge_0.9999"],
    "clicks": clicks_summary(morph),
    "coverage": morph["coverage"],
    "asr_lcs": mo_asr["lcs"],
    "asr_expected": mo_asr["expected_words"],
    "asr_text": mo_asr["asr_text"],
    "checks": morph["checks"],
}

# --- checks -----------------------------------------------------------
checks = {c["id"]: c for c in rep["checks"]}

av = stress["av"]
checks["av_drift_end"]["fixed"] = {
    "clips": stress["clips"],
    "subclips": stress["subclips"],
    "end_drift_ms": av["end_drift_ms"],
    "max_boundary_drift_ms": av["max_boundary_drift_ms"],
    "planned_frames_match": av["planned_frames_match"],
    "video_frames": stress["video"]["nb_frames"],
    "planned_frames": stress["planned_frames"],
    "video_duration_s": stress["video"]["duration"],
    "audio_duration_s": stress["audio"]["duration"],
    "wav_duration_s": av["wav_duration"],
}
checks["av_drift_end"]["note"] = (
    "baseline: 34 клипа, ошибка копится (макс −260.5 мс, конец −199.2 мс); fixed v4.1: "
    "35 клипов/35 видеовставок, 1661 кадр, дрейф конца 0.667 мс, макс. дрейф границ "
    "16.667 мс (out/qc/v41_stress_qc.json); кадры round(cum*30), последний клип без "
    "лишнего gap, WAV добит до total_frames*1600"
)

checks["loudness_integrated"]["fixed"] = {
    "I": stress["loudness"]["result"]["I"],
    "LRA": stress["loudness"]["result"]["LRA"],
    "sample_rate": 48000,
}
checks["true_peak"]["fixed"] = {"TP": stress["loudness"]["result"]["TP"]}
cl = stress["clipping"]
checks["zero_hard_clipping"]["fixed"] = {
    "result_clipped": cl["result_clipped_samples_ge_0.9999"],
    "result_max_abs": cl["result_max_abs"],
    "wav_clipped": cl["wav_clipped_samples_ge_0.9999"],
    "wav_max_abs": cl["wav_max_abs"],
    "master_clipped": cl["master_clipped_samples_ge_0.9999"],
    "master_max_abs": cl["master_max_abs"],
}
checks["zero_hard_clipping"]["evidence"] = (
    "out/qc/v41_stress_qc.json; out/qc/v41_root_demo_qc.json; out/qc/v41_splice_qc.json"
)

sp_clicks = clicks_summary(splice)
checks["click_detector_joints"]["fixed"] = {
    "case": "всехорошо всехорошо (2 splice-клипа v4.1: 2 видеовставки, 2 внутренних стыка)",
    "max_jump": sp_clicks["max_jump"],
    "max_jump_dbfs": sp_clicks["max_jump_dbfs"],
    "ratio_med": sp_clicks["max_ratio"],
    "ratio_p95": sp_clicks["max_ratio_p95"],
    "joints": sp_clicks["joints"],
    "root_demo_v41": {
        "n_joints": clicks_summary(demo)["n_joints"],
        "clips": demo["clips"],
        "subclips": demo["subclips"],
    },
}
checks["click_detector_joints"]["evidence"] = (
    "out/ab/splice/{before,after}_audio.wav; out/ab/splice/splice_zoom_joint.png; "
    "out/ab/splice/splice_spec_{before,after}.png; out/qc/v41_splice_qc.json; "
    "out/qc/v41_root_demo_qc.json"
)
checks["click_detector_joints"]["note"] = (
    "premaster WAV (audio.wav) до мастеринга; аудио-куски v4.1 в кейсе «всехорошо» те же, "
    "что в v4 (max|Δ|=0.014008, 1.49× медианы, 0.66× p95); внутренних стыков 2, видеовставок 2 "
    "(раньше 4 субклипа); в AAC-декоде природные ВЧ-колебания фрикативов дают |Δ| до 0.32, "
    "это не щелчок"
)

checks["asr_roundtrip"]["fixed"] = {
    "stress_79": {
        "lcs": st_asr["lcs"],
        "expected": st_asr["expected_words"],
        "rate": st_asr["match_rate"],
        "not_matched": st_asr["expected_not_matched"],
    },
    "root_demo": {
        "lcs": dm_asr["lcs"],
        "expected": dm_asr["expected_words"],
        "asr_text": dm_asr["asr_text"],
    },
    "splice": {
        "asr_text": sp_asr["asr_text"],
        "lcs": sp_asr["lcs"],
        "expected": sp_asr["expected_words"],
    },
    "morph_v_vdohnovenie": {
        "found": ["в", "вдохновение"],
        "asr_text": mo_asr["asr_text"],
        "lcs": mo_asr["lcs"],
        "expected": mo_asr["expected_words"],
    },
}
checks["asr_roundtrip"]["evidence"] = (
    "out/ab/morph/metrics.json; out/qc/v41_stress_qc.json; out/qc/v41_root_demo_qc.json; "
    "out/qc/v41_splice_qc.json; out/qc/v41_morph_qc.json; out/qc/baseline_qc.json"
)
checks["asr_roundtrip"]["note"] = (
    "v4.1: stress 77/79=0.9747 (baseline 76/79, не совпали «празднике», «улыбайся»); "
    "root_demo 0/2=baseline («сделать»); splice 2/2; morph 1/2 («вдохновение»). "
    "Старый v4 root_demo 1/2 при 6 запланированных словах (лишние «привет/как/сказал/иди» "
    "из случайных слогов ASR не распознавал)"
)

checks["coverage"]["fixed"] = {
    "stress_79": stress["coverage"]["coverage"],
    "root_demo": demo["coverage"]["coverage"],
    "root_demo_tokens": f"{demo['coverage']['covered_tokens']}/{demo['coverage']['input_tokens']}",
    "morph_v_vdohnovenie": {
        "input": morph["coverage"]["input_tokens"],
        "covered": morph["coverage"]["covered_tokens"],
    },
}
checks["coverage"]["evidence"] = (
    "out/qc/v41_stress_qc.json; out/qc/v41_root_demo_qc.json; "
    "out/qc/v41_morph_qc.json; out/ab/morph/metrics.json"
)
checks["coverage"]["note"] = (
    "корневой demo v4.1: 2/11 = baseline (только «дела» splice×1 из «сделать» и «все»; "
    "остальных слов нет в единственном исходнике). Старый v4 давал 6/11 сборкой "
    "«привет/как/сказал/иди» из splice×2–4 случайных слогов, которые ASR не распознавал — "
    "в v4.1 такие склейки запрещены, покрытие честное и равно baseline. Stress 79/79=1.0, "
    "morph 2/2"
)

checks["render_time"]["fixed"] = {
    "elapsed_s": v41_bench["elapsed_sec"],
    "wall_s": v41_bench["wall_sec"],
    "elapsed_ratio": round(v41_bench["elapsed_sec"] / rep["bench"]["baseline"]["elapsed_sec"], 3),
    "wall_ratio": round(v41_bench["wall_sec"] / rep["bench"]["baseline"]["wall_sec"], 3),
}
checks["render_time"]["evidence"] = (
    "out/qc/bench_baseline.json; out/qc/v41_bench_fixed.json; out/qc/bench_fixed.json; BENCH.md"
)
checks["render_time"]["note"] = (
    "v4.1 стресс-прогон (35 клипов/35 видеовставок/1661 кадр): 13.781 с = 0.893× baseline "
    "15.432 с; v4-приёмочный прогон (sha 91920ce4…): 13.968 с = 0.905×"
)

checks["peak_ram"]["fixed"] = {
    "peak_tree_rss_mb": v41_bench["peak_tree_rss_mb"],
    "ratio": round(v41_bench["peak_tree_rss_mb"] / rep["bench"]["baseline"]["peak_tree_rss_mb"], 3),
}
checks["peak_ram"]["evidence"] = (
    "out/qc/bench_baseline.json; out/qc/v41_bench_fixed.json; out/qc/bench_fixed.json; BENCH.md"
)

det = rep["determinism"]
det["note"] = (
    (det.get("note", "") + " | v4.1: AniSub-текст, 2 прогона seed 0 → plan.json sha256 "
     "F8114BEE… одинаков (out/ab/quality_v41/determinism/)").strip(" |")
)

vs = checks["video_single_encode"]
vs["fixed"].update({
    "frames_bit_exact": single_pass["frames_bit_exact"],
    "of_frames": single_pass["concat_clip_frames"],
    "equal": single_pass["equal"],
    "bitrate_bps": stress["video"]["bit_rate"],
})
vs["evidence"] = (
    "out/ab/video/metrics.json; out/ab/video/loop_jump_contact_sheet.png; "
    "out/ab/video/loop_{before,after}.mp4; out/qc/v41_video_single_pass.json"
)
vs["note"] = (
    (vs.get("note", "") + " | v4.1: 35 видеовставок вместо субклипа на каждый кусок splice; "
     "stress 1661/1661 кадров result = конкатенация v0000..v0034 бит-в-бит "
     "(out/qc/v41_video_single_pass.json)").strip(" |")
)

checks["index_and_morph"]["fixed"]["v_vdohnovenie_plan"] = [
    {"text": "в", "kind": "word", "segs": [["tts_a.mp4", 13.11, 13.2]]},
    {"text": "вдохновение", "kind": "word", "segs": [["tts_c.mp4", 14.04, 15.12]]},
]
checks["index_and_morph"]["fixed"]["asr_text"] = mo_asr["asr_text"]
checks["index_and_morph"]["evidence"] = (
    "out/ab/morph/metrics.json; out/qc/v41_morph_qc.json; out/qc/sandbox/voice.db; voice.db"
)

checks["cli_and_db"]["note"] = (
    (checks["cli_and_db"].get("note", "") +
     " | v4.1: videos() исключает OUT, 0-байт, сгенерированные out*/msg_*/c*.mp4/v*.mp4/"
     "result*.mp4; сквозной index 10 на real.mp4+corrupt.mp4+zero.mp4+out/msg_1/c1.mp4 → "
     "в done только real.mp4 (54 слова), corrupt/zero пропущены с «[!] не проиндексирован», "
     "out/msg_1/c1.mp4 отфильтрован (out/qc/v41_idxtest2.log)").strip(" |")
)

# --- bench: актуальный v4.1, старый v4 сохраняем ----------------------
bl = rep["bench"]["baseline"]
old_fixed = rep["bench"]["fixed"]
rep["bench"]["v4_acceptance"] = {
    "fixed": old_fixed,
    "elapsed_ratio": rep["bench"]["elapsed_ratio"],
    "wall_ratio": rep["bench"]["wall_ratio"],
    "ram_ratio": rep["bench"]["ram_ratio"],
    "note": f"бенчмарк v4 (скрипт sha256 {old_sha}); отчёт out/qc/bench_fixed.json",
}
rep["bench"]["fixed"] = {
    "cmd": ["python", "out\\qc\\run_fixed_stress.py", "0"],
    "wall_sec": v41_bench["wall_sec"],
    "elapsed_sec": v41_bench["elapsed_sec"],
    "peak_tree_rss_mb": v41_bench["peak_tree_rss_mb"],
}
rep["bench"]["elapsed_ratio"] = round(v41_bench["elapsed_sec"] / bl["elapsed_sec"], 3)
rep["bench"]["wall_ratio"] = round(v41_bench["wall_sec"] / bl["wall_sec"], 3)
rep["bench"]["ram_ratio"] = round(v41_bench["peak_tree_rss_mb"] / bl["peak_tree_rss_mb"], 3)
rep["bench"]["report"] = "BENCH.md"
rep["bench"]["v41_bench_json"] = "out/qc/v41_bench_fixed.json"
rep["bench"]["note"] = (
    "v4.1 стресс-прогон в песочнице (out/qc/sandbox, БД-копия out/repro/v41_bench.sqlite, "
    "QWN_OUT=out/repro/v41_bench): 13.781 с / пик RAM 566.4 МБ; baseline 15.432 с / 882.1 МБ"
)

# --- v41_post_fix -----------------------------------------------------
det1 = ABQ / "determinism" / "anisub_run1_plan.json"
det2 = ABQ / "determinism" / "anisub_run2_plan.json"
det_sha = [hashlib.sha256(p.read_bytes()).hexdigest().upper() for p in (det1, det2)]


def case_brief(name):
    c = quality["cases"][name]
    pl = c.get("plan") or {}
    brief = {
        "result": f"out/ab/quality_v41/{name}/result.mp4" if name != "server_result_v4"
                  else "out/ab/quality_v41/server_result_v4/result.mp4",
        "duration_s": c["probe"]["duration_s"],
        "video_frames": c["probe"]["video_frames"],
        "cuts": c["cuts"]["cuts"],
        "median_shot_s": c["cuts"]["median_shot_s"],
        "whisper_words": c.get("whisper", {}).get("n_words"),
    }
    if pl:
        brief.update({
            "items": pl["items"],
            "subclips": pl["subclips"],
            "joints": pl["joints"],
            "splice_items": pl["splice_items"],
            "splice_pieces": pl["splice_pieces"],
            "token_coverage": pl["token_coverage"],
        })
        if name != "server_result_v4":
            brief["plan"] = f"out/ab/quality_v41/{name}/plan.json" if (ABQ / name / "plan.json").exists() \
                            else f"out/ab/quality_v41/{name}/plan.txt"
    return brief


rep["v41_post_fix"] = {
    "date": datetime.now().strftime("%Y-%m-%d"),
    "script_sha256": qq_sha,
    "previous_v4_script_sha256": old_sha,
    "problem_found": (
        "Серверный result.mp4 (v4) оказался хуже оригинала: 94 склейки/кадра, медиана плана "
        "0.267 с, Whisper medium искажает слова («публик Немелсинга», «Наши субтитры Сознание»). "
        "Локальное A/B-воспроизведение (тот же текст AniSub, voice.db): старый v4 — 35 элементов, "
        "45 субклипов, 7 splice-элементов до 4 кусков (2,3,2,1,2,3,4), 24.433 с, 72 cuts; "
        "Whisper: «публику доним», «наш, и», «дегулярных», «доним их». Причины: (1) splice "
        "собирал слова из 1–4 кусков, включая середины чужих слов; (2) find_stem резал хвост "
        "пропорционально при |Δlen|≤1 и брал word.startswith(w); (3) видео кодировалось "
        "отдельным субклипом на каждый кусок splice; (4) videos() индексировал старые "
        "сгенерированные out/msg_*/c*.mp4/v*.mp4; (5) битые/0-байт файлы попадали в done."
    ),
    "fixes": [
        "splice: SPLICE_MIN_LEN=2, SPLICE_MAX_PIECES=2, SPLICE_MIN_DUR=0.10; середины чужих слов "
        "запрещены (allow_middle=True только для одиночного вхождения слова целиком в слово БД); "
        "повтор чистого куска со штрафом −3.0; сортировка кандидатов без предпочтения середины",
        "find_stem: при |Δlen|≤1/равной длине слово берётся целиком (без пропорциональной обрезки "
        "хвоста); word.startswith(w) в обычном проходе пропускается (шанс на splice); хвостовой "
        "fallback allow_truncated — только после splice и при |Δlen|≤1; основа ≥4 букв",
        "видео: один видеоклип (вставка) на элемент плана, источник — самый длинный сегмент "
        "элемента; tpad=clone+trim=end_frame; внутренние стыки splice остаются только в audio joints",
        "videos(): исключены OUT, 0-байт/недоступные, сгенерированные out*/msg_*/result*/cN/vN/partN/clipN",
        "индексация: grab() возвращает None при ошибке/0 байт; listen() не пишет такие файлы в done/words, "
        "печатает «[!] не проиндексирован» и ставит ok_all=False",
        "pick_word: фильтрация пересекающихся с уже занятыми фрагментов (с фолбэком на повтор)",
    ],
    "ab_quality": {
        "artifacts": "out/ab/quality_v41/",
        "metrics": "out/ab/quality_v41/metrics.json",
        "whisper_summary": "out/ab/quality_v41/whisper_summary.json",
        "input_text": "out/ab/quality_v41/input_text.txt",
        "input_tokens": quality["input_tokens"],
        "db": quality["db"],
        "baseline_original_script_note": (
            "orig — результат оригинального скрипта (out/baseline/qqqf_orig.py) на voice.db; "
            "v4_old — старый v4 (sha 91920ce4…); v41 — финальный v4.1"
        ),
        "cases": {name: case_brief(name) for name in ("orig", "v4_old", "v41", "server_result_v4")},
        "whisper_medium": {
            "orig": "Добро пожаловать, мы публикуем аниме … (40 слов, разборчиво; пропущено 18 токенов)",
            "v4_old": "«публику доним», «наш, и», «дегулярных», «доним их» (46 слов)",
            "v41": "«Мы публикуем английские субтитры…», связно (41 слово); «аниме» не расслышано, "
                   "splice «публикуем»=«публику»+«ем», «аниме»=«ан»+«име»",
            "server_result_v4": "«публик Немелсинга», «Сознание, пути, перевод» (58 слов, 94 cuts)",
        },
    },
    "stress_79": {
        "qc": "out/qc/v41_stress_qc.json",
        "run": stress["msg_dir"],
        "clips": stress["clips"],
        "subclips": stress["subclips"],
        "video_frames": stress["video"]["nb_frames"],
        "planned_frames": stress["planned_frames"],
        "duration_s": stress["container"]["duration"],
        "end_drift_ms": stress["av"]["end_drift_ms"],
        "max_boundary_drift_ms": stress["av"]["max_boundary_drift_ms"],
        "I": stress["loudness"]["result"]["I"],
        "TP": stress["loudness"]["result"]["TP"],
        "clipped": stress["clipping"]["result_clipped_samples_ge_0.9999"],
        "n_planned_joints": stress["clicks"]["n_planned_joints"],
        "coverage": stress["coverage"]["coverage"],
        "asr_lcs": st_asr["lcs"],
        "asr_expected": st_asr["expected_words"],
        "asr_not_matched": st_asr["expected_not_matched"],
        "checks": stress["checks"],
    },
    "root_demo": {
        "qc": "out/qc/v41_root_demo_qc.json",
        "run": "out/ab/quality_v41/root_demo_v41",
        "clips": demo["clips"],
        "subclips": demo["subclips"],
        "video_frames": demo["video"]["nb_frames"],
        "duration_s": demo["container"]["duration"],
        "end_drift_ms": demo["av"]["end_drift_ms"],
        "max_boundary_drift_ms": demo["av"]["max_boundary_drift_ms"],
        "I": demo["loudness"]["result"]["I"],
        "TP": demo["loudness"]["result"]["TP"],
        "clipped": demo["clipping"]["result_clipped_samples_ge_0.9999"],
        "coverage": demo["coverage"],
        "asr_lcs": dm_asr["lcs"],
        "asr_expected": dm_asr["expected_words"],
        "asr_text": dm_asr["asr_text"],
        "checks": demo["checks"],
        "note": ("честное покрытие 2/11 = baseline: «дела» splice×1 (цельный срез из «сделать» 9.95–10.263) "
                 "и «все»; остальные слова отсутствуют в единственном исходнике"),
    },
    "splice_case": {
        "qc": "out/qc/v41_splice_qc.json",
        "run": "out/ab/quality_v41/splice",
        "text": "всехорошо всехорошо",
        "clips": splice["clips"],
        "subclips": splice["subclips"],
        "video_frames": splice["video"]["nb_frames"],
        "end_drift_ms": splice["av"]["end_drift_ms"],
        "max_boundary_drift_ms": splice["av"]["max_boundary_drift_ms"],
        "I": splice["loudness"]["result"]["I"],
        "TP": splice["loudness"]["result"]["TP"],
        "clipped": splice["clipping"]["result_clipped_samples_ge_0.9999"],
        "clicks": {k: v for k, v in clicks_summary(splice).items() if k != "joints"},
        "coverage": splice["coverage"]["coverage"],
        "asr_lcs": sp_asr["lcs"],
        "asr_expected": sp_asr["expected_words"],
        "asr_text": sp_asr["asr_text"],
        "checks": splice["checks"],
        "note": ("аудио-план кусков совпадает с v4 (2 внутренних стыка, max|Δ| 0.014008, 0.66×p95), "
                 "но видеовставок 2 вместо 4 субклипов (один клип на элемент)"),
    },
    "morph_case": {
        "qc": "out/qc/v41_morph_qc.json",
        "run": "out/ab/quality_v41/morph",
        "text": "в вдохновение",
        "clips": morph["clips"],
        "subclips": morph["subclips"],
        "video_frames": morph["video"]["nb_frames"],
        "I": morph["loudness"]["result"]["I"],
        "TP": morph["loudness"]["result"]["TP"],
        "clipped": morph["clipping"]["result_clipped_samples_ge_0.9999"],
        "coverage": morph["coverage"],
        "asr_lcs": mo_asr["lcs"],
        "asr_expected": mo_asr["expected_words"],
        "asr_text": mo_asr["asr_text"],
        "checks": morph["checks"],
    },
    "determinism": {
        "case": "AniSub input text (62 токена), seed 0, 2 прогона в out/repro/v44 и out/repro/v44_det",
        "plans": [
            "out/ab/quality_v41/determinism/anisub_run1_plan.json",
            "out/ab/quality_v41/determinism/anisub_run2_plan.json",
        ],
        "sha256": det_sha,
        "identical": len(set(det_sha)) == 1,
    },
    "video_single_pass": {
        "file": "out/qc/v41_video_single_pass.json",
        **single_pass,
    },
    "index_filter_tests": {
        "videos_filter": "out/repro/idxtest: videos() вернул только good.mp4 и sub/good2.mp4; "
                         "отсечены out/msg_1/{c1,v0001,result}.mp4, c1.mp4, v1.mp4, result.mp4, zero.mp4",
        "grab_errors": "grab() на отсутствующий/0-байт/битый файл → rows is None",
        "e2e_index": "out/repro/idxtest2: real.mp4 + corrupt.mp4 + zero.mp4 + out/msg_1/c1.mp4 → "
                     "index 10: done=[real.mp4 (54 слова)], corrupt/zero пропущены с «[!] не проиндексирован», "
                     "out/msg_1/c1.mp4 отфильтрован; log: out/qc/v41_idxtest2.log",
        "root_repo_videos": "videos() в D:\\splicing (QWN_OUT=out/repro/idx_out) → только 19427324005040.mp4",
    },
    "bench": {
        "baseline_elapsed_s": bl["elapsed_sec"],
        "baseline_wall_s": bl["wall_sec"],
        "baseline_peak_tree_rss_mb": bl["peak_tree_rss_mb"],
        "v41_elapsed_s": v41_bench["elapsed_sec"],
        "v41_wall_s": v41_bench["wall_sec"],
        "v41_peak_tree_rss_mb": v41_bench["peak_tree_rss_mb"],
        "elapsed_ratio": rep["bench"]["elapsed_ratio"],
        "wall_ratio": rep["bench"]["wall_ratio"],
        "ram_ratio": rep["bench"]["ram_ratio"],
        "file": "out/qc/v41_bench_fixed.json",
    },
    "limitations": [
        "Серверная библиотека E:\\vrode_automat_yzhe\\bot2\\local_out2 и серверная БД "
        "E:\\splicing\\voice_local_out2.db локально недоступны — подтверждение на реальной "
        "библиотеке только после прогона v4.1 пользователем на сервере.",
        "Латинские токены (anisub) в Russian Vosk-БД не находятся и пропускаются (как в оригинале); "
        "транслитерации нет.",
        "Splice v4.1 не идеален: «публикуем»=«публику»+«ем», «аниме»=«ан»+«име» (префиксы чужих "
        "слов, без середин); Whisper medium «аниме» не расслышал. Цель — отсутствие склеек из "
        "случайных слогов, а не идеальная морфология.",
        "Корневой demo: 2/11 = baseline; слова, отсутствующие в единственном исходнике, не "
        "синтезируются.",
    ],
}

# --- limitations ------------------------------------------------------
lim = rep["not_confirmed_and_limitations"]
new_lim = []
for item in lim:
    if item.startswith("Корневой demo:"):
        new_lim.append(
            "Корневой demo (v4.1): 2/11 = baseline — только «дела» (splice×1: цельный срез "
            "«дела» из «сделать») и «все»; остальных слов в единственном исходнике нет. "
            "Старый v4 добивал покрытие до 6/11 сборкой splice×2–4 из случайных слогов "
            "(«привет», «как», «сказал», «иди»), но ASR слышал «привет как дела и люди» (1/2 "
            "плановых слова, 3/6 старых) — в v4.1 такие склейки запрещены; ASR 0/2 = baseline."
        )
    elif item.startswith("Морфология:"):
        new_lim.append(item + " В v4.1 куски splice — от 2 букв, не более 2 кусков, середины чужих "
                              "слов запрещены (кроме одиночного вхождения слова целиком).")
    else:
        new_lim.append(item)
new_lim.extend([
    "AniSub A/B v4.1 (Whisper medium): связная речь лучше старого v4 («Мы публикуем английские "
    "субтитры…»), но «аниме» не распознано; splice «аниме» = «ан»+«име» (префиксы чужих слов).",
    "Латинские токены (anisub) в Russian Vosk-БД не находятся и пропускаются (как в оригинале); "
    "транслитерации нет — зафиксировано как ограничение.",
])
rep["not_confirmed_and_limitations"] = new_lim

rep["all_checks_pass"] = all(c["pass"] for c in rep["checks"])
rep["passed"] = sum(1 for c in rep["checks"] if c["pass"])
rep["total_checks"] = len(rep["checks"])

rp.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
print("script sha256:", qq_sha, "lines:", qq_lines)
print("checks:", rep["passed"], "/", rep["total_checks"], "all:", rep["all_checks_pass"])
print("stress:", rep["fixed"]["stress_79"]["clips"], "clips,", rep["fixed"]["stress_79"]["video"]["nb_frames"], "frames")
print("bench v41:", rep["bench"]["elapsed_ratio"], "x, RAM", rep["bench"]["fixed"]["peak_tree_rss_mb"])
print("determinism plans sha:", det_sha)
