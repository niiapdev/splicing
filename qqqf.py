# -*- coding: utf-8 -*-
"""
qwn.py — видеопоздравление из реальных реплик аниме. Production v4.

Что изменено в v4 (см. AUDIT.md / CHANGELOG.md):
  * мастер-таймлайн по звуку в сэмплах 48 кГц; границы кадров считаются
    накопленным округлением round(t*FPS) — дрейф не копится, хвост не режется;
  * видео: точный сегмент (без -ss ... -stream_loop -1), tpad-clone вместо
    прыжка, ровно N кадров, start_time=0; финальная сборка через concat
    demuxer + -c:v copy (без второго перекодирования и без лимита cmdline);
  * звук: VAD Silero (точечно, с кэшем модели; при отсутствии — честный
    энергетический фолбэк) + сохранение фрикативов; K-взвешенная нормализация
    без hard clip; equal-power кроссфейд на splice-стыках; DC-removal;
    «выравнивание» громкости (volume + alimiter, 48 кГц);
  * матчинг: детерминированный seed, целочисленные ключи used, скоринг с
    бонусом за тот же файл/тембр (кэш сигнатур файлов), запрет подмены
    целым чужим stem, энергетический снап срезов;
  * индекс: пороги conf/dur снижены, таймлайн Vosk калибруется относительно
    ffmpeg-seek; схема БД расширяется только новыми таблицами (миграция);
  * пунктуация сохраняется и задаёт паузы; CLI и старые команды совместимы.

CLI:
  python qqqf.py index [N]      — проиндексировать до N новых файлов
  python qqqf.py stats          — статистика базы
  python qqqf.py demo           — демо-текст
  python qqqf.py [--seed S] [--no-open] [--text "…"] [--no-index]
  python qqqf.py qc <папка>     — встроенный QC артефакта (result.mp4 + plan.json)
"""
import json, os, random, re, shutil, sqlite3, subprocess, sys, time, wave
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("QWN_ROOT", SCRIPT_DIR))
DB = Path(os.environ.get("QWN_DB", ROOT / "voice.db"))
OUT = Path(os.environ.get("QWN_OUT", ROOT / "out"))
MODEL_DIR = Path(os.environ.get("QWN_MODEL_DIR", SCRIPT_DIR / "vosk-model-small-ru-0.22"))
VAD_MODEL = Path(os.environ.get("QWN_VAD_MODEL", SCRIPT_DIR / "models" / "silero_vad.onnx"))

VID = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".ts"}
W, H, FPS = 1280, 720, 30
SR = 48000
SAMPLES_PER_FRAME = SR // FPS          # 1600 ровно при 48 кГц / 30 fps

# ─── потоки: согласованы с числом логических ядер ────────────────────────
LOGICAL = os.cpu_count() or 4
PHYS = max(1, LOGICAL // 2) if LOGICAL >= 4 else LOGICAL
WORKERS = max(1, min(4, PHYS))
BATCH = WORKERS * 2
FFMPEG_THREADS = max(1, min(2, PHYS // 2)) if PHYS >= 2 else 1
RENDER_THREADS = max(1, min(3, (LOGICAL - 1) // FFMPEG_THREADS)) if LOGICAL > 1 else 1
ENCODE_PRESET = "veryfast"
ENCODE_CRF = "22"

# ─── индексация ──────────────────────────────────────────────────────────
INDEX_VERSION = 2
MIN_CONF = 0.50         # было 0.75: низкая уверенность Vosk не должна терять слова
SHORT_CONF = 0.60       # для слов длиной <=2 (было 0.90)
MIN_WORD_DUR = 0.05     # было 0.12 (0.119999… у «и» не проходило)
MAX_WORD_DUR = 3.0
MAX_FILES_PER_RUN = 12
MAX_PHRASE = 4
AUTO_OPEN = True
DEMO_TEXT = "привет как дела я сказал иди сюда да да все хорошо"
SEED = int(os.environ.get("QWN_SEED", "0"))
USE_VAD = os.environ.get("QWN_NO_VAD", "") not in ("1", "true", "True")
USE_TIMBRE = os.environ.get("QWN_NO_TIMBRE", "") not in ("1", "true", "True")

# ─── звук ────────────────────────────────────────────────────────────────
WORD_GAP_S = 0.08       # пауза между отдельными словами
PHRASE_GAP_S = 0.16     # пауза между фразами (2+ слов) без пунктуации
SPLICE_GAP_S = 0.0      # внутри splice — без пауз
FADE_S = 0.006          # внешний фейд куска
XFADE_S = 0.005         # equal-power кроссфейд на внутренних splice-стыках
TRIM_MARGIN = 0.010     # отступ от границы речи после trim
ITEM_TARGET_LUFS = -20.0  # K-взвешенная цель для каждого элемента
ITEM_PEAK_CAP = 0.85    # потолок сэмпла после нормализации (без clip)
MIN_CLIP_S = 0.05       # короче — брак (0.09 c у «в» должно проходить)
PUNCT_PAUSE = [("...", 0.40), ("…", 0.40), ("?", 0.34), ("!", 0.34), (".", 0.34),
               (":", 0.26), (";", 0.26), ("—", 0.26), ("–", 0.24), (",", 0.20)]

# ─── матчинг ────────────────────────────────────────────────────────────
USE_STEM = True
USE_SLICE = True
USE_SPLICE = True
SPLICE_MIN_LEN = 2
SPLICE_MIN_DUR = 0.10
SPLICE_MAX_PIECES = 2
PHRASE_MAX_GAP = 0.45
LOUDNORM = True
FINAL_LUFS, FINAL_TP = -16.0, -1.5
FINAL_LIMIT = 0.75      # сэмпловый потолок лимитера (-2.5 dBFS; ebur128 TP ~ -2.0…-2.1)

_PIECE_CACHE = {}
_PIECE_CUT_CACHE = {}
_SEEK_CORR = {}
_SIG_CACHE = {}
_SIG_DB = {}            # file -> sig (np.float32) для быстрого доступа при скоринге
_VAD_SESS = None
_VAD_FAILED = False
_VOSK_MODEL = None
_WARNINGS = []


def warn(msg):
    _WARNINGS.append(str(msg))
    try:
        print(f"  [!] {msg}", file=sys.stderr, flush=True)
    except Exception:
        pass


def _resolve_src(path):
    """Локальный путь к медиа из БД. БД может быть перенесена с другого стенда
    (в т.ч. с Windows на Linux): если исходного пути нет, ищем файл по имени
    в ROOT/SCRIPT_DIR/cwd. Ключи БД и plan.json при этом не меняются."""
    s = str(path)
    p = Path(s)
    try:
        if p.exists():
            return p
    except OSError:
        pass
    name = s.replace("\\", "/").rstrip("/").split("/")[-1]
    if name:
        for base in (ROOT, SCRIPT_DIR, Path.cwd()):
            try:
                cand = base / name
                if cand.exists():
                    return cand
            except OSError:
                pass
    return p


def _base_name(path):
    return str(path).replace("\\", "/").rstrip("/").split("/")[-1]


_GEN_DIRS = {"out", "output", "outputs", "tmp", "temp"}
_GEN_NAME_RE = re.compile(
    r"^(?:result(?:[_.-].*)?|c\d+|v\d+|part\d+|clip\d+)\.(?:mp4|mkv|avi|mov|m4v|ts)$", re.I)


def _rel_path(path):
    """Относительный путь для логов (от ROOT), чтобы было видно, откуда файл."""
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except Exception:
        return str(path)


def _is_generated_output(p):
    """Отсекает старые результаты рендера, лежащие внутри библиотеки:
    out/msg_*/c*.mp4, v*.mp4, result*.mp4 и т.п. Их нельзя индексировать
    как исходники (иначе монтаж строится из обрывков прежних роликов)."""
    p = Path(p)
    try:
        parts = p.resolve().relative_to(ROOT.resolve()).parts
    except Exception:
        parts = p.parts
    dirs = [x.lower() for x in parts[:-1]]
    if any(d in _GEN_DIRS or d.startswith("msg_") or d == "video_message" for d in dirs):
        return True
    low = p.name.lower()
    if "result" in low or "video_message" in low:
        return True
    return bool(_GEN_NAME_RE.match(p.name))


def sh(c):
    return subprocess.run(c, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def sh_bytes(c):
    return subprocess.run(c, capture_output=True)


def db():
    """Схема расширяется только новыми таблицами (миграция без потери данных)."""
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS words(w TEXT, file TEXT, a REAL, b REAL, conf REAL)")
    con.execute("CREATE INDEX IF NOT EXISTS ix ON words(w)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_file ON words(file, a)")
    con.execute("CREATE TABLE IF NOT EXISTS done(file TEXT PRIMARY KEY, n INTEGER)")
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS file_meta(file TEXT PRIMARY KEY, seek_corr REAL, "
                "sig BLOB, dur REAL, updated REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS files_v2(file TEXT PRIMARY KEY, version INTEGER, "
                "indexed REAL)")
    con.commit()
    return con


def videos():
    out_res = None
    try:
        out_res = OUT.resolve()
    except OSError:
        pass
    res = []
    for p in sorted(ROOT.rglob("*")):
        if p.suffix.lower() not in VID:
            continue
        try:
            pr = p.resolve()
            if out_res is not None and (pr == out_res or out_res in pr.parents):
                continue
            if not p.is_file() or p.stat().st_size <= 0:
                continue
        except OSError:
            continue
        if _is_generated_output(p):
            continue
        res.append(p)
    return res


# ─── индексация ──────────────────────────────────────────────────────────

def init_worker():
    global MODEL
    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    MODEL = Model(str(MODEL_DIR))


def _seek_probe_16k(path, start_s, dur_s):
    """Сырой seek-декод в 16 кГц mono s16 без коррекции (для калибровки)."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start_s:.4f}", "-t", f"{dur_s:.4f}",
           "-i", str(_resolve_src(path)), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    r = sh_bytes(cmd)
    if r.returncode != 0 or not r.stdout:
        return np.zeros(0, np.int16)
    return np.frombuffer(r.stdout, np.int16)


def _corr_from_head(path, head_bytes, probe_start=1.0, probe_dur=0.4, sr=16000):
    """Сдвиг (в секундах), который надо ДОБАВИТЬ к Vosk-таймкоду при seek-декоде.
    head_bytes — полный декод с начала файла (s16le 16 кГц), минимум probe_start+probe_dur."""
    head = np.frombuffer(head_bytes, np.int16).astype(np.float32)
    k0 = int(round(probe_start * sr))
    need = k0 + int(probe_dur * sr) + 1
    if len(head) < need:
        return 0.0
    probe = _seek_probe_16k(path, probe_start, probe_dur).astype(np.float32)
    if len(probe) < int(0.15 * sr):
        return 0.0
    maxd = int(0.15 * sr)
    if k0 - maxd < 0 or k0 + len(probe) + maxd > len(head):
        maxd = max(0, min(k0, len(head) - k0 - len(probe)))
    if maxd < 8:
        return 0.0
    seg = head[k0 - maxd: k0 + len(probe) + maxd].astype(np.float64)
    p = probe.astype(np.float64)
    if float(np.dot(p, p)) < 1e-6:
        return 0.0
    corr = np.correlate(seg, p, "valid")            # индекс d+maxd => сдвиг d
    # нормировка на энергию окна seg
    c2 = np.concatenate([[0.0], np.cumsum(seg * seg)])
    win = len(p)
    e_seg = np.sqrt(np.maximum(c2[win:win + len(corr)] - c2[:len(corr)], 1e-9))
    e_p = np.sqrt(float(np.dot(p, p)))
    ncc = corr / (e_seg * e_p)
    best = int(np.argmax(ncc))
    if float(ncc[best]) < 0.6:
        return 0.0
    shift_meas = (best - maxd) / float(sr)          # seek-отсчёт = full[t + shift_meas]
    corr_add = -shift_meas
    if abs(corr_add) > 0.15:
        return 0.0
    return float(corr_add)


def _sig_from_s16(pcm_bytes, sr=16000):
    """Дешёвая тембровая сигнатура файла (24 лог-полосы, L2-норма), без нейросетей.
    Считается по первым ~15 с уже декодированного потока и кэшируется в БД."""
    x = np.frombuffer(pcm_bytes[: 15 * sr * 2], np.int16).astype(np.float32) / 32768.0
    n_fft, hop = 512, 256
    if len(x) < n_fft + hop:
        return np.zeros(0, np.float32)
    nfr = 1 + (len(x) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(nfr)[:, None]
    fr = x[idx]
    rms = np.sqrt(np.mean(fr * fr, axis=1) + 1e-12)
    if not np.any(rms > 0):
        return np.zeros(0, np.float32)
    thr = max(0.004, 0.25 * float(np.percentile(rms, 95)))
    sel = rms > thr
    if int(sel.sum()) < 3:
        sel = rms >= float(np.percentile(rms, 80))
    win = np.hanning(n_fft).astype(np.float32)
    spec = np.abs(np.fft.rfft(fr[sel] * win, axis=1)) ** 2
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    edges = np.geomspace(100.0, 7000.0, 25)
    bands = []
    for i in range(24):
        m = (freqs >= edges[i]) & (freqs < edges[i + 1])
        bands.append(float(np.mean(spec[:, m])) if m.any() else 1e-12)
    v = np.log10(np.array(bands, np.float32) + 1e-12)
    v = v - float(v.mean())
    nrm = float(np.linalg.norm(v)) + 1e-9
    return (v / nrm).astype(np.float32)


def _sig_from_file(path):
    cmd = ["ffmpeg", "-v", "error", "-t", "15.0", "-i", str(_resolve_src(path)), "-vn",
           "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    r = sh_bytes(cmd)
    if r.returncode != 0 or not r.stdout:
        return np.zeros(0, np.float32)
    return _sig_from_s16(r.stdout)


def grab(path):
    from vosk import KaldiRecognizer
    rel = _rel_path(path)
    try:
        if not Path(path).is_file() or Path(path).stat().st_size <= 0:
            print(f"  [!] пропуск (файла нет или 0 байт): {rel}", flush=True)
            return str(path), None, 0.0, b"", 0.0
    except OSError:
        print(f"  [!] пропуск (файл недоступен): {rel}", flush=True)
        return str(path), None, 0.0, b"", 0.0
    d = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(path)]).stdout.strip()
    try:
        dur = float(d)
    except ValueError:
        dur = 0.0
    total = dur / 60
    print(f"  [>] старт: {rel} ({total:.0f} мин)", flush=True)
    rec = KaldiRecognizer(MODEL, 16000); rec.SetWords(True)
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-ar", "16000", "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=10**7)
    rows, fed, mark = [], 0, 120
    head_need = 15 * 16000 * 2
    head = bytearray()

    def take(js):
        for w in json.loads(js).get("result", []):
            c, dd = w.get("conf", 0.0), w["end"] - w["start"]
            if c < MIN_CONF: continue
            if len(w["word"]) <= 2 and c < SHORT_CONF: continue
            if not MIN_WORD_DUR <= dd <= MAX_WORD_DUR: continue
            rows.append((w["word"].lower().replace("ё", "е"), str(path),
                         round(float(w["start"]), 3), round(float(w["end"]), 3), float(c)))

    while True:
        buf = p.stdout.read(8000)
        if not buf: break
        if len(head) < head_need:
            head.extend(buf[: head_need - len(head)])
        fed += len(buf); sec = fed / 32000
        if sec >= mark:
            print(f"      {rel}: {sec/60:.1f}/{total:.0f} мин, слов {len(rows)}",
                  flush=True)
            mark += 120
        if rec.AcceptWaveform(buf): take(rec.Result())
    take(rec.FinalResult())
    p.stdout.close()
    rc = p.wait()

    # файл не открылся/не декодировался: это НЕ «0 слов», а сбой — не помечаем done
    if rc != 0 or fed == 0:
        print(f"  [!] пропуск (ffmpeg не смог декодировать, rc={rc}, байт={fed}): {rel}",
              flush=True)
        return str(path), None, 0.0, b"", dur

    corr, sig = 0.0, b""
    try:
        hb = bytes(head)
        corr = _corr_from_head(path, hb[: int(2.6 * 16000) * 2])
        sv = _sig_from_s16(hb)
        sig = sv.tobytes() if len(sv) else b""
    except Exception as e:
        print(f"      [!] калибровка/сигнатура {rel}: {e}", flush=True)
    return str(path), rows, float(corr), sig, dur


def missing(con, toks):
    have = {r[0] for r in con.execute("SELECT DISTINCT w FROM words")}
    return [t for t in dict.fromkeys(toks) if t not in have]


def _migrate_v2_reset(con, lib):
    """Старые строки (до v2) переиндексируются: words/done для файлов библиотеки,
    ещё не отмеченных в files_v2, очищаются; чужие/пропавшие файлы не трогаем."""
    ver = con.execute("SELECT v FROM meta WHERE k='index_version'").fetchone()
    if ver and ver[0] == str(INDEX_VERSION):
        return
    done = {r[0] for r in con.execute("SELECT file FROM done")}
    v2 = {r[0] for r in con.execute("SELECT file FROM files_v2")}
    stale = [f for f in done if f in lib and f not in v2]
    for f in stale:
        con.execute("DELETE FROM words WHERE file=?", (f,))
        con.execute("DELETE FROM done WHERE file=?", (f,))
        con.execute("DELETE FROM file_meta WHERE file=?", (f,))
    con.commit()
    if stale:
        print(f"[i] миграция индекса v{INDEX_VERSION}: переиндексирую {len(stale)} файл(ов)",
              flush=True)


def listen(con, need=None, limit=None):
    lib_paths = videos()
    lib = {str(v) for v in lib_paths}
    _migrate_v2_reset(con, lib)
    done = {r[0] for r in con.execute("SELECT file FROM done")}
    done_local = set()
    for df in done:
        try:
            done_local.add(_resolve_src(df).resolve())
        except OSError:
            pass
    pool = []
    for v in lib_paths:
        try:
            if v.resolve() in done_local:
                continue
        except OSError:
            pass
        if str(v) not in done:
            pool.append(v)
    pool.sort(key=lambda v: (v.stat().st_size, str(v)))
    if limit: pool = pool[:limit]
    if not pool:
        print("[i] новых файлов нет"); return
    print(f"[i] слушаю до {len(pool)} файлов, воркеров {WORKERS}", flush=True)
    t0 = time.time()
    ex = ProcessPoolExecutor(WORKERS, initializer=init_worker)
    ok_all = True
    try:
        for i in range(0, len(pool), BATCH):
            for path, rows, corr, sig, dur in ex.map(grab, pool[i:i + BATCH]):
                if rows is None:
                    # сбой декодирования/пропавший файл: не закрепляем в done,
                    # чтобы файл можно было переиндексировать после починки
                    ok_all = False
                    print(f"  [!] не проиндексирован: {_rel_path(path)}", flush=True)
                    continue
                con.execute("DELETE FROM words WHERE file=?", (path,))
                con.executemany("INSERT INTO words VALUES (?,?,?,?,?)", rows)
                con.execute("INSERT OR REPLACE INTO done VALUES (?,?)", (path, len(rows)))
                con.execute("INSERT OR REPLACE INTO file_meta(file, seek_corr, sig, dur, updated) "
                            "VALUES (?,?,?,?,?)", (path, corr, sqlite3.Binary(sig), dur, time.time()))
                con.execute("INSERT OR REPLACE INTO files_v2 VALUES (?,?,?)",
                            (path, INDEX_VERSION, time.time()))
                con.commit()
                print(f"  [+] {_rel_path(path)} | слов {len(rows)} | "
                      f"seek_corr {corr*1000:+.1f} мс | {time.time()-t0:.0f}s", flush=True)
            if need and not missing(con, need):
                print("[i] все слова найдены — дальше не слушаю", flush=True)
                ok_all = False
                break
    except KeyboardInterrupt:
        print("\n[!] Ctrl+C: готовое сохранено в voice.db")
        ok_all = False
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    if ok_all:
        lib_now = {str(v) for v in videos()}
        v2 = {r[0] for r in con.execute("SELECT file FROM files_v2 WHERE version=?",
                                        (INDEX_VERSION,))}
        done_now = {r[0] for r in con.execute("SELECT file FROM done")}
        if lib_now <= v2 and lib_now <= done_now:
            con.execute("INSERT OR REPLACE INTO meta VALUES ('index_version', ?)",
                        (str(INDEX_VERSION),))
            con.commit()


def _load_corr_sig(con):
    """Подтягивает кэши коррекции/сигнатур из БД в память (для матчинга и декода)."""
    for f, corr, sig in con.execute("SELECT file, seek_corr, sig FROM file_meta"):
        _SEEK_CORR[f] = float(corr or 0.0)
        if sig:
            try:
                _SIG_DB[f] = np.frombuffer(sig, np.float32).copy()
            except Exception:
                pass


def _corr_slow(path):
    """Ленивая калибровка (если файла нет в file_meta). Кэшируется в памяти."""
    if path in _SEEK_CORR:
        return _SEEK_CORR[path]
    local = _resolve_src(path)
    cmd = ["ffmpeg", "-v", "error", "-t", "2.6", "-i", str(local), "-vn",
           "-ac", "1", "-ar", "16000", "-f", "s16le", "-"]
    r = sh_bytes(cmd)
    corr = 0.0
    try:
        if r.returncode == 0 and r.stdout:
            corr = _corr_from_head(local, r.stdout)
    except Exception:
        corr = 0.0
    _SEEK_CORR[path] = corr
    return corr


def _sig_for(con, path):
    if path in _SIG_CACHE:
        return _SIG_CACHE[path]
    sig = _SIG_DB.get(path)
    if sig is None or len(sig) == 0:
        try:
            sv = _sig_from_file(path)
        except Exception:
            sv = np.zeros(0, np.float32)
        if len(sv):
            try:
                con.execute("INSERT OR REPLACE INTO file_meta(file, seek_corr, sig, dur, updated) "
                            "VALUES (?,?,?,?,?)",
                            (path, _corr_slow(path), sqlite3.Binary(sv.tobytes()), 0.0, time.time()))
                con.commit()
            except Exception:
                pass
            _SIG_DB[path] = sv
    _SIG_CACHE[path] = sig
    return sig


# ─── ключи used / скоринг / матчинг ─────────────────────────────────────

def _k(f, a, b):
    """Целочисленный ключ сегмента (сэмпловая точность 48 кГц), без коллизий round(…,2)."""
    return (f, int(round(a * SR)), int(round(b * SR)))


def _overlaps(used, f, a, b):
    """Пересекается ли [a, b] файла f с уже занятым сегментом (в т.ч. словом
    внутри выбранной фразы: ключ фразы — это весь её интервал)."""
    if not used:
        return False
    ka, kb = int(round(a * SR)), int(round(b * SR))
    for uf, ua, ub in used:
        if uf == f and ua < kb and ub > ka:
            return True
    return False


def _cont_bonus(con, ctx, f):
    """Бонус за непрерывность: тот же файл и/или похожий тембр (кэш сигнатур)."""
    if not ctx:
        return 0.0
    bonus = 0.0
    lf = ctx.get("last_file")
    if lf and f == lf:
        bonus += 0.9
    if USE_TIMBRE and lf and f != lf:
        ls = ctx.get("last_sig")
        s = _sig_for(con, f)
        if ls is not None and s is not None and len(ls) == len(s) and len(s) > 0:
            cos = float(np.dot(ls, s))
            # косинус лог-спектров разных голосов обычно < 0.96; шкала 0.96..1.0
            sim = min(1.0, max(0.0, (cos - 0.96) / 0.04))
            if sim > 0:
                bonus += 1.2 * sim
    return bonus


def _ctx_set(con, ctx, segs):
    """Обновляет контекст по выбранному элементу (главный файл — самый длинный кусок)."""
    if not ctx:
        return
    if not segs:
        return
    f = max(segs, key=lambda s: s[2] - s[1])[0]
    ctx["last_file"] = f
    ctx["last_sig"] = _sig_for(con, f) if USE_TIMBRE else None


def find_phrase(con, ph, used, ctx=None, rng=None):
    rng = rng or random
    ws = ph.split()
    if len(ws) < 2:
        return None
    rows = con.execute(
        "SELECT file,a,b FROM words WHERE w=? ORDER BY conf DESC, file, a, b LIMIT 80",
        (ws[0],)).fetchall()
    cands, seen = [], set()
    for f, a, _ in rows:
        seq = con.execute(
            "SELECT w,a,b,conf FROM words WHERE file=? AND a BETWEEN ? AND ? ORDER BY a, b",
            (f, a - 0.01, a + 9)).fetchall()
        for i in range(len(seq) - len(ws) + 1):
            chunk = seq[i:i + len(ws)]
            if [c[0] for c in chunk] != ws:
                continue
            gaps = [chunk[j + 1][1] - chunk[j][2] for j in range(len(ws) - 1)]
            if any(g > PHRASE_MAX_GAP for g in gaps):
                continue
            fa, fb = chunk[0][1], chunk[-1][2]
            key = _k(f, fa, fb)
            if key in used or key in seen:
                continue
            seen.add(key)
            mean_conf = sum(c[3] for c in chunk) / len(chunk)
            maxgap = max(gaps) if gaps else 0.0
            cands.append((f, fa, fb, mean_conf, maxgap, key))
    if not cands:
        return None
    cands.sort(key=lambda c: (c[0], round(c[1], 3), round(c[2], 3), c[5][1], c[5][2]))
    best = None
    for f, fa, fb, mc, mg, key in cands:
        score = (4.0 * mc + _cont_bonus(con, ctx, f)
                 - 0.8 * max(0.0, mg - 0.25) + 0.15 * rng.random())
        if best is None or score > best[0]:
            best = (score, f, fa, fb, key)
    return best


def pick_word(con, w, used, ctx=None, rng=None):
    rng = rng or random
    rows = con.execute(
        "SELECT file,a,b,conf FROM words WHERE w=? ORDER BY conf DESC, file, a, b LIMIT 60",
        (w,)).fetchall()
    if not rows:
        return None
    free_rows = [r for r in rows if not _overlaps(used, r[0], r[1], r[2])]
    rows = free_rows or rows          # все вхождения заняты — короткое слово можно повторить
    cands = [(f, a, b, c, _k(f, a, b)) for f, a, b, c in rows]
    cands.sort(key=lambda r: (r[0], r[4][1], r[4][2]))
    best = None
    for f, a, b, c, key in cands:
        dur = b - a
        score = 4.0 * c + _cont_bonus(con, ctx, f) + 0.15 * rng.random()
        if dur < 0.12:
            score -= 0.4 * (0.12 - dur) / 0.12
        elif dur > 2.0:
            score -= 0.2
        if key in used:
            score -= 3.0
        else:
            score += 1.5
        if best is None or score > best[0]:
            best = (score, f, a, b, c, key)
    _, f, a, b, c, key = best
    used.add(key)
    return f, a, b, c


def _refine_word_cut(f, a, b, t_est, mode, margin_s=0.010):
    """Снап внутренней границы среза к энергетической впадине + zero-crossing.
    Возвращает абсолютное время границы (cut_end для mode='end', cut_start для 'start')."""
    ck = (f, int(round(a * 1000)), int(round(b * 1000)), int(round(t_est * 1000)), mode)
    if ck in _PIECE_CUT_CACHE:
        return _PIECE_CUT_CACHE[ck]
    dur = b - a
    lo_lim, hi_lim = a + 0.05, b - 0.05
    if hi_lim <= lo_lim:
        return t_est
    t_est = min(max(t_est, lo_lim), hi_lim)
    try:
        x = decode_audio(f, a, b)
    except Exception:
        x = np.zeros(0, np.float32)
    if len(x) < int(SR * 0.12):
        _PIECE_CUT_CACHE[ck] = t_est
        return t_est
    win = max(1, int(SR * 0.016)); hop = max(1, int(SR * 0.004))
    x64 = x.astype(np.float64)
    x64 = x64 - x64.mean()
    d = np.diff(x64, prepend=x64[0])
    e = x64 * x64 + (2.5 * d) ** 2
    csum = np.concatenate([[0.0], np.cumsum(e)])
    centers = np.arange(0, len(x64), hop)
    lo = np.maximum(0, centers - win // 2); hi = np.minimum(len(x64), lo + win)
    env = np.sqrt((csum[hi] - csum[lo]) / np.maximum(1, hi - lo) + 1e-14)
    t_rel = centers / SR + a
    half = max(0.035, 0.20 * dur)
    m = (t_rel >= t_est - half) & (t_rel <= t_est + half)
    if not m.any():
        _PIECE_CUT_CACHE[ck] = t_est
        return t_est
    idxs = np.where(m)[0]
    emin = float(env[idxs].min()); emed = float(np.median(env)) + 1e-12
    if emin < 0.65 * emed:
        # минимум огибающей, ближайший к оценке при почти равных минимумах
        cand = idxs[env[idxs] <= emin * 1.35 + 1e-12]
        best = cand[np.argmin(np.abs(t_rel[cand] - t_est))]
        t_cut = float(t_rel[best])
    else:
        t_cut = t_est
    # zero-crossing: ищем ближайшее пересечение нуля в пределах ±6 мс
    i0 = int((t_cut - a) * SR)
    zr = 6 * SR // 1000
    l = max(1, i0 - zr); r = min(len(x) - 1, i0 + zr)
    if r > l:
        seg = x[l:r + 1]
        zc = np.where((seg[:-1] <= 0) & (seg[1:] > 0) | (seg[:-1] >= 0) & (seg[1:] < 0))[0]
        if len(zc):
            zs = l + zc
            j = zs[np.argmin(np.abs(zs - i0))]
            t_cut = a + j / SR
    t_cut = min(max(t_cut, lo_lim), hi_lim)
    _PIECE_CUT_CACHE[ck] = t_cut
    return t_cut


def find_stem(con, word, used, ctx=None, rng=None, allow_truncated=False):
    """Морфологический матч без подмены целым чужим словом.
    * word — префикс w (цель короче): срез хвоста w по доле + энергетический снап;
    * w — префикс word (Vosk потерял окончание): НЕ берём w целиком, чтобы
      не терять окончание вслух — оставляем слову шанс собрать хвост через splice;
      целиком допустимо только как fallback при allow_truncated=True и |Δ|<=1;
    * одинаковая длина / |Δ|<=1 с другим окончанием: берём w ЦЕЛИКОМ (Vosk часто
      слышит ту же словоформу иначе: «создание» вместо «создаются»); срез по
      доле букв здесь режет живой звук и превращает слово в обрубок.
    """
    if not USE_STEM or len(word) < 4:
        return None
    rng = rng or random
    seen, cands = set(), []
    for cut in range(len(word) - 1, 3, -1):  # основа не короче 4 букв (как в v3)
        stem = word[:cut]
        rows = con.execute(
            "SELECT w,file,a,b,conf FROM words WHERE w LIKE ? AND w != ? "
            "ORDER BY conf DESC, file, a, b LIMIT 40",
            (stem + "%", word)).fetchall()
        for w, f, a, b, c in rows[:12]:
            key = _k(f, a, b)
            if key in seen:
                continue
            seen.add(key)
            dur = b - a
            if dur < 0.10:
                continue
            if w.startswith(word) and USE_SLICE:
                if key in used:
                    continue
                ratio = len(word) / len(w)
                t_est = a + dur * ratio
                cands.append({"w": w, "f": f, "a": a, "b": b, "conf": c,
                              "mode": "prefix", "t": t_est, "pen": 0.35})
            elif word.startswith(w):
                # источник короче цели: целиком = обрезанное окончание.
                # В обычном проходе пропускаем (пусть splice добавит хвост).
                if allow_truncated and len(w) >= 4 and len(word) - len(w) <= 1:
                    if key in used:
                        continue
                    cands.append({"w": w, "f": f, "a": a, "b": b, "conf": c,
                                  "mode": "whole", "pen": 0.80})
            elif abs(len(w) - len(word)) <= 1:
                if key in used:
                    continue
                cands.append({"w": w, "f": f, "a": a, "b": b, "conf": c,
                              "mode": "whole", "pen": 0.55})
        if len(cands) >= 16:
            break
    if not cands:
        return None
    cands.sort(key=lambda d: (d["f"], int(round(d["a"] * 1000)), int(round(d["b"] * 1000)),
                              d["mode"], d["w"]))
    scored = []
    for d in cands:
        s = 4.0 * d["conf"] + _cont_bonus(con, ctx, d["f"]) - d["pen"] + 0.15 * rng.random()
        scored.append((s, d))
    scored.sort(key=lambda x: -x[0])
    for s, d in scored[:6]:
        if d["mode"] == "whole":
            key = _k(d["f"], d["a"], d["b"])
            if key in used:
                continue
            used.add(key)
            return d["f"], d["a"], d["b"], f"stem({d['w']})"
        t_cut = _refine_word_cut(d["f"], d["a"], d["b"], d["t"], "end")
        pa, pb = d["a"], t_cut
        if pb - pa < 0.06:
            continue
        key = _k(d["f"], pa, pb)
        if key in used:
            continue
        used.add(key)
        return d["f"], pa, pb, f"slice({d['w']}->{word})"
    return None


def _piece_lookup(con, piece):
    if piece not in _PIECE_CACHE:
        _PIECE_CACHE[piece] = con.execute(
            "SELECT w,file,a,b,conf FROM words WHERE w LIKE ? AND length(w) > ? "
            "ORDER BY conf DESC, file, a, b LIMIT 80",
            ("%" + piece + "%", len(piece))).fetchall()
    return _PIECE_CACHE[piece]


def _refine_piece_times(f, a, b, idx, plen, wlen):
    """Оценка границ вхождения букв piece в слово w + энергетический снап.
    Возвращает (pa, pb, pos) либо None."""
    dur = b - a
    t0 = a + dur * idx / wlen
    t1 = a + dur * (idx + plen) / wlen
    is_pref = (idx == 0)
    is_suf = (idx + plen == wlen)
    if is_pref and is_suf:
        return None
    if is_pref:
        pb = _refine_word_cut(f, a, b, t1, "end")
        pa = a
        pos = 0
    elif is_suf:
        pa = _refine_word_cut(f, a, b, t0, "start")
        pb = b
        pos = 1
    else:
        pa = _refine_word_cut(f, a, b, t0, "start")
        pb = _refine_word_cut(f, a, b, t1, "end")
        pos = 2
    if pb - pa < SPLICE_MIN_DUR:
        return None
    return pa, pb, pos


def find_piece(con, piece, used, ctx=None, rng=None, prefer_file=None, allow_middle=False):
    """Ищет кусок piece: сначала точное слово, затем начало/конец слова с
    энергетическим снапом границ. used не мутирует; возвращает
    (f, pa, pb, key, reused, score, pos) либо None, где pos:
    0 — точное слово, 1 — начало слова, 2 — конец слова, 3 — середина слова.
    Куски из СЕРЕДИНЫ чужого слова запрещены (allow_middle=False): именно они
    в составе сборки давали «франкенштейн»-слова из случайных слогов
    («наши» из 3 кусков, «удобные» из 4, «дела» из «найдете»+«стрела»).
    allow_middle=True — только для одиночного вхождения слова внутрь чужого
    («дела» в «сделать»): один непрерывный кусок, а не склейка. Повтор уже
    использованного чистого куска допускается со штрафом (как повтор целого
    слова). prefer_file — бонус за тот же файл."""
    if not piece or len(piece) < SPLICE_MIN_LEN:
        return None
    rng = rng or random
    rows = con.execute(
        "SELECT file,a,b,conf FROM words WHERE w=? ORDER BY conf DESC, file, a, b LIMIT 40",
        (piece,)).fetchall()
    exact = [(f, a, b, c, _k(f, a, b)) for f, a, b, c in rows]
    exact.sort(key=lambda r: (r[0], r[4][1], r[4][2]))
    best = None
    for f, a, b, c, key in exact:
        s = 4.0 * c + _cont_bonus(con, ctx, f) + 0.15 * rng.random()
        reused = key in used
        s += (-3.0 if reused else 2.0)
        if prefer_file and f == prefer_file:
            s += 1.8
        if best is None or s > best[0]:
            best = (s, (f, a, b, key, reused, s, 0))
    # вхождения в более длинные слова
    subs = []
    seen = set()
    for w, f, a, b, c in _piece_lookup(con, piece):
        idx = w.find(piece)
        while idx >= 0:
            if not (idx == 0 and idx + len(piece) == len(w)):
                pos_guess = 0 if idx == 0 else (1 if idx + len(piece) == len(w) else 2)
                base = 4.0 * c + _cont_bonus(con, ctx, f) - 0.3 - 0.15 * pos_guess
                if prefer_file and f == prefer_file:
                    base += 1.8
                subs.append((base, f, a, b, idx, w, c, pos_guess))
            idx = w.find(piece, idx + 1)
    # начало/конец слова — раньше середины; середина только при allow_middle
    subs.sort(key=lambda t: (t[7] == 2, -t[0], t[1], int(round(t[2] * 1000)),
                             int(round(t[3] * 1000)), t[4]))
    reused_best = None
    for base, f, a, b, idx, w, c, pos_guess in subs:
        if pos_guess == 2 and not allow_middle:
            continue
        sk = (f, int(round(a * 1000)), int(round(b * 1000)), idx, len(piece))
        if sk in seen:
            continue
        seen.add(sk)
        rt = _refine_piece_times(f, a, b, idx, len(piece), len(w))
        if rt is None:
            continue
        pa, pb, pos = rt
        if pos == 2 and not allow_middle:   # 0 префикс, 1 суффикс, 2 середина
            continue
        if pb - pa < SPLICE_MIN_DUR:
            continue
        key = _k(f, pa, pb)
        s = base + 0.15 * rng.random()
        if key in used:
            sc = s - 3.0
            cand = (sc, (f, pa, pb, key, True, sc, pos + 1))
            if reused_best is None or sc > reused_best[0]:
                reused_best = cand
            continue
        cand = (s, (f, pa, pb, key, False, s, pos + 1))
        if best is None or s > best[0]:
            best = cand
    if best is None:
        best = reused_best
    return best[1] if best else None


def _splice_build(con, word, used, ctx, rng, depth=0, prefer_file=None):
    if not word:
        return []
    if depth >= SPLICE_MAX_PIECES:
        return None
    for cut in range(len(word), SPLICE_MIN_LEN - 1, -1):
        prefix = word[:cut]
        # середину чужого слова разрешаем только как ОДИН цельный кусок
        # (целевое слово целиком входит в слово из БД), не в сборке
        single = (cut == len(word) and depth == 0)
        piece = find_piece(con, prefix, used, ctx, rng, prefer_file=prefer_file,
                           allow_middle=single)
        if not piece:
            continue
        f, pa, pb, key, reused, score, pos = piece
        if prefer_file and f != prefer_file:
            # строгий режим «одного файла»: кусок из чужого файла не берём
            continue
        rest = word[cut:]
        if not rest:
            # целое слово (один кусок) не должно быть вырезано из середины
            # чужого слова, если это не одиночное вхождение (single)
            if pos == 3 and not single:
                continue
            used.add(key)
            return [piece]
        snap = set(used)
        used.add(key)
        rest_pieces = _splice_build(con, rest, used, ctx, rng, depth + 1,
                                    prefer_file=prefer_file)
        if rest_pieces:
            return [piece] + rest_pieces
        used.clear(); used.update(snap)
    return None


def splice_word(con, word, used, ctx=None, rng=None):
    """Сборка слова из кусков: только целые слова, начала и концы слов
    (середина чужого слова запрещена), 2–3 буквы на кусок, не больше
    SPLICE_MAX_PIECES кусков. Чтобы не смешивать голоса, пробуем собрать
    всё из одного файла (prefer_file) и выбираем вариант с наименьшим числом
    файлов, затем кусков; детерминированно."""
    if not USE_SPLICE or len(word) < SPLICE_MIN_LEN * 2:
        return None
    rng = rng or random
    base = set(used)
    pf_list = [None]
    seen_f = set()
    for cut in range(len(word) - 1, SPLICE_MIN_LEN - 1, -1):
        rows = con.execute("SELECT DISTINCT file FROM words WHERE w=? ORDER BY file",
                           (word[:cut],)).fetchall()
        for (f,) in rows:
            if f not in seen_f:
                seen_f.add(f); pf_list.append(f)
    pf_list = pf_list[:9]
    best, best_rank = None, None
    for order, pf in enumerate(pf_list):
        trial = set(base)
        pieces = _splice_build(con, word, trial, ctx, rng, 0, prefer_file=pf)
        if not pieces:
            continue
        nfiles = len({p[0] for p in pieces})
        rank = (nfiles, len(pieces), order)
        if best_rank is None or rank < best_rank:
            best_rank, best = rank, pieces
    if best:
        for p in best:
            used.add(p[3])
        return best
    return None


def find_single(con, word, used, ctx=None, rng=None):
    r = pick_word(con, word, used, ctx, rng)
    if r:
        f, a, b, c = r
        return [(f, a, b)], "word"
    if USE_STEM:
        r = find_stem(con, word, used, ctx, rng)
        if r:
            f, a, b, kind = r
            return [(f, a, b)], kind
    if USE_SPLICE:
        pieces = splice_word(con, word, used, ctx, rng)
        if pieces:
            segs = [(p[0], p[1], p[2]) for p in pieces]
            # помечаем used ключами финальных сегментов (уже добавлены внутри)
            return segs, f"splice×{len(segs)}"
    if USE_STEM:
        # последний шанс: Vosk потерял 1 букву окончания — берём слово целиком
        r = find_stem(con, word, used, ctx, rng, allow_truncated=True)
        if r:
            f, a, b, kind = r
            return [(f, a, b)], kind
    return None, None


# ─── звук: decode / VAD-trim / K-нормализация / кроссфейд ───────────────

def decode_audio(src, a, b, sr=SR):
    """ffmpeg → numpy float32 mono [a, b] с поправкой seek-сдвига файла.
    Длина и ошибки проверяются; при сбое — пустой массив и предупреждение."""
    if b <= a:
        return np.zeros(0, np.float32)
    corr = _SEEK_CORR.get(src)
    if corr is None:
        corr = _corr_slow(src)
    a2 = max(0.0, a + corr)
    dur = b - a
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{a2:.6f}", "-t", f"{dur:.6f}",
           "-i", str(_resolve_src(src)), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    r = sh_bytes(cmd)
    if r.returncode != 0 or not r.stdout:
        warn(f"decode_audio: ffmpeg rc={r.returncode} для {Path(src).name} [{a:.3f},{b:.3f}]")
        return np.zeros(0, np.float32)
    x = np.frombuffer(r.stdout, dtype=np.float32).copy()
    exp = dur * sr
    if abs(len(x) - exp) > 0.05 * sr + 8:
        warn(f"decode_audio: длина {len(x)} != {exp:.0f} для {Path(src).name} [{a:.3f},{b:.3f}]")
    return x


def _get_vad():
    global _VAD_SESS, _VAD_FAILED
    if _VAD_FAILED or not USE_VAD:
        return None
    if _VAD_SESS is None:
        try:
            if not VAD_MODEL.exists():
                raise FileNotFoundError(str(VAD_MODEL))
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = 1
            so.inter_op_num_threads = 1
            _VAD_SESS = ort.InferenceSession(str(VAD_MODEL), sess_options=so,
                                             providers=["CPUExecutionProvider"])
        except Exception as e:
            _VAD_FAILED = True
            warn(f"Silero VAD недоступен ({e}); фолбэк на энергетический трим")
            return None
    return _VAD_SESS


def _vad_probs(x, sr=SR):
    """Вероятности речи Silero VAD (кадр 512 сэмплов @16 кГц = 32 мс).
    Точечно: только для выбранного сегмента; модель одна на процесс."""
    sess = _get_vad()
    if sess is None:
        return None
    try:
        if sr != 16000:
            from scipy.signal import resample_poly
            g = np.gcd(16000, sr)
            x16 = resample_poly(x.astype(np.float32), 16000 // g, sr // g).astype(np.float32)
        else:
            x16 = x.astype(np.float32)
        if len(x16) < 512:
            return None
        st = np.zeros((2, 1, 128), np.float32)
        ctx = np.zeros((1, 64), np.float32)
        probs = []
        sr_arr = np.array(16000, np.int64)
        for i in range(0, len(x16) - 512 + 1, 512):
            chunk = x16[i:i + 512][None, :]
            inp = np.concatenate([ctx, chunk], axis=1)
            p, st = sess.run(None, {"input": inp, "state": st, "sr": sr_arr})
            probs.append(float(p[0, 0]))
            ctx = inp[:, -64:]
        return np.array(probs, np.float32)
    except Exception as e:
        global _VAD_FAILED
        _VAD_FAILED = True
        warn(f"Silero VAD сбой ({e}); фолбэк на энергетический трим")
        return None


def _frame_env(x, sr=SR, win_s=0.010, hop_s=0.005):
    """RMS + ВЧ-огибающая (первая разность ×2.5) — сохраняет фрикативы."""
    win = max(1, int(win_s * sr)); hop = max(1, int(hop_s * sr))
    if len(x) < win:
        x = np.pad(x, (0, win - len(x)))
    x64 = x.astype(np.float64)
    d = np.diff(x64, prepend=x64[0])
    c2 = np.concatenate([[0.0], np.cumsum(x64 * x64)])
    ch = np.concatenate([[0.0], np.cumsum(d * d)])
    centers = np.arange(0, len(x), hop)
    lo = np.maximum(0, centers - win // 2)
    hi = np.minimum(len(x), lo + win)
    rms = np.sqrt((c2[hi] - c2[lo]) / np.maximum(1, hi - lo) + 1e-14)
    hrms = np.sqrt((ch[hi] - ch[lo]) / np.maximum(1, hi - lo) + 1e-14)
    score = np.sqrt(rms * rms + (2.5 * hrms) ** 2)
    return centers, rms, score, hop


def trim_bounds(x, sr=SR, margin=TRIM_MARGIN):
    """Границы реальной речи [first, last) в сэмплах.
    VAD (если доступен) отсекает музыку/тишину по краям, но допускает окно
    вокруг найденной речи, чтобы не срезать фрикативы; энергетическая
    огибающая с ВЧ-компонентой добирает края. Без VAD — чисто энергетический
    фолбэк (абсолютный пол + доля от опорного уровня, не от медианы)."""
    L = len(x)
    if L < int(sr * 0.06):
        return 0, L
    xc = x - float(np.mean(x))
    centers, rms, score, hop = _frame_env(xc, sr)
    peak = float(score.max())
    if peak < 1e-5:
        return 0, L
    sel = score > 0.30 * peak
    ref = float(np.median(score[sel])) if sel.any() else peak
    thr = max(0.0025, 0.05 * ref)
    active = score > thr
    allowed = np.ones(len(centers), bool)
    probs = _vad_probs(xc, sr)
    if probs is not None and len(probs):
        sp = probs > 0.5
        if sp.any():
            lo_i = int(np.argmax(sp)); hi_i = len(sp) - 1 - int(np.argmax(sp[::-1]))
            # запас 4 кадра (128 мс) на фрикативные/взрывные на краях слова
            lo_t = max(0.0, (max(0, lo_i - 4) * 512) / 16000.0 - 0.02)
            hi_t = ((min(len(sp), hi_i + 5)) * 512) / 16000.0 + 0.02
            tf = centers / float(sr)
            allowed = (tf >= lo_t) & (tf <= hi_t)
    cand = active & allowed
    if not cand.any():
        cand = active
    if not cand.any():
        return 0, L
    fi = int(np.argmax(cand)); li = len(cand) - 1 - int(np.argmax(cand[::-1]))
    pad = int(margin * sr)
    first_s = max(0, int(centers[fi]) - hop - pad)
    last_s = min(L, int(centers[li]) + hop + pad)
    return first_s, last_s


def energy_trim(x, sr=SR, margin=TRIM_MARGIN):
    """Обрезает тишину/музыку по краям, сохраняя тихие фрикативы и не трогая
    внутренние паузы фразы. Возвращает срез x[a:b]."""
    a, b = trim_bounds(x, sr, margin)
    if b - a < 1:
        return x
    return x[a:b]


def k_loudness(x, sr=SR):
    """K-взвешенная громкость элемента (BS.1770-фильтры, без гейтинга —
    устойчиво на коротких словах). Возвращает LUFS-подобную величину."""
    if len(x) < 64:
        return -70.0
    try:
        from scipy.signal import lfilter
        x64 = x.astype(np.float64)
        # ITU-R BS.1770 K-weighting для 48 кГц
        b1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]
        a1 = [1.0, -1.69065929318241, 0.73248077421585]
        b2 = [1.0, -2.0, 1.0]
        a2 = [1.0, -1.99004745483398, 0.99007225036621]
        y = lfilter(b1, a1, x64)
        y = lfilter(b2, a2, y)
        ms = float(np.mean(y * y)) + 1e-12
        return -0.691 + 10.0 * np.log10(ms)
    except Exception:
        r = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-12)
        return 20.0 * np.log10(r) - 0.7


def loudness_normalize(x, target=ITEM_TARGET_LUFS, peak_cap=ITEM_PEAK_CAP):
    """Выравнивает элементы по K-взвешенной громкости; усиление ограничено
    потолком пика (без np.clip / hard clip)."""
    if len(x) < 100:
        return x.astype(np.float32)
    L = k_loudness(x)
    if L < -69.0:
        return x.astype(np.float32)
    gain = 10.0 ** ((target - L) / 20.0)
    gain = min(gain, 10.0 ** (12.0 / 20.0))          # не более +12 дБ
    peak = float(np.max(np.abs(x))) + 1e-12
    gain = min(gain, peak_cap / peak)
    return (x * gain).astype(np.float32)


def fade_edges(x, sr=SR, d=FADE_S):
    """Косинусные фейды к нулю только на внешних границах элемента."""
    n = min(int(d * sr), len(x) // 3)
    if n <= 0:
        return x
    y = x.copy()
    t = np.arange(n, dtype=np.float32) / max(1, n)
    fi = (0.5 - 0.5 * np.cos(np.pi * t)).astype(np.float32)
    y[:n] *= fi
    y[-n:] *= fi[::-1]
    return y


def concat_xfade(parts, xfade_s=XFADE_S, sr=SR):
    """Equal-power кроссфейд на внутренних стыках splice. Возвращает (y, bounds),
    где bounds — n+1 границ кусков в сэмплах итогового сигнала (середина кроссфейда)."""
    n = len(parts)
    if n == 1:
        return parts[0].astype(np.float32), [0, len(parts[0])]
    L = min(int(xfade_s * sr), min(len(p) for p in parts) // 4)
    if L < 8:
        y = np.concatenate(parts).astype(np.float32)
        b, acc = [0], 0
        for p in parts[:-1]:
            acc += len(p); b.append(acc)
        b.append(len(y))
        return y, b
    t = (np.arange(L, dtype=np.float64) + 0.5) / L
    fo = np.cos(0.5 * np.pi * t); fi = np.sin(0.5 * np.pi * t)
    out = parts[0].astype(np.float64).copy()
    starts = [0]
    for p in parts[1:]:
        p64 = p.astype(np.float64)
        start_k = len(out) - L
        tail = out[-L:] * fo + p64[:L] * fi
        out = np.concatenate([out[:-L], tail, p64[L:]])
        starts.append(start_k)
    bounds = [0] + [starts[k] + L // 2 for k in range(1, n)] + [len(out)]
    return out.astype(np.float32), bounds


def process_audio_item(segs, kind):
    """Готовит звук элемента: decode → DC-removal → VAD/energy trim →
    K-нормализация → (splice: equal-power кроссфейд) → внешние фейды.
    Возвращает (y, bounds, parts) или (None, None, None)."""
    parts = []
    for f, a, b in segs:
        x = decode_audio(f, a, b)
        if len(x) < int(SR * 0.02):
            return None, None, None
        x = x - np.float32(np.mean(x))
        x = energy_trim(x)
        if len(x) < SR * MIN_CLIP_S:
            return None, None, None
        x = loudness_normalize(x)
        parts.append(x.astype(np.float32))
    if len(parts) == 1:
        y = fade_edges(parts[0])
        return y, [0, len(y)], parts
    y, bounds = concat_xfade(parts)
    y = fade_edges(y)
    return y, bounds, parts


# ─── видео (немое, ровно N кадров) ──────────────────────────────────────

def render_video_item(idx, seg, frames, od):
    """Ровно `frames` кадров из сегмента seg без прыжков: точный -ss/-t,
    tpad=clone вместо повторного запуска файла, start_time=0."""
    frames = int(frames)
    if frames <= 0:
        return None
    out = od / f"v{idx:04d}.mp4"
    vf, va, vb = seg
    corr = _SEEK_CORR.get(vf)
    if corr is None:
        corr = _corr_slow(vf)
    vstart = max(0.0, va - corr)            # Vosk-время -> время видеодорожки
    vend = max(vstart + 1.0 / FPS, vb - corr)
    segdur = max(vend - vstart, 1.0 / FPS, 0.02)
    vfilt = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
             f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},setpts=PTS-STARTPTS,"
             f"tpad=stop_mode=clone:stop=-1,trim=end_frame={frames},setpts=PTS-STARTPTS")
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{vstart:.4f}", "-t", f"{segdur:.4f}",
           "-i", str(_resolve_src(vf)), "-an", "-sn", "-dn",
           "-vf", vfilt, "-frames:v", str(frames),
           "-c:v", "libx264", "-preset", ENCODE_PRESET, "-crf", ENCODE_CRF,
           "-pix_fmt", "yuv420p", "-profile:v", "high",
           "-video_track_timescale", "30000",
           "-threads", str(FFMPEG_THREADS), "-filter_threads", str(FFMPEG_THREADS),
           "-map_metadata", "-1", str(out)]
    r = sh(cmd)
    if r.returncode != 0 or not out.exists():
        warn(f"render_video_item {idx}: {r.stderr.strip()[:200]}")
        return None
    return out


# ─── WAV / громкость ────────────────────────────────────────────────────

def save_wav(x, path, sr=SR):
    """16-bit PCM с округлением (без усечения) и защитой от переполнения."""
    y = np.round(np.clip(np.asarray(x, dtype=np.float64), -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(y.tobytes())


def measure_ebur128(path):
    """Измерения ffmpeg ebur128 (integrated LUFS, LRA, true peak dBFS)."""
    r = sh(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-sn", "-dn",
            "-filter_complex", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"])
    txt = r.stderr
    i = txt.rfind("Summary:")
    s = txt[i:] if i >= 0 else txt
    def _f(pat):
        m = re.search(pat, s)
        try:
            return float(m.group(1))
        except Exception:
            return None
    return {"I": _f(r"I:\s+(-?[\d.]+)\s+LUFS"), "LRA": _f(r"LRA:\s+(-?[\d.]+)\s+LU"),
            "TP": _f(r"Peak:\s+(-?[\d.]+)\s+dBFS")}


def _write_pcm_f32(x, path, sr=SR):
    import struct
    data = np.asarray(x, dtype="<f4").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(4); w.setframerate(sr)
        w.writeframes(data)


def master_audio(src_wav, dst_wav, target_i=FINAL_LUFS, limit=FINAL_LIMIT):
    """Финальное выравнивание громкости: линейное усиление до target_i и
    прозрачный lookahead-лимитер (alimiter) с потолком limit; 48 кГц.
    Усиление уточняется итеративно по фактическому ebur128 (≤4 прохода)."""
    if not LOUDNORM:
        r = sh(["ffmpeg", "-v", "error", "-y", "-i", str(src_wav), "-ar", str(SR),
                "-ac", "1", "-c:a", "pcm_f32le", str(dst_wav)])
        if r.returncode != 0:
            raise RuntimeError(f"master_audio fallback: {r.stderr[:200]}")
        return {"gain_db": 0.0, **measure_ebur128(dst_wav)}
    m0 = measure_ebur128(src_wav)
    I0 = m0.get("I")
    gain = 0.0 if I0 is None or I0 < -69.0 else float(target_i - I0)
    last_m = m0
    for _ in range(4):
        af = (f"volume={gain:.2f}dB,"
              f"alimiter=limit={limit:.4f}:level=disabled:attack=5:release=80:latency=1,"
              f"aresample={SR}")
        r = sh(["ffmpeg", "-v", "error", "-y", "-i", str(src_wav), "-af", af,
                "-ar", str(SR), "-ac", "1", "-c:a", "pcm_f32le", str(dst_wav)])
        if r.returncode != 0 or not Path(dst_wav).exists():
            raise RuntimeError(f"master_audio: {r.stderr.strip()[:200]}")
        last_m = measure_ebur128(dst_wav)
        I = last_m.get("I")
        if I is None:
            break
        err = float(target_i - I)
        if abs(err) <= 0.05:
            break
        gain += err
    return {"gain_db": gain, **last_m}


# ─── текст и монтажный лист ─────────────────────────────────────────────

def parse_text(text):
    """Текст -> [(слово, пауза_после_с)]. Пунктуация сохраняется и задаёт паузы."""
    t = str(text).lower().replace("ё", "е")
    out = []
    for m in re.finditer(r"[a-zа-я0-9]+|[^a-zа-я0-9\s]+", t):
        tok = m.group(0)
        if re.fullmatch(r"[a-zа-я0-9]+", tok):
            out.append([tok, ""])
        elif out:
            out[-1][1] += tok
    res = []
    for w, p in out:
        pause = 0.0
        for pat, val in PUNCT_PAUSE:
            if pat in p:
                pause = max(pause, val)
        res.append((w, pause))
    return res


def _fmt_tc(s):
    return f"{int(s // 60):02d}:{s % 60:06.3f}"


def _unique_dir(base, tag=None):
    if tag:
        p = base.parent / f"{base.name}_{tag}"
        if not p.exists():
            return p
    p = base; k = 1
    while p.exists():
        p = base.parent / f"{base.name}_{k}"; k += 1
    return p


def build(con, toks, seed=None, out_dir=None, tag=None):
    """Собирает ролик: монтажный лист (детерминированный при seed) → звук →
    видео-субклипы по кадрам → мастер-громкость → concat copy mux."""
    if toks and isinstance(toks[0], str):
        toks = [(w, 0.0) for w in toks]
    toks = [(w, float(p)) for w, p in toks]
    tokens_words = [w for w, _ in toks]
    seed_val = int(SEED if seed is None else seed)
    rng = random.Random(seed_val)
    _load_corr_sig(con)
    ctx = {"last_file": None, "last_sig": None}
    used = set()
    plan, skip, i = [], [], 0

    while i < len(toks):
        hit = False
        for n in range(min(MAX_PHRASE, len(toks) - i), 1, -1):
            # фраза не перешагивает пунктуационную паузу
            if any(toks[j][1] > 0 for j in range(i, i + n - 1)):
                continue
            ph = " ".join(w for w, _ in toks[i:i + n])
            r = find_phrase(con, ph, used, ctx, rng)
            if r:
                score, f, a, b, key = r
                used.add(key)
                pause = toks[i + n - 1][1]
                if pause <= 0:
                    pause = PHRASE_GAP_S
                plan.append({"text": ph, "tokens": [w for w, _ in toks[i:i + n]],
                             "segs": [(f, a, b)], "kind": "phrase",
                             "pause_after": float(pause), "n": n})
                _ctx_set(con, ctx, [(f, a, b)])
                i += n; hit = True; break
        if hit:
            continue
        w, punct = toks[i]
        segs, kind = find_single(con, w, used, ctx, rng)
        if segs:
            pause = punct if punct > 0 else WORD_GAP_S
            plan.append({"text": w, "tokens": [w], "segs": segs, "kind": kind,
                         "pause_after": float(pause), "n": 1})
            _ctx_set(con, ctx, segs)
        else:
            skip.append(w)
            if punct > 0 and plan:
                plan[-1]["pause_after"] = max(plan[-1]["pause_after"], float(punct))
        i += 1

    print("\n--- МОНТАЖНЫЙ ЛИСТ ---")
    for k, it in enumerate(plan, 1):
        segs = it["segs"]
        if len(segs) == 1:
            f, a, b = segs[0]
            print(f"{k:3d}. [{it['kind']:18}] '{it['text']}' "
                  f"{_fmt_tc(a)}-{_fmt_tc(b)} ({b - a:.2f}s) <- {_base_name(f)[:48]}")
        else:
            print(f"{k:3d}. [{it['kind']:18}] '{it['text']}' сборка из {len(segs)} кусков")
            for f, a, b in segs:
                print(f"        · {_fmt_tc(a)}-{_fmt_tc(b)} ({b-a:.2f}s) <- {_base_name(f)[:55]}")
    if skip:
        print("\n[!] не нашлось совсем:", ", ".join(skip))
    if not plan:
        print("[!] Нечего монтировать.")
        return None
    plan[-1]["pause_after"] = 0.0

    if out_dir is not None:
        od = Path(out_dir)
        if od.exists():
            # не затираем чужой результат: суффикс
            od = _unique_dir(od)
        od.mkdir(parents=True, exist_ok=True)
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        od = _unique_dir(OUT / f"msg_{int(time.time())}", tag)
        od.mkdir(parents=True, exist_ok=True)

    # 1) звук
    print(f"\n[i] Готовлю звук ({len(plan)} фрагм)...", flush=True)
    items = []
    for it in plan:
        y, bounds, parts = process_audio_item(it["segs"], it["kind"])
        if y is None or len(y) < SR * MIN_CLIP_S:
            print(f"  [!] {it['text']}: пустой звук, пропускаю")
            if items:
                items[-1]["pause_after"] = max(items[-1]["pause_after"], it["pause_after"])
            continue
        items.append({"text": it["text"], "tokens": it["tokens"], "kind": it["kind"],
                      "segs": it["segs"], "y": y, "bounds": bounds,
                      "pause_after": float(it["pause_after"])})
    if not items:
        print("[!] ни одного пригодного фрагмента")
        return None
    items[-1]["pause_after"] = 0.0

    # 2) мастер-таймлайн: сэмплы 48 кГц -> кадры накопленным округлением
    cur = 0
    prev_frame = 0
    for n, it in enumerate(items):
        gap_s = 0.0 if n == len(items) - 1 else float(it["pause_after"])
        gap_smp = int(round(gap_s * SR))
        it["gap"] = gap_s
        it["start_sample"] = cur
        it["end_sample"] = cur + len(it["y"])
        cur = cur + len(it["y"]) + gap_smp
        it["timeline_end_sample"] = cur
        it["audio_dur"] = len(it["y"]) / SR
        n_pieces = max(1, len(it["bounds"]) - 1)
        f_end = int(round(cur / SAMPLES_PER_FRAME))
        f_end = max(f_end, prev_frame + n_pieces)
        it["frame_start"] = prev_frame
        it["frame_end"] = f_end
        prev_frame = f_end
    total_frames = prev_frame
    total_samples = cur
    need_samples = total_frames * SAMPLES_PER_FRAME
    if need_samples < total_samples:
        total_frames = int(np.ceil(total_samples / SAMPLES_PER_FRAME))
        items[-1]["frame_end"] = total_frames
        need_samples = total_frames * SAMPLES_PER_FRAME
        items[-1]["timeline_end_sample"] = need_samples   # хвост добит тишиной до кадра
    else:
        items[-1]["frame_end"] = total_frames

    # 3) полный звук с паузами + добивка тишиной до целого кадра
    chunks = []
    for n, it in enumerate(items):
        chunks.append(it["y"])
        if n < len(items) - 1:
            gs = int(round(it["gap"] * SR))
            if gs > 0:
                chunks.append(np.zeros(gs, np.float32))
    full_audio = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    if len(full_audio) < need_samples:
        full_audio = np.concatenate([full_audio, np.zeros(need_samples - len(full_audio), np.float32)])
    elif len(full_audio) > need_samples:
        full_audio = full_audio[:need_samples]

    # 4) видео: один клип на элемент плана (как в v3), а не на каждый кусок
    # splice — иначе слово из 2–3 слогов дробит картинку на 2–3 прыжка подряд.
    # Источник — самый длинный сегмент элемента; звук при этом остаётся
    # полным (все куски splice), внутренние стыки — только в audio joints.
    subclips, joints = [], []
    for n, it in enumerate(items):
        nf = it["frame_end"] - it["frame_start"]
        if nf <= 0:
            continue
        bounds = it["bounds"]
        npieces = len(bounds) - 1
        for k in range(npieces - 1):
            joints.append({"sample": int(it["start_sample"] + bounds[k + 1]),
                           "item": n, "piece": k})
        seg = max(it["segs"], key=lambda s: s[2] - s[1])
        subclips.append({"seg": seg, "frames": int(nf), "item": n, "piece": 0})

    # 5) видео
    print(f"[i] Режу видео ({len(subclips)} клипов, {total_frames} кадров, потоков {RENDER_THREADS}x{FFMPEG_THREADS})...",
          flush=True)
    clips = [None] * len(subclips)
    with ThreadPoolExecutor(RENDER_THREADS) as ex:
        futs = {ex.submit(render_video_item, i, sc["seg"], sc["frames"], od): i
                for i, sc in enumerate(subclips)}
        for fu in as_completed(futs):
            i = futs[fu]
            clips[i] = fu.result()
    for i, c in enumerate(clips):
        if not c:
            print(f"  [~] повтор видео {i}...")
            clips[i] = render_video_item(i, subclips[i]["seg"], subclips[i]["frames"], od)
    bad = [i for i, c in enumerate(clips) if not c]
    if bad:
        raise RuntimeError(f"не отрендерились субклипы: {bad[:10]}")

    # 6) WAV + мастер-громкость
    save_wav(full_audio, od / "audio.wav")
    print("[i] Выравниваю громкость (alimiter, 48 кГц)...", flush=True)
    mm = master_audio(od / "audio.wav", od / "master.wav")

    # 7) финальный mux: concat demuxer + -c:v copy (одно кодирование видео, один -i)
    print(f"[i] Финальный mux ({len(clips)} субклипов, concat copy)...", flush=True)
    list_path = od / "clips.txt"
    with open(list_path, "w", encoding="utf-8") as lf:
        for c in clips:
            lf.write(f"file '{c.name}'\n")
    res = od / "result.mp4"
    total_dur = total_frames / float(FPS)
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "concat", "-safe", "0", "-i", list_path.name,
           "-i", "master.wav",
           "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           "-ar", str(SR), "-ac", "1",
           "-movflags", "+faststart", "-t", f"{total_dur:.6f}", "result.mp4"]
    rr = subprocess.run(cmd, cwd=str(od), capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if rr.returncode != 0 or not res.exists():
        raise RuntimeError(f"финальный mux: {rr.stderr.strip()[:300]}")

    # 8) plan.json (детерминированная часть) и plan.txt
    plan_doc = {
        "version": 4, "seed": seed_val, "text": " ".join(tokens_words),
        "input_tokens": tokens_words,
        "plan_tokens": [w for it in items for w in it["tokens"]],
        "skipped": skip, "fps": FPS, "sr": SR, "samples_per_frame": SAMPLES_PER_FRAME,
        "items": [{
            "text": it["text"], "tokens": it["tokens"], "kind": it["kind"],
            "segs": [{"file": f, "a": round(a, 3), "b": round(b, 3)} for f, a, b in it["segs"]],
            "pause_after": round(float(it["pause_after"]), 4), "gap": round(float(it["gap"]), 4),
            "audio_dur": round(float(it["audio_dur"]), 6),
            "start_sample": int(it["start_sample"]), "end_sample": int(it["end_sample"]),
            "timeline_end_sample": int(it["timeline_end_sample"]),
            "frame_start": int(it["frame_start"]), "frame_end": int(it["frame_end"]),
            "piece_bounds": [int(x) for x in it["bounds"]],
        } for it in items],
        "subclips": [{"item": sc["item"], "piece": sc["piece"], "frames": sc["frames"],
                      "seg": {"file": sc["seg"][0], "a": round(sc["seg"][1], 3),
                              "b": round(sc["seg"][2], 3)}} for sc in subclips],
        "joints": joints,
        "total_frames": int(total_frames), "total_duration": total_frames / float(FPS),
        "total_audio_samples": int(need_samples),
    }
    (od / "plan.json").write_text(json.dumps(plan_doc, ensure_ascii=False, indent=1),
                                  encoding="utf-8")
    with open(od / "plan.txt", "w", encoding="utf-8") as pf:
        for it in items:
            pf.write(f"{it['kind']}\t{it['text']}\t{len(it['segs'])}\n")
            for f, a, b in it["segs"]:
                pf.write(f"  {a:.3f}\t{b:.3f}\t{f}\n")
        if skip:
            pf.write("\nMISSING: " + ", ".join(skip) + "\n")
    print(f"\n[OK] {res}")
    print(f"     клипов {len(items)} | видеовставок {len(subclips)} | длительность {total_frames / FPS:.3f} c "
          f"| кадров {total_frames} | громкость {mm.get('I')} LUFS, TP {mm.get('TP')} dBTP, "
          f"SR {SR}")
    if AUTO_OPEN and res.exists():
        try:
            os.startfile(str(res))
        except Exception:
            pass
    return str(od)


def stats(con):
    nf = con.execute("SELECT COUNT(*) FROM done").fetchone()[0]
    nw = con.execute("SELECT COUNT(*) FROM words").fetchone()[0]
    print(f"[i] прослушано файлов: {nf} | слов в базе: {nw}")
    print("[i] топ-20 слов:")
    for w, c in con.execute(
            "SELECT w, COUNT(*) c FROM words GROUP BY w ORDER BY c DESC LIMIT 20"):
        print(f"   {w:<20} {c}")


# ─── встроенный QC ──────────────────────────────────────────────────────

def _ffprobe_json(path, extra):
    r = sh(["ffprobe", "-v", "error", "-of", "json"] + extra + [str(path)])
    try:
        return json.loads(r.stdout or "{}")
    except Exception:
        return {}


def _probe_media(path):
    j = _ffprobe_json(path, [
        "-show_entries",
        "format=duration,start_time,size,bit_rate:stream=index,codec_type,codec_name,width,height,"
        "r_frame_rate,avg_frame_rate,time_base,start_time,duration,nb_frames,sample_rate,channels,"
        "profile,level,pix_fmt,bit_rate"])
    return j


def _decode_float_native(path):
    r = sh_bytes(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-f", "f32le", "-"])
    if r.returncode != 0 or not r.stdout:
        return np.zeros(0, np.float32)
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def _read_wav_float(path):
    try:
        with wave.open(str(path), "rb") as w:
            sw = w.getsampwidth(); sr = w.getframerate(); n = w.getnframes(); ch = w.getnchannels()
            raw = w.readframes(n)
        if sw == 2:
            x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
        elif sw == 4:
            x = np.frombuffer(raw, "<f4").astype(np.float32).copy()
        elif sw == 1:
            x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            x = np.zeros(0, np.float32)
        if ch > 1:
            x = x.reshape(-1, ch).mean(axis=1)
        return x, sr
    except Exception:
        # IEEE float WAV (format 3) модуль wave не читает — декодируем ffmpeg
        r = sh_bytes(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-f", "f32le", "-"])
        if r.returncode != 0 or not r.stdout:
            raise
        return np.frombuffer(r.stdout, "<f4").astype(np.float32).copy(), SR


def _lcs_match(expected, got):
    n, m = len(expected), len(got)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        ei = expected[i]
        row, nxt = dp[i], dp[i + 1]
        for j in range(m - 1, -1, -1):
            if ei == got[j]:
                row[j] = nxt[j + 1] + 1
            else:
                a, b = nxt[j], row[j + 1]
                row[j] = a if a >= b else b
    matched, gi = [], []
    i = j = 0
    while i < n and j < m:
        if expected[i] == got[j]:
            matched.append(i); gi.append(j); i += 1; j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return dp[0][0], matched, gi


def _get_vosk_model():
    global _VOSK_MODEL
    if _VOSK_MODEL is None:
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        _VOSK_MODEL = Model(str(MODEL_DIR))
    return _VOSK_MODEL


def run_vosk_file(path, sr=16000):
    from vosk import KaldiRecognizer
    model = _get_vosk_model()
    rec = KaldiRecognizer(model, sr); rec.SetWords(True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
                          "-ar", str(sr), "-f", "s16le", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    words = []
    while True:
        buf = p.stdout.read(8000)
        if not buf:
            break
        if rec.AcceptWaveform(buf):
            words += json.loads(rec.Result()).get("result", [])
    words += json.loads(rec.FinalResult()).get("result", [])
    p.wait()
    return [w["word"].lower().replace("ё", "е") for w in words]


def click_stats(y, joints, sr=SR):
    """Детектор щелчков на заданных стыках: max |y[j]-y[j-1]| и отношение
    к локальной медиане |Δ| в окне ±10 мс."""
    out = []
    y = np.asarray(y, dtype=np.float64)
    for jt in joints or []:
        j = int(jt["sample"])
        if j <= 1 or j >= len(y) - 1:
            continue
        jump = abs(float(y[j] - y[j - 1]))
        lo = max(1, j - int(0.010 * sr)); hi = min(len(y) - 1, j + int(0.010 * sr))
        loc = np.abs(np.diff(y[lo:hi + 1])) if hi > lo else np.zeros(1)
        med = float(np.median(loc)) + 1e-12
        p95 = float(np.percentile(loc, 95)) + 1e-12
        p99 = float(np.percentile(loc, 99)) + 1e-12
        # Щелчок — аномалия относительно локального распределения |Δ|:
        # медиана ловит ложные срабатывания на тихих НЧ-участках, p95 — нет.
        out.append({"sample": j, "item": jt.get("item"), "piece": jt.get("piece"),
                    "jump": round(jump, 6), "jump_dbfs": round(20.0 * np.log10(jump + 1e-12), 2),
                    "local_median": round(med, 6), "ratio": round(jump / med, 2),
                    "local_p95": round(p95, 6), "ratio_p95": round(jump / p95, 2),
                    "local_p99": round(p99, 6), "ratio_p99": round(jump / p99, 2)})
    if not out:
        return {"n_joints": 0, "max_jump": None, "max_jump_dbfs": None,
                "max_ratio": None, "max_ratio_p95": None, "joints": []}
    mj = max(out, key=lambda d: d["jump"])
    mr = max(out, key=lambda d: d["ratio"])
    mp = max(out, key=lambda d: d["ratio_p95"])
    return {"n_joints": len(out), "max_jump": mj["jump"], "max_jump_dbfs": mj["jump_dbfs"],
            "max_ratio": mr["ratio"], "max_ratio_p95": mp["ratio_p95"], "joints": out}


def run_qc(msg_dir, asr=True, expected_tokens=None):
    """Встроенный QC артефакта: дрейф, громкость/TP, клиппинг, щелчки на
    стыках, ASR-round-trip Vosk, покрытие слов."""
    msg = Path(msg_dir)
    plan = json.loads((msg / "plan.json").read_text(encoding="utf-8"))
    res = msg / "result.mp4"; wav = msg / "audio.wav"; master = msg / "master.wav"
    qc = {"msg_dir": str(msg), "seed": plan.get("seed"), "clips": len(plan["items"]),
          "subclips": len(plan.get("subclips", [])),
          "planned_duration": plan.get("total_duration"),
          "planned_frames": plan.get("total_frames")}
    qc["files"] = {n: (msg / n).exists() for n in ("result.mp4", "audio.wav", "master.wav", "plan.json")}

    pr = _probe_media(res) if res.exists() else {}
    streams = pr.get("streams", [])
    vs = next((s for s in streams if s.get("codec_type") == "video"), {})
    as_ = next((s for s in streams if s.get("codec_type") == "audio"), {})
    fmt = pr.get("format", {})
    try:
        vdur = float(vs.get("duration"))
    except (TypeError, ValueError):
        vdur = None
    try:
        adur = float(as_.get("duration"))
    except (TypeError, ValueError):
        adur = None
    qc["video"] = {"codec": vs.get("codec_name"), "width": vs.get("width"), "height": vs.get("height"),
                   "fps": vs.get("avg_frame_rate") or vs.get("r_frame_rate"),
                   "nb_frames": int(vs["nb_frames"]) if str(vs.get("nb_frames", "")).isdigit() else None,
                   "duration": vdur, "start_time": vs.get("start_time"),
                   "time_base": vs.get("time_base"), "bit_rate": vs.get("bit_rate")}
    qc["audio"] = {"codec": as_.get("codec_name"), "sample_rate": as_.get("sample_rate"),
                   "channels": as_.get("channels"), "duration": adur, "start_time": as_.get("start_time"),
                   "bit_rate": as_.get("bit_rate")}
    qc["container"] = {"duration": float(fmt.get("duration", 0) or 0),
                       "size_bytes": int(fmt.get("size", 0) or 0)}

    # A/V-дрейф
    av = {}
    if vdur is not None and adur is not None:
        av["end_drift_ms"] = round((vdur - adur) * 1000.0, 3)
    try:
        wx, wsr = _read_wav_float(wav)
        av["wav_duration"] = round(len(wx) / float(wsr), 6)
        av["planned_vs_wav_ms"] = round((plan["total_duration"] - len(wx) / float(wsr)) * 1000.0, 3)
        if adur is not None:
            av["end_drift_vs_wav_ms"] = round((vdur - len(wx) / float(wsr)) * 1000.0, 3)
    except Exception as e:
        wx = None; wsr = SR
        av["wav_error"] = str(e)
    bd = []
    for it in plan["items"]:
        t_fs = it["frame_start"] / float(FPS); t_as = it["start_sample"] / float(SR)
        bd.append((t_fs - t_as) * 1000.0)
        t_fe = it["frame_end"] / float(FPS); t_ae = it["timeline_end_sample"] / float(SR)
        bd.append((t_fe - t_ae) * 1000.0)
    av["max_boundary_drift_ms"] = round(max((abs(x) for x in bd), default=0.0), 3)
    av["planned_frames_match"] = (qc["video"]["nb_frames"] == plan.get("total_frames"))
    qc["av"] = av

    # Громкость и клиппинг
    ln = measure_ebur128(res) if res.exists() else {"I": None, "TP": None, "LRA": None}
    lm = measure_ebur128(master) if master.exists() else {"I": None, "TP": None, "LRA": None}
    qc["loudness"] = {"result": ln, "master": lm}
    y_res = _decode_float_native(res) if res.exists() else np.zeros(0, np.float32)
    clip = {"result_max_abs": round(float(np.max(np.abs(y_res))), 6) if len(y_res) else None,
            "result_clipped_samples_ge_0.9999": int(np.sum(np.abs(y_res) >= 0.9999)) if len(y_res) else None,
            "result_samples": int(len(y_res))}
    if wx is not None:
        clip["wav_max_abs"] = round(float(np.max(np.abs(wx))), 6) if len(wx) else None
        clip["wav_clipped_samples_ge_0.9999"] = int(np.sum(np.abs(wx) >= 0.9999)) if len(wx) else None
    mx = None
    if master.exists():
        try:
            mx, _ = _read_wav_float(master)
            clip["master_max_abs"] = round(float(np.max(np.abs(mx))), 6) if len(mx) else None
            clip["master_clipped_samples_ge_0.9999"] = int(np.sum(np.abs(mx) >= 0.9999)) if len(mx) else None
            if len(mx):
                clip["master_clipped_at_1.0"] = int(np.sum(np.abs(mx) >= 1.0))
        except Exception as e:
            clip["master_error"] = str(e)
    qc["clipping"] = clip

    # Компенсация задержки alimiter (lookahead): master.wav обязан совпадать
    # с audio.wav по времени (latency=1), иначе весь звук уезжает на ~5 мс.
    if wx is not None and mx is not None and len(wx) > SR and len(mx) > SR:
        try:
            nwin = int(0.5 * SR)
            s0 = min(len(wx), len(mx)) // 4
            if s0 + nwin < min(len(wx), len(mx)):
                ref = wx[s0:s0 + nwin].astype(np.float64)
                up = min(400, s0, len(mx) - s0 - nwin - 1)
                best_c, best_l = -2.0, 0
                for lag in range(-up, up + 1):
                    t = mx[s0 + lag:s0 + lag + nwin].astype(np.float64)
                    c = float(np.dot(ref, t) / (np.linalg.norm(ref) * np.linalg.norm(t) + 1e-12))
                    if c > best_c:
                        best_c, best_l = c, lag
                av["master_lag_samples"] = int(best_l)
                av["master_lag_ms"] = round(best_l * 1000.0 / SR, 3)
                av["master_lag_corr"] = round(best_c, 5)
        except Exception as e:
            av["master_lag_error"] = str(e)

    # Щелчки на стыках
    joints = plan.get("joints", [])
    ck = {"n_planned_joints": len(joints)}
    if wx is not None:
        ck["premaster_wav"] = click_stats(wx, joints, wsr)
    if len(y_res):
        ck["result_aac"] = click_stats(y_res, joints, SR)
    qc["clicks"] = ck

    # Покрытие и ASR-round-trip
    exp_in = expected_tokens if expected_tokens is not None else plan.get("input_tokens", [])
    plan_tokens = plan.get("plan_tokens", [])
    cov, _, _ = _lcs_match(list(exp_in), list(plan_tokens))
    qc["coverage"] = {"input_tokens": len(exp_in), "planned_tokens": len(plan_tokens),
                      "covered_tokens": int(cov),
                      "coverage": round(cov / max(1, len(exp_in)), 4),
                      "skipped": plan.get("skipped", [])}
    asr_res = {"enabled": False}
    if asr and res.exists():
        got = run_vosk_file(res)
        lcs, matched, _ = _lcs_match(plan_tokens, got)
        mset = set(matched)
        asr_res = {"enabled": True, "expected_words": len(plan_tokens), "recognized_words": len(got),
                   "lcs": int(lcs), "match_rate": round(lcs / max(1, len(plan_tokens)), 4),
                   "asr_text": " ".join(got),
                   "expected_not_matched": [plan_tokens[i] for i in range(len(plan_tokens)) if i not in mset][:25]}
    qc["asr_roundtrip"] = asr_res

    # Сводка критериев
    I = ln.get("I"); TP = ln.get("TP")
    checks = {
        "av_end_drift_le_33ms": (av.get("end_drift_ms") is not None and abs(av["end_drift_ms"]) <= 33.0),
        "av_boundary_drift_le_33ms": av.get("max_boundary_drift_ms", 99) <= 33.0,
        "loudness_i_within_0.5lu": (I is not None and abs(I - FINAL_LUFS) <= 0.5),
        "true_peak_le_-1.5dbtp": (TP is not None and TP <= -1.5),
        "zero_hard_clipped_samples": (clip.get("result_clipped_samples_ge_0.9999") == 0
                                      and clip.get("wav_clipped_samples_ge_0.9999") == 0
                                      and clip.get("master_clipped_samples_ge_0.9999", 0) == 0),
    }
    pw = ck.get("premaster_wav", {})
    if pw.get("n_joints", 0) > 0:
        # Скачок на стыке не должен превышать локальный 95-й перцентиль |Δ|
        # (щелчок в аудите: 2.29×p95; здоровый стык: <1.0×p95).
        checks["splice_joints_clean_premaster"] = (pw.get("max_ratio_p95") is not None
                                                   and pw["max_ratio_p95"] <= 1.5)
    if "master_lag_samples" in av:
        checks["master_audio_aligned"] = abs(int(av["master_lag_samples"])) <= 2
    qc["checks"] = checks
    return qc


def qc_cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="qqqf.py qc")
    ap.add_argument("msg_dir")
    ap.add_argument("--json", dest="json_out", default=None)
    ap.add_argument("--no-asr", action="store_true")
    ap.add_argument("--no-open", action="store_true")
    ns = ap.parse_args(argv)
    qc = run_qc(ns.msg_dir, asr=not ns.no_asr)
    if ns.json_out:
        Path(ns.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(ns.json_out).write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    c = qc
    print(f"[QC] {c['msg_dir']}")
    print(f"  клипов {c['clips']} (субклипов {c['subclips']}), кадров {c['video'].get('nb_frames')} "
          f"/ план {c.get('planned_frames')}, дрейф конца {c['av'].get('end_drift_ms')} мс, "
          f"макс. дрейф границ {c['av'].get('max_boundary_drift_ms')} мс")
    print(f"  громкость I={c['loudness']['result'].get('I')} LUFS, TP={c['loudness']['result'].get('TP')} dBTP, "
          f"SR={c['audio'].get('sample_rate')} Гц, клипнутых={c['clipping'].get('result_clipped_samples_ge_0.9999')}")
    pw = c["clicks"].get("premaster_wav")
    if pw and pw.get("n_joints", 0) > 0:
        print(f"  стыки splice: {pw['n_joints']} шт., max|Δ|={pw['max_jump']} ({pw['max_jump_dbfs']} dBFS), "
              f"max отн. медианы={pw['max_ratio']}, max отн. локального p95={pw.get('max_ratio_p95')}")
    if c["asr_roundtrip"].get("enabled"):
        a = c["asr_roundtrip"]
        print(f"  ASR: LCS {a['lcs']}/{a['expected_words']} = {a['match_rate']} | «{a['asr_text'][:120]}»")
    print(f"  покрытие {c['coverage']['covered_tokens']}/{c['coverage']['input_tokens']} = "
          f"{c['coverage']['coverage']}; проверки: {c['checks']}")
    return qc


# ─── CLI ────────────────────────────────────────────────────────────────

def _parse_flags(args):
    flags = {"seed": None, "no_open": False, "no_index": False, "text": None}
    rest, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--seed" and i + 1 < len(args):
            flags["seed"] = int(args[i + 1]); i += 2
        elif a.startswith("--seed="):
            flags["seed"] = int(a.split("=", 1)[1]); i += 1
        elif a == "--no-open":
            flags["no_open"] = True; i += 1
        elif a == "--no-index":
            flags["no_index"] = True; i += 1
        elif a == "--text" and i + 1 < len(args):
            flags["text"] = args[i + 1]; i += 2
        else:
            rest.append(a); i += 1
    return rest, flags


if __name__ == "__main__":
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        sys.exit("[!] ffmpeg/ffprobe не в PATH")
    if not MODEL_DIR.exists():
        sys.exit(f"[!] нет модели: {MODEL_DIR}")
    all_args = sys.argv[1:]
    if all_args and all_args[0] == "qc":
        qc_cli(all_args[1:])
        sys.exit(0)

    rest, flags = _parse_flags(all_args)
    if flags["no_open"]:
        AUTO_OPEN = False
    if flags["seed"] is not None:
        SEED = int(flags["seed"])
    con = db()
    if rest and rest[0] == "index":
        listen(con, limit=int(rest[1]) if len(rest) > 1 else 10)
        stats(con); sys.exit()
    if rest and rest[0] == "stats":
        stats(con); sys.exit()

    if rest and rest[0] == "demo":
        text = DEMO_TEXT; print(f"[i] Демо-фраза: {text}")
    elif flags["text"] is not None:
        text = flags["text"]
    elif rest:
        text = " ".join(rest)
    else:
        text = input("Введите текст поздравления: ").strip()
    parsed = parse_text(text)
    toks = [w for w, _ in parsed]
    if not toks:
        sys.exit("[!] пустой текст")

    t0 = time.time()
    if not flags["no_index"]:
        miss = missing(con, toks)
        if miss:
            print("[i] пока нет в базе:", ", ".join(miss))
            listen(con, need=toks, limit=MAX_FILES_PER_RUN)
            miss = missing(con, toks)
            if miss:
                print("[!] дослушать не смог:", ", ".join(miss))
    build(con, parsed, seed=SEED)
    print(f"\n[i] Общее время: {time.time() - t0:.0f} c")
