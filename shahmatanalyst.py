# -*- coding: utf-8 -*-
"""
ShahmatAnalyst - a personal chess coach that runs on your own computer.
Syncs your games from Chess.com and Lichess, analyses them offline with Stockfish,
finds your recurring mistakes, and gives you an opening explorer and an analysis board.

Run from source:  python shahmatanalyst.py            (opens its own window if pywebview is installed)
                  python shahmatanalyst.py --browser  (use the web browser instead)
"""
import json, math, os, sqlite3, threading, time, traceback, urllib.request, urllib.error, glob, io, re, sys, queue
import webbrowser, base64, hashlib, secrets, random
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote, urlencode

APP_NAME = "ShahmatAnalyst"
APP_VERSION = "1.1.4"
# JSON file with {"version": "1.0.1", "url": "...download page...", "notes_he": "...", "notes_en": "..."}.
# Leave empty to disable the update check.
GITHUB_REPO = "shmuelAnalist/shahmatanalyst"          # e.g. "your-name/shahmatanalyst" - source code, releases and update check
UPDATE_URL = f"https://raw.githubusercontent.com/{GITHUB_REPO}/main/version.json" if GITHUB_REPO else ""
SOURCE_URL = f"https://github.com/{GITHUB_REPO}" if GITHUB_REPO else ""
FEEDBACK_URL = "https://docs.google.com/forms/d/e/1FAIpQLSddCeHRIzVbrqb9nSeWxfWic6evUxh2jlFqdGLWhHTzI5zrKA/viewform"
FEEDBACK_VERSION_ENTRY = "entry.678545983"   # e.g. "entry.123456789" - fills the version field of the feedback form

FROZEN = getattr(sys, "frozen", False)
# program files (app.html, openings.tsv, icon) - inside the exe when packaged
RES = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__)))
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))

def _data_dir():
    if os.environ.get("SHAHMATANALYST_HOME"):
        return os.environ["SHAHMATANALYST_HOME"]
    # portable mode: a games.db next to the program keeps everything in that folder
    if os.path.isfile(os.path.join(APP_DIR, "games.db")) or os.path.isfile(os.path.join(APP_DIR, "portable.txt")):
        return APP_DIR
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/" + APP_NAME)
    return os.path.expanduser("~/." + APP_NAME.lower())

DATA = os.path.abspath(_data_dir())
# earlier names of this program: move their data folder over on first run
for _old_name in ("ChessAnalyst", "Kibitz"):
    _OLD = os.path.join(os.path.dirname(DATA), _old_name)
    if not os.path.exists(DATA) and os.path.isdir(_OLD) and os.path.basename(DATA) == APP_NAME:
        try:
            os.rename(_OLD, DATA)
        except OSError:
            import shutil
            shutil.copytree(_OLD, DATA, dirs_exist_ok=True)
os.makedirs(DATA, exist_ok=True)
BASE = DATA            # kept for older code paths
DB_PATH = os.path.join(DATA, "games.db")

if sys.stdout is None or sys.stderr is None:          # windowed program: no console, log to a file
    _log = open(os.path.join(DATA, "shahmatanalyst.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log
try:                                                   # record hard crashes (e.g. inside the window component)
    import faulthandler
    faulthandler.enable(file=open(os.path.join(DATA, "crash.log"), "a", encoding="utf-8"), all_threads=True)
except Exception:
    pass

import chess, chess.pgn
import coach

PORT = 8765
LICHESS = os.environ.get("SHAHMATANALYST_LICHESS", "https://lichess.org")
UA = f"{APP_NAME}/{APP_VERSION} (desktop chess analysis app)"
DEFAULTS = {"lang": "", "onboarded": "0", "chesscom_user": "", "lichess_user": "", "extra_names": "", "depth": "16",
            "engine_path": "", "lichess_token": "", "explorer_ratings": "1000,1200,1400,1600", "lichess_since": "0",
            "sync_months": "3", "lichess_account": "",
            "board_theme": "wood", "piece_set": "classic", "ui_zoom": "100", "notation": "en"}
PIECE_VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

# ---------------------------------------------------------------- database
_db_lock = threading.Lock()

class _Con(sqlite3.Connection):
    """'with db() as con:' commits and then also closes, so no connection keeps the database locked."""
    def __exit__(self, *a):
        try:
            return super().__exit__(*a)
        finally:
            self.close()

def db():
    con = sqlite3.connect(DB_PATH, timeout=30, factory=_Con)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    _load_openings()
    with _db_lock, db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS games(
            id TEXT PRIMARY KEY, source TEXT, pgn TEXT, date TEXT, end_time INTEGER,
            white TEXT, black TEXT, white_elo TEXT, black_elo TEXT, result TEXT,
            my_color TEXT, my_result TEXT, opening TEXT, time_control TEXT, termination TEXT,
            status TEXT DEFAULT 'new', analysis TEXT, summary TEXT, added INTEGER)""")
        con.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        con.execute("CREATE TABLE IF NOT EXISTS explorer_cache(k TEXT PRIMARY KEY, v TEXT, t INTEGER)")
        had_user = None if con.execute("SELECT 1 FROM settings WHERE k='onboarded'").fetchone() else \
            con.execute("SELECT v FROM settings WHERE k='chesscom_user'").fetchone()
        for k, v in DEFAULTS.items():
            con.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
        if had_user and had_user[0]:      # database from an earlier version: skip the welcome wizard
            con.execute("UPDATE settings SET v='1' WHERE k='onboarded' AND v='0'")
            con.execute("UPDATE settings SET v='he' WHERE k='lang' AND v=''")
        # name openings that were stored without a proper name
        for r in con.execute("SELECT id, pgn, opening FROM games").fetchall():
            if r["opening"] in ("?", "") or re.fullmatch(r"[A-E]\d\d", r["opening"] or ""):
                g = chess.pgn.read_game(io.StringIO(r["pgn"]))
                nm = classify_opening(g) if g else None
                if nm:
                    con.execute("UPDATE games SET opening=? WHERE id=?", (nm, r["id"]))

def get_settings():
    with db() as con:
        return {r["k"]: r["v"] for r in con.execute("SELECT k,v FROM settings")}

def set_settings(d):
    with _db_lock, db() as con:
        for k, v in d.items():
            if k in DEFAULTS:
                con.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v)))

def my_names():
    s = get_settings()
    names = [s.get("chesscom_user", ""), s.get("lichess_user", "")] + [x for x in re.split(r"[,\s]+", s.get("extra_names", ""))]
    return {n.strip().lower() for n in names if n.strip()}

# ---------------------------------------------------------------- opening name
_OPEN = None
_BOOK = set()   # every position that appears inside a named opening line
def _load_openings():
    global _OPEN
    if _OPEN is not None:
        return _OPEN
    _OPEN = {}
    path = os.path.join(RES, "openings.tsv")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            next(f, None)
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 3:
                    continue
                eco, name, pgn = parts[0], parts[1], parts[2]
                b = chess.Board()
                try:
                    for tok in pgn.split():
                        if tok[0].isdigit():
                            continue
                        b.push_san(tok)
                        _BOOK.add(b.epd())
                except Exception:
                    continue
                _OPEN[b.epd()] = (eco, name)
    return _OPEN

def classify_opening(game):
    table = _load_openings()
    if not table:
        return None
    b = game.board()
    found = None
    for i, m in enumerate(game.mainline_moves()):
        if i >= 30:
            break
        b.push(m)
        hit = table.get(b.epd())
        if hit:
            found = hit
    return found[1] if found else None

def opening_name(headers):
    if headers.get("Opening"):
        return headers["Opening"]
    url = headers.get("ECOUrl", "")
    if "/openings/" in url:
        name = url.split("/openings/")[-1].replace("-", " ")
        name = re.sub(r"\s\d.*$", "", name)          # cut move sequence like "3...exd4 4.Nxd4"
        return name.strip()
    return headers.get("ECO", "") or "?"

# ---------------------------------------------------------------- store games
def store_pgn_text(text, source="import", extra=None):
    """Parse one or more PGN games from text and store them. Returns number of new games."""
    names = my_names()
    added = 0
    stream = io.StringIO(text)
    while True:
        try:
            game = chess.pgn.read_game(stream)
        except Exception:
            break
        if game is None:
            break
        if not list(game.mainline_moves()):
            continue
        h = game.headers
        gid = (extra or {}).get("url") or h.get("Link") or h.get("Site", "") + "|" + h.get("Date", "") + "|" + h.get("White", "") + "|" + h.get("Black", "") + "|" + str(len(list(game.mainline_moves())))
        # chess.com: one id per game, whatever the link looks like (Dec 2026 its PGN links changed to a UUID)
        num = next((mm.group(1) for mm in (re.search(r"chess\.com/game/(?:live/|daily/)?(\d+)", x or "")
                                            for x in ((extra or {}).get("url"), h.get("Link"))) if mm), None)
        if num:
            gid = "https://www.chess.com/game/" + num
        elif h.get("Link"):
            gid = re.sub(r"\?.*$", "", h["Link"]).replace("/live/", "/")
        elif re.match(r"https://lichess\.org/\w{8}", h.get("Site", "")):
            gid = h["Site"][:28]
        w, b = h.get("White", "?"), h.get("Black", "?")
        mc = "white" if w.lower() in names else ("black" if b.lower() in names else "")
        res = h.get("Result", "*")
        if mc == "white":
            mr = "win" if res == "1-0" else "loss" if res == "0-1" else "draw" if res == "1/2-1/2" else "?"
        elif mc == "black":
            mr = "win" if res == "0-1" else "loss" if res == "1-0" else "draw" if res == "1/2-1/2" else "?"
        else:
            mr = "?"
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
        clean = game.accept(exporter)
        date = h.get("UTCDate") or h.get("Date", "")
        end_time = (extra or {}).get("end_time") or 0
        if not end_time:
            try:
                end_time = int(time.mktime(time.strptime(date.replace("-", "."), "%Y.%m.%d")))
            except Exception:
                end_time = 0
        mk = _moves_key(game)
        with _db_lock, db() as con:
            # the same game under another id (a changed link format, or imported twice): skip it
            if any(_moves_key(r["pgn"]) == mk for r in con.execute(
                    "SELECT pgn FROM games WHERE white=? AND black=? AND date=? AND id<>?", (w, b, date, gid))):
                continue
            cur = con.execute("""INSERT OR IGNORE INTO games(id,source,pgn,date,end_time,white,black,white_elo,black_elo,result,
                my_color,my_result,opening,time_control,termination,status,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (gid, source, clean, date, end_time, w, b, h.get("WhiteElo", ""), h.get("BlackElo", ""), res, mc, mr,
                 (classify_opening(game) or opening_name(h)), h.get("TimeControl", ""), h.get("Termination", ""), "new", int(time.time())))
            added += cur.rowcount
    return added

def _moves_key(g):
    """The moves of a game as one string - two copies of the same game have the same key."""
    try:
        if isinstance(g, str):
            g = chess.pgn.read_game(io.StringIO(g))
        return " ".join(m.uci() for m in g.mainline_moves()) if g else ""
    except Exception:
        return ""

def dedupe_games():
    """Remove games stored twice under different ids. Keep the analysed copy (or the older one)."""
    try:
        with _db_lock, db() as con:
            rows = con.execute("SELECT id, white, black, date, pgn, status, added FROM games").fetchall()
            seen, drop = set(), []
            for r in sorted(rows, key=lambda r: (0 if r["status"] == "done" else 1, r["added"] or 0)):
                k = (r["white"], r["black"], r["date"], _moves_key(r["pgn"]))
                if not k[3]:
                    continue
                if k in seen:
                    drop.append(r["id"])
                else:
                    seen.add(k)
            for gid in drop:
                con.execute("DELETE FROM games WHERE id=?", (gid,))
        if drop:
            print(f"Removed {len(drop)} duplicate games")
    except Exception:
        traceback.print_exc()

def recolor_games():
    """After the user changes their usernames: work out again which side they played in every game."""
    names = my_names()
    with _db_lock, db() as con:
        for r in con.execute("SELECT id, white, black, result FROM games").fetchall():
            w, b, res = (r["white"] or "").lower(), (r["black"] or "").lower(), r["result"]
            mc = "white" if w in names else ("black" if b in names else "")
            if mc == "white":
                mr = "win" if res == "1-0" else "loss" if res == "0-1" else "draw" if res == "1/2-1/2" else "?"
            elif mc == "black":
                mr = "win" if res == "0-1" else "loss" if res == "1-0" else "draw" if res == "1/2-1/2" else "?"
            else:
                mr = "?"
            con.execute("UPDATE games SET my_color=?, my_result=? WHERE id=?", (mc, mr, r["id"]))

# ---------------------------------------------------------------- chess.com sync
def http_json(url, tries=3):
    """GET a JSON document. Chess.com is sometimes slow, so a timeout is retried (with a longer wait) before giving up."""
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30 + 30 * k) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                raise
            last = e
        except Exception as e:       # timeout, connection reset ...
            last = e
        time.sleep(1.5 * (k + 1))
    raise last

def check_user(site, user):
    user = (user or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,30}", user):
        return {"ok": False}
    try:
        if site == "chesscom":
            d = http_json(f"https://api.chess.com/pub/player/{user.lower()}")
            return {"ok": True, "name": d.get("username") or user}
        d = json.loads(_lichess_get(f"{LICHESS}/api/user/{user}", auth=False))
        return {"ok": not d.get("disabled"), "name": d.get("username") or user}
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"ok": False}
        raise

def sync_all():
    s = get_settings()
    out = {"added": 0, "chesscom": None, "lichess": None, "errors": []}
    if not s.get("chesscom_user") and not s.get("lichess_user"):
        return {"error": "E_NO_USER"}
    if s.get("chesscom_user"):
        try:
            r = sync_chesscom(int(s.get("sync_months") or 3))
            out["chesscom"] = r.get("added", 0); out["added"] += r.get("added", 0)
        except Exception as e:
            traceback.print_exc(); out["errors"].append("Chess.com: " + str(e))
    if s.get("lichess_user"):
        try:
            r = sync_lichess()
            out["lichess"] = r.get("added", 0); out["added"] += r.get("added", 0)
        except Exception as e:
            traceback.print_exc(); out["errors"].append("Lichess: " + str(e))
    return out

def sync_lichess(max_games=300):
    s = get_settings()
    user = s.get("lichess_user", "").strip()
    since = int(s.get("lichess_since") or 0)
    q = {"max": max_games, "clocks": "false", "evals": "false", "opening": "true", "moves": "true",
         "perfType": "ultraBullet,bullet,blitz,rapid,classical,correspondence"}
    if since:
        q["since"] = since + 1
    else:
        q["since"] = int((time.time() - 92 * 86400) * 1000)
    text = _lichess_get(f"{LICHESS}/api/games/user/{quote(user)}?" + urlencode(q), "application/x-chess-pgn", timeout=120)
    added = store_pgn_text(text, "lichess")
    set_settings({"lichess_since": str(int(time.time() * 1000))})
    return {"added": added}

def sync_chesscom(months=3):
    user = get_settings().get("chesscom_user", "").strip().lower()
    if not user:
        return {"error": "E_NO_USER"}
    arch = http_json(f"https://api.chess.com/pub/player/{user}/games/archives").get("archives", [])
    added, failed = 0, []
    # newest month first: a slow old month must not stop today's games from arriving
    for url in reversed(arch[-months:]):
        try:
            data = http_json(url)
        except Exception as e:
            traceback.print_exc()
            failed.append(e)
            continue
        for g in data.get("games", []):
            if g.get("rules", "chess") != "chess" or not g.get("pgn"):
                continue
            added += store_pgn_text(g["pgn"], "chess.com", {"url": g.get("url"), "end_time": g.get("end_time")})
    if failed and len(failed) == len(arch[-months:]):
        raise failed[0]
    return {"added": added, "months": len(arch[-months:])}

# ---------------------------------------------------------------- engine
def find_engine():
    p = get_settings().get("engine_path", "").strip()
    if p and os.path.isfile(p):
        return p
    pats = ["engine/**/stockfish*.exe", "engine/**/stockfish*", "stockfish*.exe"]
    for root in dict.fromkeys((DATA, APP_DIR, RES)):
        for pat in pats:
            for f in sorted(glob.glob(os.path.join(root, pat), recursive=True)):
                if os.path.isfile(f) and not f.lower().endswith((".zip", ".tar", ".gz", ".txt", ".md", ".nnue", ".cpp", ".h", ".sh")):
                    return f
    return None

ENGINE_DL = {"running": False, "msg": "", "pct": 0, "error": ""}

def install_engine_bg():
    if ENGINE_DL["running"]:
        return
    def run():
        ENGINE_DL.update(running=True, msg="", pct=0, error="")
        try:
            exe = download_engine(lambda m: ENGINE_DL.update(msg=m))
            if not exe:
                ENGINE_DL["error"] = "E_ENGINE_DL"
            else:
                quit_all_engines()
        except Exception as e:
            traceback.print_exc(); ENGINE_DL["error"] = str(e)
        ENGINE_DL["running"] = False
    threading.Thread(target=run, daemon=True).start()

# On Windows, start Stockfish without opening its own console window
_POPEN_KW = {}
if sys.platform.startswith("win"):
    import subprocess
    _si = subprocess.STARTUPINFO()
    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _si.wShowWindow = 0                                   # SW_HIDE
    _POPEN_KW = {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": _si}

SF_URL = "https://github.com/official-stockfish/Stockfish/releases/"

def _engine_candidates():
    """Release files to try, newest naming first (Stockfish 19+ ships 'universal' builds)."""
    L, T = "latest/download/", "download/sf_17.1/"
    if sys.platform.startswith("win"):
        return [L + "stockfish-windows-x86-64-universal.zip", L + "stockfish-windows-x86-64-avx2.zip",
                T + "stockfish-windows-x86-64-avx2.zip", T + "stockfish-windows-x86-64.zip"]
    if sys.platform == "darwin":
        return [L + "stockfish-macos-universal.tar.gz", T + "stockfish-macos-m1-apple-silicon.tar", T + "stockfish-macos-x86-64.tar"]
    return [L + "stockfish-linux-x86-64-universal.tar.gz", L + "stockfish-ubuntu-x86-64-avx2.tar",
            T + "stockfish-ubuntu-x86-64-avx2.tar", T + "stockfish-ubuntu-x86-64.tar"]

class UciProcess:
    """Minimal synchronous UCI client. Started with subprocess directly so Windows never shows a console window."""
    def __init__(self, path, threads=None, hash_mb=256):
        import subprocess
        path = os.path.abspath(path)
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, bufsize=1, cwd=os.path.dirname(path) or None, **_POPEN_KW)
        self.send("uci")
        self.wait_for("uciok", 20)
        self.send("setoption name Threads value %d" % (threads or max(1, (os.cpu_count() or 2) - 1)))
        self.send("setoption name Hash value %d" % hash_mb)   # more memory: positions seen earlier in the game are reused
        self.send("isready")
        self.wait_for("readyok", 30)

    def send(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def wait_for(self, token, timeout):
        t0 = time.time()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("Stockfish stopped unexpectedly")
            if line.strip().startswith(token):
                return line
            if time.time() - t0 > timeout:
                raise RuntimeError("Stockfish did not answer (" + token + ")")

    def analyse(self, board, depth, multipv=1, movetime=None):
        """Returns {'cp': centipawns from White's view (mate = +-(10000-n)), 'pv': [chess.Move], 'lines': [...]}
        movetime (ms) caps the thinking time, so one hard position can never block the analysis."""
        if getattr(self, "_mpv", 1) != multipv:
            self.send("setoption name MultiPV value %d" % multipv)
            self._mpv = multipv
        self.send("position fen " + board.fen())
        self.send("go depth %d" % depth + (" movetime %d" % movetime if movetime else ""))
        # safety net: if Stockfish does not answer in time, ask it to stop, and if that fails, end it
        limit = max(30.0, (movetime or 20000) / 1000 * 3)
        def _stop():
            try:
                print("Engine took too long - stopping this search.", flush=True)
                self.send("stop")
            except Exception:
                pass
        def _kill():
            try:
                print("Engine did not respond - restarting it.", flush=True)
                self.p.kill()
            except Exception:
                pass
        t_stop = threading.Timer(limit, _stop); t_kill = threading.Timer(limit + 15, _kill)
        t_stop.daemon = t_kill.daemon = True
        t_stop.start(); t_kill.start()
        try:
            return self._read_result(board)
        finally:
            t_stop.cancel(); t_kill.cancel()

    def _read_result(self, board):
        lines = {}
        best_fallback = None
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("Stockfish stopped unexpectedly")
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "bestmove":
                if len(parts) > 1 and parts[1] != "(none)":
                    best_fallback = parts[1]
                break
            if parts[0] == "info" and "score" in parts and "pv" in parts:
                k = int(parts[parts.index("multipv") + 1]) if "multipv" in parts else 1
                i = parts.index("score")
                kind, val = parts[i + 1], int(parts[i + 2])
                stm = (MATE_CP - abs(val) if val > 0 else -(MATE_CP - abs(val))) if kind == "mate" else val
                d = int(parts[parts.index("depth") + 1]) if "depth" in parts else 0
                lines[k] = {"cp": stm if board.turn == chess.WHITE else -stm, "uci": parts[parts.index("pv") + 1:], "depth": d}
        out = []
        for k in sorted(lines):
            moves, b = [], board.copy(stack=False)
            for u in lines[k]["uci"]:
                try:
                    m = chess.Move.from_uci(u)
                except ValueError:
                    break
                if m not in b.legal_moves:
                    break
                moves.append(m)
                b.push(m)
            out.append({"cp": lines[k]["cp"], "pv": moves, "depth": lines[k]["depth"]})
        if not out:
            pv = [chess.Move.from_uci(best_fallback)] if best_fallback else []
            out = [{"cp": 0, "pv": pv, "depth": 0}]
        return {"cp": out[0]["cp"], "pv": out[0]["pv"], "lines": out}

    def quit(self):
        try:
            self.send("quit")
            self.p.wait(timeout=3)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass

def _engine_works(path):
    try:
        e = UciProcess(path)
        e.analyse(chess.Board(), 8)
        e.quit()
        return True
    except Exception as ex:
        print("   engine test failed:", ex)
        return False

def download_engine(log=print):
    """Download the latest official Stockfish build into ./engine and verify it runs."""
    import zipfile, tarfile, shutil
    eng_dir = os.path.join(DATA, "engine")
    os.makedirs(eng_dir, exist_ok=True)
    for rel in _engine_candidates():
        name = rel.rsplit("/", 1)[-1]
        dest = os.path.join(eng_dir, name)
        log("Downloading " + rel + " ...")
        try:
            req = urllib.request.Request(SF_URL + rel, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        ENGINE_DL["pct"] = round(100 * got / total)
        except Exception as ex:
            log("   download failed: " + str(ex))
            continue
        out = os.path.join(eng_dir, re.sub(r"\.(zip|tar\.gz|tar)$", "", name))
        shutil.rmtree(out, ignore_errors=True)
        try:
            if name.endswith(".zip"):
                with zipfile.ZipFile(dest) as z:
                    z.extractall(out)
            else:
                with tarfile.open(dest) as t:
                    try:
                        t.extractall(out, filter="data")
                    except TypeError:          # Python without extraction filters
                        t.extractall(out)
        except Exception as ex:
            log("   extract failed: " + str(ex))
            continue
        finally:
            try:
                os.remove(dest)
            except OSError:
                pass
        exe = None
        for f in glob.glob(os.path.join(out, "**", "stockfish*"), recursive=True):
            if os.path.isfile(f) and not f.lower().endswith((".txt", ".md", ".nnue")):
                exe = f
                break
        if not exe:
            log("   no executable found in archive")
            continue
        if not sys.platform.startswith("win"):
            os.chmod(exe, 0o755)
        if _engine_works(exe):
            log("Stockfish ready: " + exe)
            return exe
        shutil.rmtree(out, ignore_errors=True)   # e.g. CPU without AVX2 -> try the next build
    log("Could not install Stockfish automatically. Download it from https://stockfishchess.org/download/ into the 'engine' folder.")
    return None

class Engine:
    def __init__(self, threads=None, hash_mb=256):
        self.lock = threading.Lock()
        self.wait = threading.Lock()   # serialises analysis-board requests
        self.eng = None
        self.threads, self.hash_mb = threads, hash_mb

    def get(self):
        if self.eng is None:
            path = find_engine()
            if not path:
                raise RuntimeError("E_NO_ENGINE")
            self.eng = UciProcess(path, self.threads, self.hash_mb)
        return self.eng

    def analyse(self, board, depth, multipv=1, movetime=None):
        with self.lock:
            try:
                return self.get().analyse(board, depth, multipv, movetime)
            except (RuntimeError, BrokenPipeError, OSError, ValueError):
                self.quit()
                self.eng = None
                return self.get().analyse(board, depth, multipv, movetime)

    def quit(self):
        try:
            if self.eng:
                self.eng.quit()
        except Exception:
            pass

def ram_mb():
    """(total, free) memory of this computer in MB - used to give Stockfish more memory on strong computers."""
    try:
        if os.name == "nt":
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS(); m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullTotalPhys // 2**20, m.ullAvailPhys // 2**20
        pg = os.sysconf("SC_PAGE_SIZE")
        return os.sysconf("SC_PHYS_PAGES") * pg // 2**20, os.sysconf("SC_AVPHYS_PAGES") * pg // 2**20
    except Exception:
        return 4096, 2048

def hash_budget(n_engines):
    """MB of Stockfish memory per engine: about a quarter of the computer's memory (never more than 40% of what is
    free right now), shared by the engines, between 128 MB and 1 GB each (more than 1 GB does not help a game analysis)."""
    total, free = ram_mb()
    budget = min(total * 0.25, free * 0.4)
    per = int(budget / max(1, n_engines)) // 64 * 64
    return max(128, min(1024, per))

ENGINE = Engine(None, hash_budget(2))

# Game analysis gets its own engines, so the analysis board and "play the coach" stay quick while games are analysed.
# On a strong computer several engines work on different parts of the game at the same time: Stockfish gets
# less out of each extra thread inside ONE search than out of separate searches, so this finishes a game sooner.
_POOL = []
_POOL_LOCK = threading.Lock()

def analysis_engines():
    with _POOL_LOCK:
        if not _POOL:
            cpu = os.cpu_count() or 2
            # about 4 threads per engine on strong computers (e.g. 32 threads -> 7 engines x 4), at most 8 engines
            n = 1 if cpu < 6 else 2 if cpu < 12 else 3 if cpu < 20 else min(8, (cpu - 1) // 4)
            per = max(1, (cpu - 1) // n)
            mb = hash_budget(n + 1)            # +1: leave a share for the analysis board engine
            _POOL.extend(Engine(per, mb) for _ in range(n))
            total, free = ram_mb()
            print(f"Game analysis: {n} engine(s) x {per} thread(s) on {cpu} CPU threads, {mb} MB hash each "
                  f"(RAM {total // 1024} GB, {free // 1024} GB free)", flush=True)
        return list(_POOL)

def quit_all_engines():
    ENGINE.quit(); ENGINE.eng = None
    with _POOL_LOCK:
        for e in _POOL:
            e.quit(); e.eng = None

MATE_CP = 10000
def score_cp(pov_score):
    """centipawns from White's point of view, mates mapped to +-(10000 - n)"""
    s = pov_score.white()
    if s.is_mate():
        m = s.mate()
        return MATE_CP - abs(m) if m > 0 else -(MATE_CP - abs(m))
    return s.score()

def win_pct(cp, elo=None):
    """Chance to win (0-100) from an evaluation. Like chess.com, it depends on the players' level:
    at 800 a +3 position is far from a sure win, so losing it is a smaller drop than for a master."""
    cp = max(-2000, min(2000, cp))
    k = 0.00368208
    if elo:
        k *= max(0.55, min(1.0, 0.5 + (elo - 600) / 2800))
    return 50 + 50 * (2 / (1 + math.exp(-k * cp)) - 1)

def _elo(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None

def game_elos(row):
    """Rating per side for the winning-chances curve; unknown ratings fall back to the other side or to 1000."""
    w, b = _elo(row["white_elo"]), _elo(row["black_elo"])
    w = w or b or 1000
    b = b or w or 1000
    return {"w": w, "b": b}

def material(board, color):
    return sum(PIECE_VAL[p.piece_type] for p in board.piece_map().values() if p.color == color)

# ---------------------------------------------------------------- analysis
def fork_targets(board, move):
    """After `move` is played on a copy, does the moved piece attack 2+ valuable targets (or king + 1)?"""
    b = board.copy(stack=False)
    mover = b.turn
    b.push(move)
    sq = move.to_square
    piece = b.piece_at(sq)
    if not piece:
        return False
    targets = []
    for t in b.attacks(sq):
        p = b.piece_at(t)
        if p and p.color != mover and (p.piece_type == chess.KING or PIECE_VAL[p.piece_type] > PIECE_VAL[piece.piece_type] or not b.is_attacked_by(not mover, t)):
            if p.piece_type != chess.PAWN:
                targets.append(p.piece_type)
    return len(targets) >= 2

def is_discovered(board, move):
    """The move unmasks an attack by another piece of the mover on a valuable enemy piece (or the king)."""
    mover = board.turn
    before = {}
    for sq, p in board.piece_map().items():
        if p.color == mover and p.piece_type in (chess.BISHOP, chess.ROOK, chess.QUEEN) and sq != move.from_square:
            before[sq] = set(board.attacks(sq))
    b = board.copy(stack=False)
    b.push(move)
    for sq, att in before.items():
        if b.piece_at(sq) is None:
            continue
        new = set(b.attacks(sq)) - att
        for t in new:
            p = b.piece_at(t)
            if p and p.color != mover and (p.piece_type == chess.KING or PIECE_VAL[p.piece_type] >= 3):
                return True
    return False

CLS_VERSION = 7

def classify(loss, wb=50.0, wa=50.0):
    """loss = drop in winning chances (0-100). Similar to chess.com: a blunder is a drop of 20%+,
    and a move that keeps a clearly won position (or one that was already lost) is not called a blunder."""
    if loss >= 20: c = "blunder"
    elif loss >= 10: c = "mistake"
    elif loss >= 5: c = "inaccuracy"
    else: return "ok"
    order = ["inaccuracy", "mistake", "blunder"]
    cap = "blunder"
    if wa >= 85 or wb <= 10:
        cap = "inaccuracy"          # still clearly winning / was lost anyway
    elif wa >= 70 or wb <= 20:
        cap = "mistake"
    return order[min(order.index(c), order.index(cap))]

def _sacrifice(board, mv):
    """Does `mv` leave the moved piece where the opponent can take it and come out ahead (2+ points)?"""
    piece = board.piece_at(mv.from_square)
    if not piece or piece.piece_type in (chess.PAWN, chess.KING) or mv.promotion:
        return 0
    got = 1 if board.is_en_passant(mv) else (PIECE_VAL[board.piece_type_at(mv.to_square)] if board.piece_at(mv.to_square) else 0)
    b2 = board.copy(stack=False); b2.push(mv)
    if b2.is_checkmate():
        return 0
    takers = [PIECE_VAL[b2.piece_type_at(r.from_square)] or 100 for r in b2.legal_moves if r.to_square == mv.to_square]
    if not takers:
        return 0
    back = min(takers) if b2.is_attacked_by(piece.color, mv.to_square) else 0
    if back >= 100:
        back = 0
    net = PIECE_VAL[piece.piece_type] - back - got
    return net if net >= 2 else 0

def _left_hanging(board, mv):
    """Another piece of mine (not the one that moved) stays where the opponent can take it - and if he does,
    I take back at least as much (like 19.Nd5 leaving the queen: 19...Rxc6 20.Nxe7+). Returns its value or 0."""
    me = board.turn
    got = PIECE_VAL[board.piece_type_at(mv.to_square)] if board.piece_at(mv.to_square) else 0
    b2 = board.copy(stack=False); b2.push(mv)
    if b2.is_checkmate() or b2.is_check():
        return 0
    for sq, p in b2.piece_map().items():
        if p.color != me or sq == mv.to_square or p.piece_type in (chess.PAWN, chess.KING):
            continue
        val = PIECE_VAL[p.piece_type]
        if val < 3 or got >= val - 1:
            continue
        caps = [r for r in b2.legal_moves if r.to_square == sq]
        if not caps:
            continue
        r = min(caps, key=lambda x: PIECE_VAL[b2.piece_type_at(x.from_square)] or 100)
        taker = PIECE_VAL[b2.piece_type_at(r.from_square)] or 100
        if b2.is_attacked_by(me, sq) and taker >= val - 1:
            continue                     # a fair trade, not a piece left hanging
        b3 = b2.copy(stack=False); b3.push(r)
        back = max((PIECE_VAL[b3.piece_type_at(x.to_square)] for x in b3.legal_moves
                    if b3.piece_at(x.to_square) and not b3.is_en_passant(x)), default=0)
        if back >= val:
            return val
    return 0

def _still_down(board, mv, reply_pv):
    """After the opponent's best answers, is the mover still down material (a real sacrifice, not a quick trade)?"""
    me = board.turn
    start = material(board, me) - material(board, not me)
    b = board.copy(stack=False); b.push(mv)
    last_cap = False
    for k, san in enumerate((reply_pv or [])[:10]):
        try:
            m = b.parse_san(san)
        except ValueError:
            break
        cap = b.is_capture(m)
        if k >= 6 and not cap and not last_cap:
            break
        b.push(m)
        last_cap = cap
        if b.is_checkmate():
            return True
    if (material(b, me) - material(b, not me)) - start <= -2:
        return True
    # the piece was left to be taken, and the opponent's best answer is NOT to take it (taking would be worse for him)
    if reply_pv:
        try:
            r = board.copy(stack=False); r.push(mv)
            return r.parse_san(reply_pv[0]).to_square != mv.to_square
        except ValueError:
            return False
    return False

def reclassify(out, start_fen=None, elos=None):
    """Set cls for every move from the stored evaluations (also used to update games analysed by older versions)."""
    prev_fen = start_fen or chess.STARTING_FEN
    for i, m in enumerate(out):
        board = chess.Board(prev_fen)
        prev_fen = m["fen"]
        if m.get("cls") == "book":
            continue
        sign = 1 if m["color"] == "w" else -1
        before, after = m["eval_before"], m["eval"]
        elo = (elos or {}).get(m["color"])
        wb, wa = win_pct(sign * before, elo), win_pct(sign * after, elo)
        is_best = bool(m.get("best_uci")) and m["best_uci"] == m["uci"]
        loss = 0.0 if is_best else max(0.0, wb - wa)
        cls = "best" if is_best else classify(loss, wb, wa)
        if cls == "ok" and loss <= 2:
            cls = "excellent"
        if not is_best and sign * before >= MATE_CP - 50 and not (sign * after >= MATE_CP - 50) and cls == "ok":
            cls = "inaccuracy"          # missed a forced mate
        if cls in ("mistake", "blunder") and i > 0 and out[i - 1]["cls"] in ("mistake", "blunder", "miss") and wa >= 35:
            cls = "miss"                # the opponent erred and this move let the chance go (like chess.com's "Miss")
        try:
            mv = chess.Move.from_uci(m["uci"])
        except ValueError:
            mv = None
        if mv is not None and mv in board.legal_moves and loss <= 2 and wa >= 40 and wb <= 92:
            # a piece left where it can be taken "for free", and it is still the best move (taking it does not pay)
            if wa >= 50 and not board.is_check() and _sacrifice(board, mv):
                cls = "brilliant"
            elif wa >= 50 and not board.is_check() and _left_hanging(board, mv):
                cls = "great"               # left a piece hanging but wins as much back at once - chess.com calls this Great, not Brilliant
            elif is_best and m.get("second") is not None and board.legal_moves.count() > 1 and wa >= 40 and \
                    wb - win_pct(sign * m["second"], elo) >= 12 and \
                    not (i > 0 and board.is_capture(mv) and out[i - 1]["uci"][2:4] == m["uci"][2:4]) and \
                    not (board.piece_at(mv.to_square) and PIECE_VAL[board.piece_type_at(mv.to_square)] >= PIECE_VAL[board.piece_type_at(mv.from_square)]):
                cls = "great"               # the only good move (the second-best is clearly worse), not a plain recapture
            elif i > 0 and is_best and out[i - 1]["cls"] == "blunder" and wa >= 70 and not board.is_check() and \
                    board.piece_type_at(mv.from_square) != chess.KING and win_pct(sign * out[i - 1]["eval_before"], elo) <= 60:
                # punished the opponent's error with a move that is not just taking a loose piece
                cap = board.piece_at(mv.to_square)
                simple = cap is not None and not board.is_attacked_by(not board.turn, mv.to_square)
                if not simple and not (cap is not None and out[i - 1]["uci"][2:4] == m["uci"][2:4]):
                    cls = "great"
        m["cls"], m["loss"] = cls, round(loss, 1)
    return out

def side_stats(out, col):
    ms = [m for m in out if m["color"] == col]
    if not ms:
        return {}
    acc = [max(0, min(100, 103.1668 * math.exp(-0.04354 * m["loss"]) - 3.1669)) for m in ms]
    return {
        "accuracy": round(sum(acc) / len(acc), 1),
        "blunder": sum(m["cls"] == "blunder" for m in ms),
        "mistake": sum(m["cls"] == "mistake" for m in ms),
        "inaccuracy": sum(m["cls"] == "inaccuracy" for m in ms),
        "miss": sum(m["cls"] == "miss" for m in ms),
        "best": sum(m["cls"] in ("best", "book", "great", "brilliant") for m in ms),
        "excellent": sum(m["cls"] == "excellent" for m in ms),
        "great": sum(m["cls"] == "great" for m in ms),
        "brilliant": sum(m["cls"] == "brilliant" for m in ms),
    }

def migrate_classes():
    """Games analysed by an older version: recompute move classes with the current rules (no engine needed)."""
    try:
        with db() as con:
            rows = con.execute("SELECT id, analysis, summary, white_elo, black_elo FROM games WHERE status='done' AND analysis IS NOT NULL").fetchall()
        for r in rows:
            try:
                summ = json.loads(r["summary"] or "{}")
                if summ.get("cls_v", 1) >= CLS_VERSION:
                    continue
                out = reclassify(json.loads(r["analysis"]), summ.get("start_fen"), game_elos(r))
                summ.update(w=side_stats(out, "w"), b=side_stats(out, "b"), cls_v=CLS_VERSION)
                with _db_lock, db() as con:
                    con.execute("UPDATE games SET analysis=?, summary=? WHERE id=?",
                                (json.dumps(out, ensure_ascii=False), json.dumps(summ), r["id"]))
            except Exception:
                traceback.print_exc()
    except Exception:
        traceback.print_exc()

def analyse_game(gid, progress=None):
    with db() as con:
        row = con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
    if not row:
        return
    depth = int(get_settings().get("depth", "16") or 16)
    game = chess.pgn.read_game(io.StringIO(row["pgn"]))
    board = game.board()
    moves = list(game.mainline_moves())
    n = len(moves)
    evals, bests, seconds = [None] * (n + 1), [None] * (n + 1), [None] * (n + 1)
    positions = [board.copy(stack=False)]
    for mv in moves:
        board.push(mv)
        positions.append(board.copy(stack=False))
    # evaluate every position (before each move) + final - from the END back to the start:
    # the engine remembers what it saw in the later positions, so each earlier one is found faster.
    # With several engines, each one takes its own stretch of the game (still walked backwards).
    engines = analysis_engines()
    lock = threading.Lock()
    done = [0]

    def walk(eng, lo, hi):
        for i in range(hi, lo - 1, -1):
            b = positions[i]
            if b.is_game_over():
                outcome = b.outcome()
                evals[i] = (MATE_CP if outcome.winner == chess.WHITE else -MATE_CP) if outcome and outcome.winner is not None else 0
            else:
                d = depth
                nxt = evals[i + 1] if i < n else None
                if nxt is not None and abs(nxt) >= 1000:
                    d = max(10, depth - 4)                     # the game is already decided here - a lighter look is enough
                info = eng.analyse(b, d, 2, 6000)             # 2 lines: also tells whether the best move was the only good one
                evals[i] = info["cp"]
                bests[i] = info.get("pv", [])
                ln = info.get("lines") or []
                seconds[i] = ln[1]["cp"] if len(ln) > 1 else None
            with lock:
                done[0] += 1
                if progress:
                    progress(done[0], n + 1)

    total = n + 1
    k = max(1, min(len(engines), total // 8))       # short games: no point splitting into tiny pieces
    bounds = [round(j * total / k) for j in range(k + 1)]
    if k == 1:
        walk(engines[0], 0, n)
    else:
        errors = []
        def run(j):
            try:
                walk(engines[j], bounds[j], bounds[j + 1] - 1)
            except Exception as e:
                errors.append(e)
        ts = [threading.Thread(target=run, args=(j,), daemon=True) for j in range(k)]
        for t in ts: t.start()
        for t in ts: t.join()
        if errors:
            raise errors[0]
    # build per-move data
    board = game.board()
    out = []
    my = row["my_color"]
    _load_openings()
    book = _BOOK
    in_book = True
    for i, mv in enumerate(moves):
        mover = board.turn
        san = board.san(mv)
        before, after = evals[i], evals[i + 1]
        sign = 1 if mover == chess.WHITE else -1
        elo_m = game_elos(row)["w" if mover == chess.WHITE else "b"]
        wb, wa = win_pct(sign * before, elo_m), win_pct(sign * after, elo_m)
        loss = max(0.0, wb - wa)
        cls = classify(loss, wb, wa)
        best_pv = bests[i] or []
        best_san, pv_san = "", []
        if best_pv:
            tmp = board.copy(stack=False)
            for m in best_pv[:8]:
                if m not in tmp.legal_moves:
                    break
                pv_san.append(tmp.san(m))
                tmp.push(m)
            best_san = pv_san[0] if pv_san else ""
        if best_pv and best_pv[0] == mv:
            cls, loss = "best", 0.0          # playing the engine's top move is never a mistake
        b_chk = board.copy(stack=False); b_chk.push(mv)
        if i < 30 and in_book and b_chk.epd() in book:
            cls, loss = "book", 0.0
        else:
            in_book = False
        # was it a missed mate even if winning % barely moved?
        if sign * before >= MATE_CP - 50 and not (sign * after >= MATE_CP - 50) and cls in ("ok",):
            cls = "inaccuracy"
        tags = []
        if cls in ("mistake", "blunder", "inaccuracy") and best_pv:
            bm = best_pv[0]
            if sign * before >= MATE_CP - 50 and sign * after < MATE_CP - 50:
                tags.append("missed_mate")
            if sign * after <= -(MATE_CP - 50) and sign * before > -(MATE_CP - 50):
                tags.append("allowed_mate")
            if cls != "inaccuracy":
                if board.is_capture(bm) and not board.is_capture(mv):
                    cap = board.piece_at(bm.to_square)
                    if cap and PIECE_VAL[cap.piece_type] >= 3:
                        tags.append("missed_capture")
                if board.gives_check(bm) and not board.gives_check(mv) and "missed_mate" not in tags:
                    tags.append("missed_check")
                if fork_targets(board, bm):
                    tags.append("missed_fork")
                # opponent's best reply after my move
                opp = bests[i + 1] or []
                if opp:
                    b2 = board.copy(stack=False); b2.push(mv)
                    r = opp[0]
                    if r in b2.legal_moves:
                        if b2.is_capture(r):
                            cp_ = b2.piece_at(r.to_square)
                            if cp_ and PIECE_VAL[cp_.piece_type] >= 3:
                                tags.append("hung_piece")
                        if fork_targets(b2, r):
                            tags.append("allowed_fork")
                        if is_discovered(b2, r) or is_discovered(board, bm):
                            tags.append("discovered")
            if len(board.piece_map()) <= 12:
                tags.append("endgame")
        b_after = board.copy(stack=False); b_after.push(mv)
        out.append({
            "ply": i + 1, "san": san, "uci": mv.uci(), "color": "w" if mover == chess.WHITE else "b",
            "fen": b_after.fen(), "eval": after, "eval_before": before,
            "best": best_san, "best_uci": best_pv[0].uci() if best_pv else "", "pv": pv_san,
            "loss": round(loss, 1), "cls": cls, "tags": tags, "second": seconds[i],
        })
        board.push(mv)
    # brilliant / great moves, final classes
    reclassify(out, game.board().fen(), game_elos(row))
    summary = {"w": side_stats(out, "w"), "b": side_stats(out, "b"), "start_fen": game.board().fen(), "depth": depth,
               "cls_v": CLS_VERSION}
    with _db_lock, db() as con:
        con.execute("UPDATE games SET status='done', analysis=?, summary=? WHERE id=?",
                    (json.dumps(out, ensure_ascii=False), json.dumps(summary), gid))

# ---------------------------------------------------------------- worker
class Worker:
    def __init__(self):
        self.q = queue.Queue()
        self.state = {"running": False, "current": None, "done": 0, "total": 0, "ply": 0, "plies": 0, "error": ""}
        threading.Thread(target=self.loop, daemon=True).start()

    def add(self, ids):
        # mark first, then queue - otherwise a fast failure could be overwritten back to 'queued'
        with _db_lock, db() as con:
            con.executemany("UPDATE games SET status='queued' WHERE id=?", [(g,) for g in ids])
        for gid in ids:
            self.state["total"] += 1
            self.q.put(gid)

    def loop(self):
        while True:
            gid = self.q.get()
            self.state.update(running=True, current=gid, ply=0, plies=0)
            t0 = time.time()
            try:
                def prog(a, b):
                    self.state["ply"], self.state["plies"] = a, b
                analyse_game(gid, prog)
                self.state["error"] = ""      # a successful run clears the old error message
                print(f"Analysed {gid} in {time.time() - t0:.0f}s", flush=True)
            except Exception as e:
                traceback.print_exc()
                self.state["error"] = str(e)
                print("Analysis failed:", gid, e, flush=True)
                try:
                    with _db_lock, db() as con:
                        con.execute("UPDATE games SET status='error' WHERE id=?", (gid,))
                except Exception:
                    traceback.print_exc()
            self.state["done"] += 1
            if self.q.empty():
                self.state.update(running=False, current=None, done=0, total=0)

WORKER = None

# ---------------------------------------------------------------- stats
def stats():
    with db() as con:
        rows = con.execute("SELECT * FROM games WHERE my_color!='' ORDER BY end_time").fetchall()
    res = {"games": len(rows), "win": 0, "loss": 0, "draw": 0, "timeouts": 0, "analysed": 0,
           "tags": {}, "openings": {}, "phase": {"opening": 0, "middlegame": 0, "endgame": 0},
           "accuracy_trend": [], "rating_trend": [], "avg": {}}
    acc_sum = acc_n = bl = mi = 0
    tcs = {}
    for r in rows:
        if "chess.com" in (r["id"] or ""):
            tcs[r["time_control"]] = tcs.get(r["time_control"], 0) + 1
    main_tc = max(tcs, key=tcs.get) if tcs else ""
    res["rating_tc"] = main_tc
    for r in rows:
        res[r["my_result"]] = res.get(r["my_result"], 0) + 1
        term = (r["termination"] or "").lower()
        if r["my_result"] == "loss" and ("time" in term):
            res["timeouts"] += 1
        op = r["opening"] or "?"
        o = res["openings"].setdefault(op, {"games": 0, "win": 0, "loss": 0, "draw": 0})
        o["games"] += 1
        if r["my_result"] in ("win", "loss", "draw"):
            o[r["my_result"]] += 1
        elo = r["white_elo"] if r["my_color"] == "white" else r["black_elo"]
        if elo and elo.isdigit() and "chess.com" in (r["id"] or "") and (r["time_control"] or "") == main_tc:
            res["rating_trend"].append({"t": r["end_time"], "v": int(elo)})
        if r["status"] == "done" and r["analysis"]:
            res["analysed"] += 1
            col = "w" if r["my_color"] == "white" else "b"
            summ = json.loads(r["summary"]).get(col, {})
            if summ:
                acc_sum += summ["accuracy"]; acc_n += 1
                bl += summ["blunder"]; mi += summ["mistake"] + summ.get("miss", 0)
                res["accuracy_trend"].append({"t": r["end_time"], "v": summ["accuracy"], "id": r["id"]})
            for m in json.loads(r["analysis"]):
                if m["color"] != col or m["cls"] not in ("mistake", "blunder", "miss"):
                    continue
                for t in m["tags"]:
                    res["tags"][t] = res["tags"].get(t, 0) + 1
                ph = "opening" if m["ply"] <= 24 else ("endgame" if "endgame" in m["tags"] else "middlegame")
                res["phase"][ph] += 1
    if acc_n:
        res["avg"] = {"accuracy": round(acc_sum / acc_n, 1), "blunders_per_game": round(bl / acc_n, 2), "mistakes_per_game": round(mi / acc_n, 2)}
    res["openings"] = sorted([{"name": k, **v} for k, v in res["openings"].items()], key=lambda x: -x["games"])[:15]
    return res

# ---------------------------------------------------------------- explore (free play on the board)
def explore(fen, uci=None, depth=14):
    b = chess.Board(fen)
    san = None
    if uci:
        m = chess.Move.from_uci(uci)
        if m not in b.legal_moves:
            m2 = chess.Move.from_uci(uci + "q")
            if m2 in b.legal_moves:
                m = m2
            else:
                return {"error": "E_ILLEGAL"}
        san = b.san(m)
        b.push(m)
    out = {"fen": b.fen(), "san": san, "legal": [m.uci() for m in b.legal_moves], "over": b.is_game_over()}
    if depth <= 0:
        return out
    if not b.is_game_over():
        info = ENGINE.analyse(b, depth, 1, 15000)
        out["eval"] = info["cp"]
        pv, tmp = [], b.copy(stack=False)
        for m in info.get("pv", [])[:8]:
            pv.append(tmp.san(m)); tmp.push(m)
        out["pv"] = pv
        out["best_uci"] = info["pv"][0].uci() if info.get("pv") else ""
    else:
        o = b.outcome()
        out["eval"] = 0 if not o or o.winner is None else (MATE_CP if o.winner else -MATE_CP)
        out["pv"] = []
    return out

# ---------------------------------------------------------------- opening explorer (Lichess)
EXPLORER = os.environ.get("CA_EXPLORER", "https://explorer.lichess.ovh/")

class ExplorerAuthError(Exception):
    pass

def _lichess_get(url, accept="application/json", auth=True, timeout=20):
    token = get_settings().get("lichess_token", "").strip() if auth else ""
    headers = {"User-Agent": UA, "Accept": accept}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ExplorerAuthError("E_LICHESS_AUTH")
        if e.code == 429:
            raise RuntimeError("E_LICHESS_SLOW")
        raise

def explorer(src, fen, ratings=None):
    if src == "masters":
        url = f"{EXPLORER}masters?fen={quote(fen)}&moves=15&topGames=15"
        max_age = 30 * 86400
    else:
        ratings = ratings or get_settings().get("explorer_ratings", "1000,1200,1400,1600")
        url = (f"{EXPLORER}lichess?variant=standard&fen={quote(fen)}&speeds=blitz,rapid,classical"
               f"&ratings={quote(ratings)}&moves=15&topGames=0&recentGames=12")
        max_age = 7 * 86400
    key = src + "|" + (ratings or "") + "|" + " ".join(fen.split()[:4])
    with db() as con:
        row = con.execute("SELECT v, t FROM explorer_cache WHERE k=?", (key,)).fetchone()
    if row and time.time() - row["t"] < max_age:
        data = json.loads(row["v"])
    else:
        try:
            data = json.loads(_lichess_get(url))
        except ExplorerAuthError:
            raise
        except Exception:
            if not row:
                raise RuntimeError("E_LICHESS_OFFLINE")
            data = json.loads(row["v"])
        with _db_lock, db() as con:
            con.execute("INSERT OR REPLACE INTO explorer_cache VALUES(?,?,?)", (key, json.dumps(data), int(time.time())))
    games = data.get("topGames") or data.get("recentGames") or []
    return {
        "src": src,
        "total": data.get("white", 0) + data.get("draws", 0) + data.get("black", 0),
        "white": data.get("white", 0), "draws": data.get("draws", 0), "black": data.get("black", 0),
        "opening": data.get("opening"),
        "moves": [{"uci": m.get("uci"), "san": m.get("san"), "white": m.get("white", 0), "draws": m.get("draws", 0),
                   "black": m.get("black", 0), "rating": m.get("averageRating")} for m in data.get("moves", [])],
        "games": [{"id": g.get("id"), "winner": g.get("winner"), "year": g.get("year"), "month": g.get("month"),
                   "white": (g.get("white") or {}).get("name"), "white_rating": (g.get("white") or {}).get("rating"),
                   "black": (g.get("black") or {}).get("name"), "black_rating": (g.get("black") or {}).get("rating"),
                   "uci": g.get("uci")} for g in games],
    }

def external_game(src, gid):
    """Fetch a master (or Lichess) game as PGN and return its moves for the board."""
    if not re.fullmatch(r"[A-Za-z0-9]{6,12}", gid or ""):
        return {"error": "E_BAD_ID"}
    with db() as con:
        row = con.execute("SELECT v FROM explorer_cache WHERE k=?", ("pgn|" + gid,)).fetchone()
    if row:
        pgn = row["v"]
    else:
        url = f"{EXPLORER}master/pgn/{gid}" if src == "masters" else f"https://lichess.org/game/export/{gid}?evals=0&clocks=0"
        pgn = _lichess_get(url, "application/x-chess-pgn")
        with _db_lock, db() as con:
            con.execute("INSERT OR REPLACE INTO explorer_cache VALUES(?,?,?)", ("pgn|" + gid, pgn, int(time.time())))
    g = chess.pgn.read_game(io.StringIO(pgn))
    b = g.board()
    moves = []
    for m in g.mainline_moves():
        san = b.san(m); col = "w" if b.turn else "b"; b.push(m)
        moves.append({"san": san, "uci": m.uci(), "color": col, "fen": b.fen()})
    h = g.headers
    return {"pgn": pgn, "start_fen": g.board().fen(), "moves": moves,
            "title": f'{h.get("White","?")} ({h.get("WhiteElo","")}) – {h.get("Black","?")} ({h.get("BlackElo","")}) · {h.get("Result","")}',
            "sub": " · ".join(x for x in (h.get("Event", ""), h.get("Date", "")[:4], h.get("Opening", "")) if x and x != "?")}

_POS = {"sig": None, "idx": {}, "meta": {}}

def _pos_key(fen):
    return " ".join(fen.split()[:4])

def my_positions(fen):
    """Positions index over my own games: which moves I/opponents played here and how it ended."""
    with db() as con:
        sig = tuple(con.execute("SELECT COUNT(*), MAX(rowid) FROM games").fetchone())
        if sig != _POS["sig"]:
            idx, meta = {}, {}
            for r in con.execute("SELECT id, pgn, date, white, black, white_elo, black_elo, my_color, my_result, result FROM games"):
                try:
                    g = chess.pgn.read_game(io.StringIO(r["pgn"]))
                    b = g.board()
                    for m in g.mainline_moves():
                        idx.setdefault(_pos_key(b.fen()), []).append((r["id"], b.san(m), m.uci()))
                        b.push(m)
                    idx.setdefault(_pos_key(b.fen()), []).append((r["id"], None, None))
                except Exception:
                    continue
                meta[r["id"]] = dict(r)
                meta[r["id"]].pop("pgn")
            _POS.update(sig=sig, idx=idx, meta=meta)
    hits = _POS["idx"].get(_pos_key(fen), [])
    moves, games, seen = {}, [], set()
    for gid, san, uci in hits:
        if gid in seen:
            continue
        seen.add(gid)
        g = _POS["meta"][gid]
        res = g["result"]
        if san:
            mv = moves.setdefault(uci, {"uci": uci, "san": san, "white": 0, "draws": 0, "black": 0, "rating": None, "_r": []})
            mv["white" if res == "1-0" else "black" if res == "0-1" else "draws"] += 1
            opp_elo = g["black_elo"] if g["my_color"] == "white" else g["white_elo"]
            if opp_elo:
                mv["_r"].append(int(opp_elo))
        games.append({"id": gid, "date": g["date"], "white": g["white"], "black": g["black"], "white_rating": g["white_elo"],
                      "black_rating": g["black_elo"], "my_result": g["my_result"], "result": res, "next": san, "mine": True})
    out = sorted(moves.values(), key=lambda m: -(m["white"] + m["draws"] + m["black"]))
    for m in out:
        r = m.pop("_r")
        m["rating"] = round(sum(r) / len(r)) if r else None
    games.sort(key=lambda g: g["date"] or "", reverse=True)
    W = sum(m["white"] for m in out); D = sum(m["draws"] for m in out); B = sum(m["black"] for m in out)
    return {"src": "mine", "total": len(games), "white": W, "draws": D, "black": B, "moves": out, "games": games[:40]}

_LINES_GEN = [0]

def validate_position(fen):
    """Check a position built in the setup editor. Fixes castling rights that are impossible."""
    try:
        b = chess.Board(fen)
    except ValueError:
        return {"ok": False, "reason": "fen"}
    b.castling_rights = b.clean_castling_rights()
    b.ep_square = None
    st = b.status()
    for flag, code in ((chess.STATUS_NO_WHITE_KING, "no_white_king"), (chess.STATUS_NO_BLACK_KING, "no_black_king"),
                       (chess.STATUS_TOO_MANY_KINGS, "too_many_kings"), (chess.STATUS_PAWNS_ON_BACKRANK, "pawns_backrank"),
                       (chess.STATUS_OPPOSITE_CHECK, "opposite_check"), (chess.STATUS_TOO_MANY_WHITE_PAWNS, "too_many_pawns"),
                       (chess.STATUS_TOO_MANY_BLACK_PAWNS, "too_many_pawns"), (chess.STATUS_TOO_MANY_WHITE_PIECES, "too_many_pieces"),
                       (chess.STATUS_TOO_MANY_BLACK_PIECES, "too_many_pieces")):
        if st & flag:
            return {"ok": False, "reason": code, "fen": b.fen()}
    return {"ok": True, "fen": b.fen(), "over": b.is_game_over(), "check": b.is_check()}

def engine_lines(fen, depth=18, n=3):
    b = chess.Board(fen)
    if b.is_game_over():
        return {"lines": [], "over": True}
    _LINES_GEN[0] += 1
    gen = _LINES_GEN[0]
    with ENGINE.wait:
        if gen != _LINES_GEN[0]:          # a newer position was requested while we waited
            return {"lines": [], "stale": True}
        info = ENGINE.analyse(b, depth, max(1, min(5, n)), 30000)
    out = []
    for L in info["lines"]:
        tmp, san = b.copy(stack=False), []
        for m in L["pv"][:12]:
            san.append(tmp.san(m)); tmp.push(m)
        out.append({"cp": L["cp"], "san": san, "uci": [m.uci() for m in L["pv"][:12]], "depth": L["depth"]})
    return {"lines": out, "move_no": b.fullmove_number, "turn": "w" if b.turn else "b"}

# ---------------------------------------------------------------- play against the coach
def _parse_move(b, uci):
    m = chess.Move.from_uci(uci)
    if m not in b.legal_moves:
        m = chess.Move.from_uci(uci[:4] + "q")
        if m not in b.legal_moves:
            raise ValueError("E_ILLEGAL")
    return m

def _play_state(b, extra=None):
    out = {"fen": b.fen(), "legal": [m.uci() for m in b.legal_moves], "over": b.is_game_over(claim_draw=True), "check": b.is_check()}
    if out["over"]:
        o = b.outcome(claim_draw=True)
        out["result"] = o.result() if o else "1/2-1/2"
        out["reason"] = o.termination.name.lower() if o else "draw"
    out.update(extra or {})
    return out

def play_engine_move(fen, elo):
    """The coach's move. Strength comes from search depth and from how freely it
    picks among the top engine moves: weaker levels choose worse moves more often."""
    b = chess.Board(fen)
    if b.is_game_over(claim_draw=True):
        return _play_state(b)
    elo = max(400, min(2800, int(elo or 1200)))
    depth = 5 if elo < 900 else 7 if elo < 1300 else 9 if elo < 1700 else 12 if elo < 2100 else 16
    n = 1 if elo >= 2500 else 6
    with ENGINE.wait:
        info = ENGINE.analyse(b, depth, n, 3000)
    lines = [L for L in info.get("lines", []) if L.get("pv")]
    if not lines:
        move = random.choice(list(b.legal_moves))
    else:
        sgn = 1 if b.turn == chess.WHITE else -1
        best = max(sgn * L["cp"] for L in lines)
        temp = max(10.0, (2500 - elo) / 5.0)
        weights = [math.exp(-min(3000, best - sgn * L["cp"]) / temp) for L in lines]
        if len(lines) > 2 and random.random() < max(0.0, (1400 - elo) / 3000.0):
            pick = random.choice(lines[1:])          # a weak player sometimes just misses the point
        else:
            pick = random.choices(lines, weights)[0]
        move = pick["pv"][0]
    san = b.san(move)
    b.push(move)
    return _play_state(b, {"san": san, "uci": move.uci()})

def play_check(fen, uci, lang="he"):
    """Before the player's move is played: is it a serious mistake? If so, say why (without the answer)."""
    b = chess.Board(fen)
    m = _parse_move(b, uci)
    me = b.turn
    sgn = 1 if me == chess.WHITE else -1
    b2 = b.copy(stack=False)
    san = b2.san(m)
    b2.push(m)
    if b2.is_game_over(claim_draw=True):
        return {"ok": True}
    with ENGINE.wait:
        before = ENGINE.analyse(b, 12, 1, 2000)
        if before.get("pv") and before["pv"][0] == m:
            return {"ok": True}
        after = ENGINE.analyse(b2, 12, 1, 2000)
    cb, ca = sgn * before["cp"], sgn * after["cp"]
    drop = win_pct(cb) - win_pct(ca)
    if drop < 15 or ca >= 400:
        return {"ok": True}
    reply = []
    tmp = b2.copy(stack=False)
    for mv in after.get("pv", [])[:6]:
        reply.append(tmp.san(mv)); tmp.push(mv)
    parts = []
    try:
        parts = [q for q in coach._explain_line(b, [san] + reply, me, lang, "reply", context=1)
                 if coach._key_of(q, lang) != "trade"]
        key = next((coach._LESSON.get(coach._key_of(q, lang)) for q in parts if coach._LESSON.get(coach._key_of(q, lang))), None)
    except Exception:
        traceback.print_exc()
        key = None
    T = coach.TXT["en" if lang == "en" else "he"]
    return {"ok": False, "level": "blunder" if drop >= 30 else "mistake", "san": san,
            "hint": coach._join(parts, lang) if parts else "",
            "reply": reply[:1], "rule": T["L"].get(key or "free", ""),
            "before": coach._status(before["cp"], me == chess.WHITE, T), "after": coach._status(after["cp"], me == chess.WHITE, T)}

def play_save(b):
    """Store a finished game against the coach, so it can be reviewed like any other game."""
    import datetime
    g = chess.pgn.Game()
    color = b.get("color", "white")
    me = (get_settings().get("chesscom_user") or get_settings().get("lichess_user") or "Me")
    bot = f"Stockfish {int(b.get('elo', 1200))}"
    g.headers["Event"] = "ShahmatAnalyst - game with the coach"
    g.headers["Site"] = "ShahmatAnalyst"
    g.headers["Date"] = datetime.date.today().strftime("%Y.%m.%d")
    g.headers["White"], g.headers["Black"] = (me, bot) if color == "white" else (bot, me)
    g.headers["WhiteElo" if color != "white" else "BlackElo"] = str(int(b.get("elo", 1200)))
    g.headers["Result"] = b.get("result", "*")
    g.headers["Termination"] = b.get("reason", "")
    node, brd = g, chess.Board()
    for u in b.get("moves", []):
        mv = _parse_move(brd, u)
        node = node.add_variation(mv)
        brd.push(mv)
    gid = "coach:" + str(int(time.time()))
    store_pgn_text(str(g), source="coach", extra={"url": gid, "end_time": int(time.time())})
    res = g.headers["Result"]
    mr = "draw" if res == "1/2-1/2" else "?" if res == "*" else ("win" if (res == "1-0") == (color == "white") else "loss")
    with _db_lock, db() as con:
        con.execute("UPDATE games SET my_color=?, my_result=? WHERE id=?", (color, mr, gid))
    WORKER.add([gid])
    return {"id": gid}

# ---------------------------------------------------------------- Lichess login (OAuth2 with PKCE, no client secret needed)
OAUTH = {}
OAUTH_CLIENT = "shahmatanalyst-app"

def lichess_login_url():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    OAUTH.clear(); OAUTH.update(verifier=verifier, state=state, done=False, error="")
    q = {"response_type": "code", "client_id": OAUTH_CLIENT, "redirect_uri": f"http://127.0.0.1:{PORT}/oauth/callback",
         "code_challenge_method": "S256", "code_challenge": challenge, "state": state, "scope": ""}
    return LICHESS + "/oauth?" + urlencode(q)

def lichess_callback(query):
    q = parse_qs(query)
    if q.get("state", [""])[0] != OAUTH.get("state") or "code" not in q:
        OAUTH["error"] = q.get("error", ["E_OAUTH"])[0]
        return False
    data = urlencode({"grant_type": "authorization_code", "code": q["code"][0], "code_verifier": OAUTH["verifier"],
                      "redirect_uri": f"http://127.0.0.1:{PORT}/oauth/callback", "client_id": OAUTH_CLIENT}).encode()
    req = urllib.request.Request(LICHESS + "/api/token", data=data, headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        tok = json.loads(r.read().decode()).get("access_token", "")
    if not tok:
        OAUTH["error"] = "E_OAUTH"
        return False
    upd = {"lichess_token": tok}
    try:
        req = urllib.request.Request(LICHESS + "/api/account", headers={"User-Agent": UA, "Authorization": "Bearer " + tok})
        with urllib.request.urlopen(req, timeout=20) as r:
            acc = json.loads(r.read().decode())
        upd["lichess_account"] = acc.get("username", "")
        if not get_settings().get("lichess_user"):
            upd["lichess_user"] = acc.get("username", "")
    except Exception:
        traceback.print_exc()
    set_settings(upd)
    if "lichess_user" in upd:
        recolor_games()
    OAUTH["done"] = True
    return True

def lichess_logout():
    tok = get_settings().get("lichess_token", "")
    if tok:
        try:
            req = urllib.request.Request(LICHESS + "/api/token", method="DELETE", headers={"User-Agent": UA, "Authorization": "Bearer " + tok})
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass
    set_settings({"lichess_token": "", "lichess_account": ""})

_UPD = {"t": 0, "data": None}
def check_update():
    if not UPDATE_URL:
        return {"available": False}
    if time.time() - _UPD["t"] > 6 * 3600:
        try:
            _UPD["data"] = http_json(UPDATE_URL)
        except Exception:
            _UPD["data"] = None
        _UPD["t"] = time.time()
    d = _UPD["data"] or {}
    ver = lambda v: tuple(int(x) for x in re.findall(r"\d+", v or "0")[:3])
    return {"available": bool(d) and ver(d.get("version")) > ver(APP_VERSION), **d}

# ---- one-click update: download the new installer and run it silently, then the installer reopens the app ----
_UPD_DL = {"state": "idle", "done": 0, "total": 0, "error": ""}
UPDATE_EXE = re.compile(r"^https://github\.com/" + re.escape(GITHUB_REPO) + r"/releases/[A-Za-z0-9._/-]+\.exe$") if GITHUB_REPO else None

def _update_worker(url):
    import subprocess, tempfile
    try:
        path = os.path.join(tempfile.gettempdir(), "ShahmatAnalyst-Setup.exe")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r, open(path + ".part", "wb") as f:
            _UPD_DL["total"] = int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                _UPD_DL["done"] += len(chunk)
        if _UPD_DL["total"] and _UPD_DL["done"] < _UPD_DL["total"]:
            raise IOError("download incomplete")
        os.replace(path + ".part", path)
        _UPD_DL["state"] = "installing"
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                         close_fds=True, creationflags=flags)
        time.sleep(2)                    # let the page show "installing" before the window closes
        try:
            quit_all_engines()
        except Exception:
            pass
        os._exit(0)
    except Exception as e:
        traceback.print_exc()
        _UPD_DL.update(state="error", error=str(e))

def start_update_install(url):
    """Only an installed (frozen) Windows copy updates itself, and only from this project's own GitHub releases."""
    if not (FROZEN and os.name == "nt" and UPDATE_EXE and UPDATE_EXE.match(url or "")):
        return {"ok": False, "fallback": True}
    if _UPD_DL["state"] in ("downloading", "installing"):
        return {"ok": True}
    _UPD_DL.update(state="downloading", done=0, total=0, error="")
    threading.Thread(target=_update_worker, args=(url,), daemon=True).start()
    return {"ok": True}

SAFE_LINK = re.compile(r"^https://([a-z0-9-]+\.)*(lichess\.org|chess\.com|stockfishchess\.org|github\.com|docs\.google\.com)/")

def open_external(url):
    if SAFE_LINK.match(url or ""):
        webbrowser.open(url)
        return True
    return False

def html_page(title, msg):
    return f"""<!doctype html><meta charset="utf-8"><title>{APP_NAME}</title>
<body style="font-family:Segoe UI,Arial,sans-serif;background:#f2efe8;display:flex;align-items:center;justify-content:center;height:90vh">
<div style="background:#fbfaf6;border:1px solid #ddd6c8;border-radius:12px;padding:30px 40px;text-align:center;max-width:460px">
<div style="font-size:40px">&#9822;</div><h2>{title}</h2><p>{msg}</p></div></body>""".encode("utf-8")

# ---------------------------------------------------------------- http
def game_row(r, full=False):
    d = {k: r[k] for k in ("id", "source", "date", "end_time", "white", "black", "white_elo", "black_elo", "result",
                           "my_color", "my_result", "opening", "time_control", "termination", "status")}
    d["summary"] = json.loads(r["summary"]) if r["summary"] else None
    if full:
        d["pgn"] = r["pgn"]
        d["analysis"] = json.loads(r["analysis"]) if r["analysis"] else None
        if not d["analysis"]:
            g = chess.pgn.read_game(io.StringIO(r["pgn"]))
            b = g.board(); mv = []
            for i, m in enumerate(g.mainline_moves()):
                s = b.san(m); col = "w" if b.turn else "b"; b.push(m)
                mv.append({"ply": i + 1, "san": s, "uci": m.uci(), "color": col, "fen": b.fen()})
            d["moves"] = mv
            d["start_fen"] = g.board().fen()
    return d

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, ctype, cache=False):
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def do_GET(self):
        p = urlparse(self.path).path
        try:
            if p in ("/favicon.ico", "/icon.png"):
                f = os.path.join(RES, "icon.png")
                if not os.path.isfile(f):
                    self.send_response(204); self.end_headers(); return
                self.send_file(f, "image/png")
            elif re.fullmatch(r"/pieces/[a-z0-9-]+/[wb][KQRBNP]\.svg", p):
                f = os.path.join(RES, *p.strip("/").split("/"))
                if os.path.isfile(f):
                    self.send_file(f, "image/svg+xml", cache=True)
                else:
                    self.send_response(404); self.end_headers()
            elif p in ("/", "/index.html"):
                if "mode=window" in self.path:
                    print("Window requested the page:", self.headers.get("User-Agent", "")[:120], flush=True)
                ui = os.path.join(RES, "app.html")
                if not os.path.isfile(ui):          # older file name
                    ui = os.path.join(RES, "index.html")
                self.send_file(ui, "text/html; charset=utf-8")
            elif p == "/oauth/callback":
                he = get_settings().get("lang", "he") != "en"
                try:
                    ok = lichess_callback(urlparse(self.path).query)
                except Exception as e:
                    traceback.print_exc(); ok = False
                if ok:
                    page = html_page("מחובר ל־Lichess ✓" if he else "Connected to Lichess ✓",
                                     "אפשר לסגור את הלשונית הזו ולחזור ל־ShahmatAnalyst." if he else "You can close this tab and go back to ShahmatAnalyst.")
                else:
                    page = html_page("ההתחברות לא הצליחה" if he else "Login failed",
                                     "חזור ל־ShahmatAnalyst ונסה שוב." if he else "Go back to ShahmatAnalyst and try again.")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
            elif p == "/api/ping":
                self.send_json({"app": APP_NAME, "version": APP_VERSION, "pid": os.getpid()})
            elif p == "/api/about":
                self.send_json({"app": APP_NAME, "version": APP_VERSION, "data": DATA, "engine": find_engine() or "",
                                "window": WINDOW_MODE, "update": bool(UPDATE_URL), "source": SOURCE_URL,
                                "feedback": FEEDBACK_URL + (f"?usp=pp_url&{FEEDBACK_VERSION_ENTRY}={quote(APP_VERSION)}" if FEEDBACK_VERSION_ENTRY else "")})
            elif p == "/api/update":
                self.send_json(check_update())
            elif p == "/api/update/progress":
                self.send_json(dict(_UPD_DL))
            elif p == "/api/lichess/status":
                s_ = get_settings()
                self.send_json({"connected": bool(s_.get("lichess_token")), "account": s_.get("lichess_account", ""),
                                "done": OAUTH.get("done", False), "error": OAUTH.get("error", "")})
            elif p == "/api/games":
                with db() as con:
                    rows = con.execute("SELECT * FROM games ORDER BY end_time DESC, added DESC").fetchall()
                self.send_json([game_row(r) for r in rows])
            elif p.startswith("/api/game/"):
                gid = urllib.request.unquote(p[len("/api/game/"):])
                with db() as con:
                    r = con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
                self.send_json(game_row(r, True) if r else {"error": "not found"}, 200 if r else 404)
            elif p.startswith("/api/coach/"):
                gid = urllib.request.unquote(p[len("/api/coach/"):])
                with db() as con:
                    r = con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
                if not r:
                    self.send_json({"error": "not found"}, 404)
                else:
                    self.send_json(coach.report(game_row(r, True), get_settings().get("lang") or "he"))
            elif p == "/api/status":
                self.send_json({**WORKER.state, "engine": find_engine() or "", "engine_dl": ENGINE_DL})
            elif p == "/api/stats":
                self.send_json(stats())
            elif p == "/api/settings":
                self.send_json(get_settings())
            else:
                self.send_json({"error": "not found"}, 404)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)

    def do_POST(self):
        p = urlparse(self.path).path
        try:
            b = self.body()
            if p == "/api/sync":
                self.send_json(sync_all())
            elif p == "/api/check_user":
                self.send_json(check_user(b.get("site"), b.get("user")))
            elif p == "/api/engine/install":
                install_engine_bg()
                self.send_json({"ok": True})
            elif p == "/api/lichess/login":
                url = lichess_login_url()
                webbrowser.open(url)
                self.send_json({"url": url})
            elif p == "/api/lichess/logout":
                lichess_logout()
                self.send_json({"ok": True})
            elif p == "/api/update/install":
                self.send_json(start_update_install(b.get("url", "")))
            elif p == "/api/open":
                self.send_json({"ok": open_external(b.get("url", ""))})
            elif p == "/api/import":
                self.send_json({"added": store_pgn_text(b.get("pgn", ""), "import")})
            elif p == "/api/analyze":
                if not find_engine():
                    self.send_json({"error": "E_NO_ENGINE", "queued": 0})
                    return
                ids = b.get("ids")
                with db() as con:
                    if not ids:
                        ids = [r["id"] for r in con.execute("SELECT id FROM games WHERE status IN ('new','error') ORDER BY end_time DESC")]
                if b.get("force"):
                    with _db_lock, db() as con:
                        con.executemany("UPDATE games SET status='new' WHERE id=?", [(g,) for g in ids])
                WORKER.add(ids)
                self.send_json({"queued": len(ids)})
            elif p == "/api/explorer" and b.get("src") == "mine":
                self.send_json(my_positions(b["fen"]))
            elif p == "/api/explorer":
                try:
                    self.send_json(explorer(b.get("src", "masters"), b["fen"], b.get("ratings")))
                except ExplorerAuthError as e:
                    self.send_json({"error": str(e), "auth": True})
            elif p == "/api/extgame":
                try:
                    self.send_json(external_game(b.get("src", "masters"), b.get("id", "")))
                except ExplorerAuthError as e:
                    self.send_json({"error": str(e), "auth": True})
            elif p == "/api/play/move":
                self.send_json(play_engine_move(b["fen"], b.get("elo", 1200)))
            elif p == "/api/play/check":
                self.send_json(play_check(b["fen"], b["uci"], b.get("lang", "he")))
            elif p == "/api/play/save":
                self.send_json(play_save(b))
            elif p == "/api/lines":
                self.send_json(engine_lines(b["fen"], int(b.get("depth", 18)), int(b.get("n", 3))))
            elif p == "/api/validate":
                self.send_json(validate_position(b.get("fen", "")))
            elif p == "/api/explore":
                self.send_json(explore(b["fen"], b.get("uci"), int(b.get("depth", 14))))
            elif p == "/api/settings":
                before = my_names()
                set_settings(b)
                if my_names() != before:
                    recolor_games()
                self.send_json(get_settings())
            elif p == "/api/shutdown":
                self.send_json({"ok": True})
                threading.Thread(target=lambda: (time.sleep(0.5), quit_all_engines(), os._exit(0)), daemon=True).start()
            elif p == "/api/delete":
                with _db_lock, db() as con:
                    con.execute("DELETE FROM games WHERE id=?", (b.get("id"),))
                self.send_json({"ok": True})
            else:
                self.send_json({"error": "not found"}, 404)
        except urllib.error.URLError as e:
            self.send_json({"error": "E_NET", "detail": str(e)}, 502)
        except Exception as e:
            traceback.print_exc()
            self.send_json({"error": str(e)}, 500)

class Server(ThreadingHTTPServer):
    # Windows: SO_REUSEADDR lets a second copy bind the same port while the old one keeps answering.
    # Old copies then keep serving requests with old code. Exclusive binding prevents that.
    allow_reuse_address = not sys.platform.startswith("win")
    daemon_threads = True

    def server_bind(self):
        import socket
        if sys.platform.startswith("win") and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

def _http(path, data=None, timeout=3):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")

def _ours_on_port():
    """Is an older copy of this program (or of the earlier 'chess analyzer') answering on our port?"""
    for path in ("/api/ping", "/api/status"):
        try:
            d = _http(path)
            if d.get("app") == APP_NAME or "running" in d:
                return True
        except Exception:
            pass
    return False

def take_over_port():
    """Close older running copies of this program. Never touches other programs."""
    for _ in range(10):
        if not _ours_on_port():
            return
        try:
            _http("/api/shutdown", b"{}")
            print("Closed an older running copy.")
        except Exception:
            pass
        time.sleep(1.2)

def start_server():
    global PORT
    take_over_port()
    for attempt in range(6):
        try:
            return Server(("127.0.0.1", PORT), Handler)
        except OSError:
            take_over_port()
            time.sleep(0.8)
    # the port belongs to some other program: use any free port
    srv = Server(("127.0.0.1", 0), Handler)
    PORT = srv.server_address[1]
    return srv

WINDOW_MODE = False
WINDOW_SEEN = threading.Event()

def _window_watchdog(url, secs=15):
    """If the program window never loads the page (WebView2 / pywebview problem), open the normal browser."""
    if not WINDOW_SEEN.wait(secs):
        print("The program window did not open in time - opening the web browser instead.", flush=True)
        webbrowser.open(url)

def main():
    global WORKER, WINDOW_MODE
    if "--fetch-engine" in sys.argv:          # used by the build script
        print(download_engine() or "failed")
        return
    init_db()
    threading.Thread(target=lambda: (dedupe_games(), migrate_classes()), daemon=True).start()
    with _db_lock, db() as con:   # games left 'queued' by a previous run go back to 'new'
        con.execute("UPDATE games SET status='new' WHERE status='queued'")
    WORKER = Worker()
    srv = start_server()
    url = f"http://127.0.0.1:{PORT}/"
    print("=" * 56)
    print(f"  {APP_NAME} {APP_VERSION}")
    print("  Data:  ", DATA)
    print("  Engine:", find_engine() or "not installed yet")
    print("  Open:  ", url)
    print("  Started:", time.strftime("%Y-%m-%d %H:%M:%S"), "pid", os.getpid())
    print("=" * 56)
    webview = None
    if "--browser" not in sys.argv and "--no-browser" not in sys.argv:
        print("Loading the window component...", flush=True)
        try:
            import webview
        except Exception:
            traceback.print_exc()
            webview = None
    if webview:
        WINDOW_MODE = True
        if sys.platform.startswith("win"):
            try:   # own taskbar identity, so Windows shows our icon and not Python's
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ShahmatAnalyst.App")
            except Exception:
                pass
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=_window_watchdog, args=(url,), daemon=True).start()
        try:
            from importlib.metadata import version as _v
            wv = _v("pywebview")
        except Exception:
            wv = "?"
        print("Opening the program window (pywebview", wv, ")", flush=True)
        try:
            print("Creating the window...", flush=True)
            kw = dict(width=1400, height=900, min_size=(720, 520), background_color="#f2efe8", text_select=True)
            try:
                win = webview.create_window(APP_NAME, url + "?mode=window", zoomable=True, **kw)
            except TypeError:                 # older pywebview without these options
                win = webview.create_window(APP_NAME, url + "?mode=window")
            try:
                win.events.shown += lambda *a: (print("Window is shown.", flush=True), WINDOW_SEEN.set())
                win.events.loaded += lambda *a: print("Window finished loading the page.", flush=True)
            except Exception:
                traceback.print_exc()
                WINDOW_SEEN.set()
            # Windows needs a real .ico file here (a PNG crashes the window); elsewhere a PNG is fine
            ico = os.path.join(RES, "icon.ico" if sys.platform.startswith("win") else "icon.png")
            print("Starting the window (needs Microsoft Edge WebView2)...", flush=True)
            try:
                webview.start(icon=ico if os.path.isfile(ico) else None)
            except TypeError:                 # older pywebview without the icon option
                webview.start()
            print("Window closed.", flush=True)
        except Exception:
            traceback.print_exc()
            print("Window failed - using the web browser.", flush=True)
            WINDOW_MODE = False
            WINDOW_SEEN.set()      # stop the watchdog, or the browser opens twice
            webbrowser.open(url)
            srv_thread_wait()
        quit_all_engines()
        os._exit(0)
    print("Opening in the web browser.", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        quit_all_engines()

def srv_thread_wait():
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
