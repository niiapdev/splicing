# qqqf.py (qwn.py) v4 — видеопоздравление из реплик

Собирает короткий ролик из реальных фраз, найденных в видеофайлах библиотеки, по введённому тексту:
находит слова/фразы в индексе Vosk, при необходимости режет и склеивает куски (`splice`), готовит звук
(тишина/музыка по краям, громкость, кроссфейды), режет видео ровно под аудио-таймлайн и собирает
`result.mp4` (H.264 720p@30 + AAC 48 кГц mono, −16 LUFS, TP ≤ −1.5 dBTP).

Версия 4 — результат аудита (`AUDIT.md`) и исправления 19 дефектов (`CHANGELOG.md`), с A/B-доказательствами
(`out/ab/`), встроенным QC (`out/qc_report.json`) и бенчмарком (`BENCH.md`). Только CPU, Windows.

## 1. Что нужно

| Компонент | Версия / путь |
|---|---|
| Python | 3.13.4 (Windows x64) |
| Python-пакеты | `python -m pip install -r requirements.txt` (готовые wheel, без компиляторов) |
| ffmpeg / ffprobe | 8.x в `PATH` (проверено на 8.1.1-essentials_build) |
| Модель Vosk | `vosk-model-small-ru-0.22/` рядом со скриптом (или `QWN_MODEL_DIR`) |
| Silero VAD | `models/silero_vad.onnx` (2.15 МБ; опционально — без него энергетический фолбэк) |

`torch`, `faster-whisper`, GPU, облака и платные API **не используются** (`torch`/`faster-whisper`
стояли только для аудит-экспериментов и в `qqqf.py` не импортируются). Пик RAM на стресс-сценарии —
0.57 ГБ (бюджет 12 ГБ), см. `BENCH.md`.

Установка с нуля:

```powershell
python -m pip install -r requirements.txt
# скачать vosk-model-small-ru-0.22 (44 МБ, https://huggingface.co/rhasspy/vosk-models) в папку скрипта
# скачать silero_vad.onnx (https://github.com/snakers4/silero-vad) в models\silero_vad.onnx
ffmpeg -version   # должен работать
```

## 2. Быстрый старт (CLI)

Все старые команды сохранены:

```powershell
python qqqf.py index [N]        # проиндексировать до N новых видео из папки (по умолчанию 10)
python qqqf.py stats            # статистика базы (файлы, слова, топ слов)
python qqqf.py demo             # демо-текст: "привет как дела я сказал иди сюда да да все хорошо"
python qqqf.py --text "добро пожаловать все хорошо"
python qqqf.py                  # интерактивный ввод текста в консоли
```

Дополнительные флаги и команды:

```powershell
python qqqf.py --seed 0 --no-open --no-index --text "привет как дела"
python qqqf.py qc out\msg_1797833990                      # встроенный QC артефакта
python qqqf.py qc out\msg_1797833990 --json qc.json       # + сохранить полный JSON
python qqqf.py qc out\msg_1797833990 --no-asr              # без Vosk-раундтрипа (быстрее)
```

- `--seed S` — seed детерминированного выбора кандидатов (по умолчанию `0`). Два прогона с одним seed
  на одной и той же БД дают побайтово одинаковый `plan.json`.
- `--no-open` — не открывать `result.mp4` в плеере по завершении.
- `--no-index` — не догружать отсутствующие слова из папки перед сборкой.
- `qc <msg_dir>` — проверки артефакта: клипы/кадры/дрейф, `ebur128` (I/TP/LRA), клиппинг, щелчки на
  splice-стыках, покрытие слов, ASR-round-trip и LCS, лаг `master.wav` относительно `audio.wav`.
  В конце печатает `проверки: {...}` — булевы критерии приёмки.

### Переменные окружения

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `QWN_ROOT` | папка библиотеки (где лежат видео и `voice.db`) | папка скрипта |
| `QWN_DB` | путь к SQLite-базе | `<ROOT>/voice.db` |
| `QWN_OUT` | папка результатов `msg_*` | `<ROOT>/out` |
| `QWN_MODEL_DIR` | папка модели Vosk | `<скрипт>/vosk-model-small-ru-0.22` |
| `QWN_VAD_MODEL` | путь к `silero_vad.onnx` | `<скрипт>/models/silero_vad.onnx` |
| `QWN_NO_VAD=1` | отключить Silero VAD (энергетический фолбэк) | выкл. |
| `QWN_NO_TIMBRE=1` | отключить бонус за тембр | выкл. |
| `QWN_SEED` | seed по умолчанию | `0` |

Песочница для тестов не трогает рабочий корень: см. `out/qc/run_fixed_stress.py`
(`QWN_ROOT=out\qc\sandbox`, `QWN_DB=...\voice.db`, `QWN_OUT=...\out`).

## 3. Что получается в папке `out\msg_<время>` (или в `out_dir`, если `build()` вызван из скрипта)

| Файл | Что это |
|---|---|
| `result.mp4` | итоговый ролик: видео 1280×720@30 (concat copy субклипов, один проход H.264), AAC 192k 48 кГц mono |
| `master.wav` | мастер-аудио float 48 кГц (I=−16.0 LUFS, TP=−2.1 dBTP), из него кодируется AAC |
| `audio.wav` | «премастер»: склейка элементов с паузами (16 бит 48 кГц); на нём QC измеряет щелчки стыков |
| `v0000.mp4 …` | видео-субклипы (по одному на кусок splice; ровно `frames` кадров, `start_time=0`) |
| `clips.txt` | список субклипов для concat demuxer |
| `plan.json` | детерминированный монтажный лист v4: seed, токены, элементы, сегменты, `piece_bounds`, сэмплы/кадры, субклипы, стыки, итоговые длительности |
| `plan.txt` | текстовый план (совместимость со старым форматом; для baseline-прогонов) |

## 4. Как устроен пайплайн (кратко)

1. **Индексация** (`index`): ffmpeg → 16 кГц mono → Vosk (`SetWords`) → слова с `conf` и таймингами.
   Для каждого файла измеряется `seek_corr` (расхождение таймлайна Vosk и ffmpeg-seek: у исходника
   +24.0 мс, у TTS 0) и 24-полосная лог-сигнатура тембра; всё в `file_meta`. Пороги: `MIN_CONF=0.50`,
   `SHORT_CONF=0.60` (слова ≤2 букв), `MIN_WORD_DUR=0.05`.
2. **Текст** (`parse_text`): пунктуация сохраняется и задаёт паузы (`PUNCT_PAUSE`: `…` 0.40,
   `? ! .` 0.34, `: ; —` 0.26, `,` 0.20); по умолчанию 160 мс между фразами, 80 мс между словами;
   после последнего элемента пауза не добавляется.
3. **Монтажный лист** (`build`): фразы (2–4 слова, гэп ≤0.45 с, не через пунктуацию) → слово →
   морфология `find_stem` (запрет подмены целым чужим stem; срез с энергоснапом к впадине и
   zero-crossing) → `splice` из кусков (минимальная длина куска 1, до 4 кусков, приоритет одного
   файла/голоса, штрафы за reuse). Выбор — детерминированный скоринг с `random.Random(seed)`:
   conf, длительность, бонус за тот же файл (+0.9) и тембр (до +1.2 по косинусу лог-сигнатур).
4. **Звук** (`process_audio_item`): decode с поправкой `seek_corr` → DC-removal → `energy_trim`
   (VAD Silero + ВЧ-огибающая, margin 10 мс) → K-взвешенная нормализация к −20 LUFS с потолком 0.85
   (без hard clip) → equal-power кроссфейд 5 мс между кусками splice → внешние фейды 6 мс.
5. **Таймлайн**: сэмплы 48 кГц — мастер; `frame_end = round(cur_сэмплы / 1600)` накопительно;
   ошибка не копится (≤0.5 кадра = 16.7 мс); WAV добивается нулями до `total_frames*1600`.
6. **Видео**: субклипы по кускам splice; для каждого — точный сегмент `-ss vstart -t segdur -i` +
   `scale/pad/fps/setpts` + `tpad=stop_mode=clone:stop=-1,trim=end_frame=N` (без `-stream_loop`,
   `start_time=0`, ровно N кадров), `libx264 veryfast crf22`, `-threads 2` (`RENDER_THREADS=3`).
7. **Мастер-громкость**: `audio.wav` → итеративно `volume` + `alimiter=limit=0.75:level=disabled:
   attack=5:release=80:latency=1` + `aresample=48000` до ebur128 I=−16.0 ±0.05 → `master.wav`.
8. **Финал**: `ffmpeg -f concat -safe 0 -i clips.txt -i master.wav -map 0:v:0 -map 1:a:0 -c:v copy
   -c:a aac -b:a 192k -ar 48000 -ac 1 -movflags +faststart -t total_dur result.mp4`; коды возврата
   проверяются. `plan.json`/`plan.txt` пишутся после успешной сборки.
9. **QC** (`qc`): см. §2 и `out/qc_report.json`.

## 5. База данных и миграция

- Таблицы: `words(file, w, a, b, conf)` и `done(file, n)` — старый формат, сохранён;
  новые таблицы `files_v2`, `file_meta` (sig, seek_corr, …), `meta` (`index_version=2`).
- При первом запуске v4 на старой БД выполняется миграция: создаются новые таблицы, файлы со старой
  версией индекса переиндексируются (`index 1` / `index`). Данные `words`/`done` не удаляются.
- В корне `D:\splicing` миграция уже выполнена: `voice.db` — `index_version=2`, 54 слова
  (было 37), 1 файл, `seek_corr=+24.0 мс`. Бэкап исходной БД: `out\baseline\voice_root_backup.db`.
- Исходные видео не изменяются (`19427324005040.mp4`, sha256 `1dedcdfa…`).
- Осторожно: если путь к уже проиндексированному файлу изменился, старые строки `words` для старого
  пути остаются «сиротами» (в корне путь не менялся).

## 6. Проверка качества и доказательства

| Файл | Содержимое |
|---|---|
| `AUDIT.md` | аудит оригинала: B1–B19, 17 гипотез, улики `out/audit/`, `out/baseline/` |
| `CHANGELOG.md` | что и как исправлено (B1–B19 → фикс → A/B), что не подтверждено |
| `out/qc_report.json` | единый приёмочный отчёт: 14 проверок (все PASS), baseline/fixed, бенч, A/B |
| `out/ab/` | A/B по зонам: `sync/`, `splice/`, `trim/`, `loudness/`, `video/`, `morph/` — WAV до/после, PNG-спектрограммы/графики, `metrics.json`, скрипты `_ab1.py`, `_ab2.py`, `build_cases.py`, `trim_probe.py` |
| `BENCH.md` | стенд, методика, время и пик RAM (baseline vs v4), индексация |
| `out/qc/` | сырые JSON/логи: `baseline_qc.json`, `fixed_qc_final.json`, `root_demo_qc.json`, `bench_*.json`, `qc_baseline.py`, `make_report.py` и др. |

### Ключевые числа (стресс-ролик: 79 слов, 35 клипов, песочница 5 видео)

| Критерий | baseline | v4 |
|---|---|---|
| A/V-дрейф в конце / макс. на границах | −199.2 мс / −260.5 мс (34 клипа) | **0.0 мс / 16.7 мс** (35 клипов) |
| Integrated / True Peak | −16.7 LUFS / −1.3 dBTP | **−16.0 LUFS / −2.1 dBTP** |
| Частота дискретизации аудио | 96 000 Гц | **48 000 Гц** |
| Клипнутые сэмплы (result/wav/master) | 0 | **0 / 0 / 0** |
| Щелчок на splice-стыке «всехорошо» | \|Δ\|=0.0482, 2.29× p95 | **\|Δ\|=0.0140, 0.66× p95** |
| ASR LCS (Vosk) | 76/79 = 0.962 | **77/79 = 0.975** |
| Покрытие слов | 79/79 = 1.0 | **79/79 = 1.0** |
| Корневой demo: покрытие / ASR LCS | 2/11 / 0 из 2 | **6/11 / 1 из 2** («привет как дела и люди») |
| Время рендера (ELAPSED) | 15.43 с | **13.97 с (0.905×)** |
| Пик RAM дерева процессов | 882.1 МБ | **569.9 МБ (0.646×)** |
| Детерминизм (seed 0) | 3 прогона → 3 плана | **5 прогонов → 1 plan.json** (sha256 `c317ef47…`) |

### Воспроизведение A/B и QC

```powershell
$env:QWN_ROOT='D:\splicing\out\qc\sandbox'; $env:QWN_OUT='D:\splicing\out\qc\sandbox\out'; $env:QWN_DB='D:\splicing\out\qc\sandbox\voice.db'
python out\ab\_ab2.py                       # все A/B-зоны (sync, splice, trim, loudness, video, morph)
python out\qc\qc_baseline.py                # QC baseline-стресса → out\qc\baseline_qc.json
python qqqf.py qc out\qc\sandbox\out\msg_1797833960 --json out\qc\fixed_qc_final.json
python out\qc\make_report.py                # пересобрать out\qc_report.json
```

### Проверка на другом сервере / из свежего клона

```bash
# 1) быстрая структурная проверка репозитория (не требует ffmpeg/Vosk/моделей):
python verify_repo.py

# 2) установка окружения (Linux/Windows, только CPU):
python -m pip install -r requirements.txt
# ffmpeg/ffprobe 8.x должны быть в PATH; Vosk-модель и models/silero_vad.onnx уже в репозитории

# 3) CLI и встроенный QC на готовом артефакте из репозитория:
python qqqf.py stats
python qqqf.py qc out/qc/sandbox/out/msg_1797833960 --json out/qc/server_qc.json
python qqqf.py --no-open --text "привет как дела"     # пересборка на сервере
```

- `verify_repo.py` проверяет наличие обязательных артефактов, валидность `out/qc_report.json`
  (14/14 PASS), sha256 исходного видео, схему `voice.db`, `plan.json` пяти детерминированных
  прогонов и наличие A/B-файлов. Код возврата 0 — всё в порядке.
- Абсолютные пути в `voice.db` (`D:\splicing\...`) не мешают свежему клону: `qqqf.py` ищет медиа по
  имени файла в текущей папке библиотеки (`_resolve_src`), а `index` не создаёт дублей для уже
  проиндексированного файла. Проверено на копии с несуществующим старым путём.
- В репозиторий включены модель Vosk `vosk-model-small-ru-0.22/` (87 МБ) и `models/silero_vad.onnx`
  (2.1 МБ), поэтому клон самодостаточен (нужны только ffmpeg и Python-пакеты). Если модель не нужна
  на сервере — её можно не скачивать/удалить, указав `QWN_MODEL_DIR`.
- Временные каталоги аудита `out/audit/tmp*` и дубликат модели в `out/baseline/sandbox/` в git не
  входят (`.gitignore`); они не нужны для проверки и воспроизведения A/B.

## 7. Ограничения (подробно — `CHANGELOG.md` §4)

- Hard clip ±0.99 в baseline на корпусе не проявлялся (латентный дефект; закрыт потолком 0.85 и лимитером).
- Морфология: «празднике» → stem(праздник), «улыбайся» → срез «улыбаясь»; итог ASR 77/79 (не 79/79).
- Корневой demo: 6/11 слов (остальных нет в исходнике), ASR 3/6; splice из коротких кусков менее
  разборчив, чем целые слова.
- Внутренние паузы фраз (≤0.45 с) VAD не чистятся; на TTS-корпусе это тишина, на реальном аниме с BGM —
  остаточный риск.
- Vosk-индексация слегка варьирует тайминги (±3 мс) между запусками; детерминизм плана гарантирован
  при фиксированной БД.
