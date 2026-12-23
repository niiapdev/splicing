# BENCH.md — время рендера, пик RAM и индексация (baseline vs v4 / v4.1)

Дата: 2026-12-21 (v4), 2026-12-23 (v4.1). Все числа — фактические измерения на этой машине (не оценки).
Сырые данные: `out/qc/bench_baseline.json`, `out/qc/bench_fixed.json` (v4),
`out/qc/v41_bench_fixed.json` (v4.1), `out/qc/baseline_qc.json`, `out/qc/fixed_qc_final.json`,
`out/qc/v41_stress_qc.json`; агрегат — `out/qc_report.json` (блоки `bench`, `v41_post_fix.bench`).

## 1. Стенд

| Параметр | Значение |
|---|---|
| CPU | Intel Core i3-10100, 4 ядра / 8 логических потоков |
| RAM | 15.83 ГБ |
| GPU | нет (только CPU) |
| ОС | Windows 10 19045 |
| Python | 3.13.4 |
| ffmpeg / ffprobe | 8.1.1-essentials_build (libx264, AAC) |
| Vosk | 0.3.45, `vosk-model-small-ru-0.22` |
| Silero VAD | `models/silero_vad.onnx` 2.15 МБ, `onnxruntime` 1.29.0 (CPU) |

## 2. Методика

- **Сценарий**: стресс-текст `out/qc/stress_text.txt` (79 токенов), песочница
  `out/qc/sandbox/` (5 видео: `19427324005040.mp4` + `tts_a..d.mp4`, БД 188 слов, 1280×720@30).
  Baseline — `out/qc/run_baseline_stress.py` (оригинальный `qqqf.py` из `out/baseline/sandbox/`),
  fixed — `out/qc/run_fixed_stress.py 0` (seed 0, `qqqf.py` v4; для v4.1 — тот же скрипт, БД-копия и
  отдельный `QWN_OUT`, чтобы не перезаписать 5 исторических `plan.json`). Порядок запуска: baseline, затем
  fixed; оба — «холодный» старт процесса (Vosk-модель и ONNX-сессия загружаются внутри).
- **Таймер**: `out/qc/run_timed.py` запускает сценарий как подпроцесс, внешний `WALL` — по
  `perf_counter` вокруг процесса, `ELAPSED` — собственный таймер рендера (`build`), печатаемый
  скриптом (только рендер, без импорта модулей и чтения БД).
- **Пик RAM**: каждые 50 мс опрашивается дерево процессов (Python + ffmpeg + воркеры Vosk)
  через `psutil`, суммируется RSS, берётся максимум (`PEAK_TREE_RSS`).

## 3. Основной результат

| Метрика | baseline (34 клипа) | v4, прогон 1 (`msg_1797833960`) | v4, прогон 2 (`msg_1797833705`) | v4 / baseline |
|---|---:|---:|---:|---:|
| `ELAPSED`, с (внутренний таймер) | 15.432 | 13.968 | 13.635 | **0.905× / 0.883×** |
| `WALL`, с (внешний) | 15.786 | 14.374 | 14.03 | 0.911× / 0.889× |
| `PEAK_TREE_RSS`, МБ | 882.1 | 569.9 | 583.5 | **0.646× / 0.661×** |
| клипов / субклипов | 34 / 34 | 35 / 35 | 35 / 35 | +1 клип (разбиение «мы идем гулять» + «парк») |
| кадров видео | 1615 | 1659 | 1659 | +44 кадра (55.300 с вместо 53.833 с) |
| длительность, с | 53.833 | 55.300 | 55.300 | +1.47 с (в т.ч. 1 лишний клип и паузы) |
| проходов кодирования видео | 2 | 1 | 1 | −1 |
| входов финальной команды ffmpeg | 35 | 2 | 2 | concat demuxer |
| символов финальной команды | 2751 | 170 | 170 | лимит Windows 32 767 не достигается |

**Критерии приёмки:**

- время рендера ≤ 1.5× baseline: **выполнено** — 13.968 / 15.432 = **0.905×** (и 0.883× во втором прогоне);
- пик RAM ≤ 12 ГБ: **выполнено** — 569.9 МБ (0.57 ГБ, 4.6% бюджета), на 35% ниже baseline (882.1 МБ).

Оба прогона v4 дали идентичный монтажный лист (`plan.json`, sha256
`c317ef47f3266bcc…`, 28 390 байт), QC-метрики совпали: 35 клипов, 1659 кадров, I=−16.0 LUFS,
TP=−2.1 dBTP, дрейф конца 0.0 мс, макс. дрейф границ 16.667 мс, клипнутых 0, ASR LCS 77/79.

### 3.1. v4.1 (финальный код, 2026-12-23)

`out/qc/v41_bench_fixed.json`: `python out/qc/run_timed.py out/qc/v41_bench_fixed.json -- python out/qc/run_fixed_stress.py 0`
при `QWN_ROOT=out/qc/sandbox`, копия БД `out/repro/v41_bench.sqlite`, `QWN_OUT=out/repro/v41_bench`
(песочница `out/qc/sandbox/out` и 5 исторических `plan.json` не тронуты).

| Метрика | baseline | v4 (`msg_1797833960`) | **v4.1 (`msg_1798001548`)** | v4.1 / baseline |
|---|---:|---:|---:|---:|
| `ELAPSED`, с | 15.432 | 13.968 | **13.781** | **0.893×** |
| `WALL`, с | 15.786 | 14.374 | **14.187** | 0.899× |
| `PEAK_TREE_RSS`, МБ | 882.1 | 569.9 | **566.4** | **0.642×** |
| элементов / видеовставок | 34 / 34 | 35 / 35 | **35 / 35** | 35 клипов |
| кадров видео | 1615 | 1659 | **1661** | 55.367 с |
| проходов кодирования видео | 2 | 1 | **1** | −1 |
| QC-дрейф конца / макс. границ | −199.2 / −260.5 мс | 0.0 / 16.667 мс | **0.667 / 16.667 мс** | ≤33 мс |
| I / TP | −16.7 / −1.3 | −16.0 / −2.1 | **−16.0 / −2.1** | норма |
| ASR LCS / покрытие | 76/79 / 79/79 | 77/79 / 79/79 | **77/79 / 79/79** | ≥ baseline |

Детерминизм v4.1 проверен на AniSub-тексте: 2 прогона seed 0 → одинаковый `plan.json`
(sha256 `F8114BBEF7F3A23B6D0E1C3A29CFA89BEAC342355CD17E0CC7B18E5167BF30C2`,
`out/ab/quality_v41/determinism/anisub_run{1,2}_plan.json`); старые 5 планов v4 сохранены
(`c317ef47…`). Время/память не выросли: изменения v4.1 уменьшили число видеоклипов в локальном A/B
(45→30 на AniSub) и не добавили тяжёлых проходов. Старые числа v4 — в `bench.v4_acceptance`.

## 4. Почему fixed быстрее (и где он тратит больше)

| Изменение | Эффект на время |
|---|---|
| Финальный mux через concat demuxer + `-c:v copy` вместо второго кодирования `libx264 medium crf20` всех 1659 кадров | основной выигрыш: один проход H.264 (veryfast crf22) вместо двух |
| Нет `-ss … -stream_loop -1`: точный сегмент `-ss va -t segdur` + `tpad=clone,trim=end_frame=N` | меньше декодирования исходника на длинных клипах |
| Потоки согласованы с ядрами: `WORKERS=4` (Vosk), `RENDER_THREADS=3`, `-threads/-filter_threads 2` у ffmpeg | нет конкуренции 4 кодировщиков × 8 потоков; RAM ниже |
| K-взвешенная нормализация (biquad-фильтры scipy), DC-removal, equal-power кроссфейд, VAD Silero на элемент | добавленные вычисления на CPU: доли секунды на 35 элементов (входят в 13.97 с) |
| 2-проходный мастер-аудио: `volume` + `alimiter` + `ebur128` замеры (итеративно) | +несколько вызовов ffmpeg по 55-с WAV; входит в 13.97 с |
| Финальный mux: AAC 192k 48 кГц mono вместо `loudnorm` | AAC-кодер работает с 48 кГц вместо 96 кГц |

## 5. Индексация (Vosk, для справки)

| Сценарий | baseline | v4 |
|---|---|---|
| Песочница: 5 файлов | 5 файлов, 164 слова; самый долгий файл (исходник) 10 с, TTS 6 с (`out/baseline/index_ext.log`) | 5 файлов, **188 слов**; исходник 8 с, TTS 5–6 с (`out/qc/index_fixed.log`) |
| Корень: 1 файл (`index 1`) | 37 слов, 7 с (`out/baseline/index.log`) | 54 слова, 7 с; `seek_corr +24.0 мс` (`out/qc/root_index.log`) |
| Корень: `stats` (после миграции) | 37 слов | 54 слова, таблицы `files_v2`, `file_meta`, `meta`, `words`, `done` сохранены (`out/qc/root_stats.log`) |

Рост числа слов (164→188) — не деградация, а следствие снижения порогов `MIN_CONF` 0.75→0.50,
`SHORT_CONF` 0.90→0.60, `MIN_WORD_DUR` 0.12→0.05 (B17): в песочнице появились «в», «вдохновение» и др.
Время индексации не выросло.

## 6. Мелкие рендеры (для контекста)

| Ролик | Клипов / видеовставок | Кадров | Длительность | I / TP | Время (лог) |
|---|---|---|---|---|---|
| Корневой `demo` (v4, старый) | 6 / 14 | 82 | 2.733 с | −16.0 / −2.3 | 7 с (`out/qc/root_demo.log`, вместе с догрузкой модели) |
| Корневой `demo` (v4.1) | 2 / 2 | 17 | 0.567 с | −16.0 / −2.5 | 2 с (`out/repro/demo_v41c.log`; артефакт `out/ab/quality_v41/root_demo_v41/`) |
| Корневой stdin «добро пожаловать все хорошо» (v4) | 2 / 2 | 42 | 1.400 с | −16.0 / −2.5 | 2 с (`out/qc/root_stdin.log`) |
| splice «всехорошо всехорошо» (v4) | 2 / 4 | 64 | 2.133 с | −16.0 / −2.5 | — (`out/ab/splice/after`) |
| splice «всехорошо всехорошо» (v4.1) | 2 / 2 | 64 | 2.133 с | −16.0 / −2.5 | — (`out/ab/quality_v41/splice`) |
| «в вдохновение» (v4) | 2 / 2 | 38 | 1.267 с | −16.0 / −2.5 | — (`out/ab/morph/after_v_vdohnovenie`) |
| «в вдохновение» (v4.1) | 2 / 2 | 38 | 1.267 с | −16.0 / −2.5 | — (`out/ab/quality_v41/morph`) |

## 7. Воспроизведение

```powershell
# baseline и fixed (из корня D:\splicing)
python out\qc\run_timed.py out\qc\bench_baseline.json -- python out\qc\run_baseline_stress.py
$env:QWN_ROOT='D:\splicing\out\qc\sandbox'; $env:QWN_OUT='D:\splicing\out\qc\sandbox\out'; $env:QWN_DB='D:\splicing\out\qc\sandbox\voice.db'
python out\qc\run_timed.py out\qc\bench_fixed.json -- python out\qc\run_fixed_stress.py 0
# v4.1 (отдельная БД-копия и QWN_OUT, чтобы не трогать 5 исторических sandbox-планов):
Copy-Item out\qc\sandbox\voice.db out\repro\v41_bench.sqlite
$env:QWN_OUT='D:\splicing\out\repro\v41_bench'; $env:QWN_DB='D:\splicing\out\repro\v41_bench.sqlite'
python out\qc\run_timed.py out\qc\v41_bench_fixed.json -- python out\qc\run_fixed_stress.py 0
```

Скрипты `run_baseline_stress.py`/`run_fixed_stress.py` читают `out/qc/stress_text.txt`, вызывают
`build(con, parse_text(text), seed=0, out_dir=…)` и печатают `ELAPSED <секунды>`.
