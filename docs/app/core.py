"""ShahmatAnalyst for the phone - the analysis part of shahmatanalyst.py, run in the browser by Pyodide.
The functions below are copied from shahmatanalyst.py WITHOUT changes - keep them in step with it.
The engine runs in JavaScript (Stockfish WebAssembly); this file turns its numbers into the same
per-move data the desktop program stores, so coach.py can be used as it is."""
import io, json, math, re
import chess, chess.pgn

PIECE_VAL = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}

_OPEN = None
_BOOK = set()   # every position that appears inside a named opening line
def _load_openings():
    global _OPEN
    if _OPEN is not None:
        return _OPEN
    _OPEN = {}
    path = "openings.tsv"
    import os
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


def build(pgn, evals, bests_uci, seconds, my_color, depth):
    """evals/seconds: list per position (n moves + 1), centipawns from White's view; bests_uci: engine line per position.
    Returns (analysis, summary) - the same as the desktop program stores in the database."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    h = game.headers
    row = {"white_elo": h.get("WhiteElo"), "black_elo": h.get("BlackElo"), "my_color": my_color}
    moves = list(game.mainline_moves())
    bests = []
    for lst in bests_uci:
        bests.append([chess.Move.from_uci(u) for u in lst] if lst else None)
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
    return out, summary

def prepare(pgn):
    """Positions (FEN) to give the engine: before every move and the final one, plus the game's info."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    b = game.board()
    fens = [b.fen()]
    over = []
    for m in game.mainline_moves():
        b.push(m)
        fens.append(b.fen())
    res = []
    for f in fens:
        bb = chess.Board(f)
        if bb.is_game_over():
            o = bb.outcome()
            res.append(10000 if o and o.winner == chess.WHITE else -10000 if o and o.winner == chess.BLACK else 0)
        else:
            res.append(None)
    h = dict(game.headers)
    t = classify_opening(game)
    return json.dumps({"fens": fens, "over": res, "headers": h, "opening": t or opening_name(game.headers)})

def run_build(pgn, evals_json, bests_json, seconds_json, my_color, my_result, depth, lang="he"):
    import coach
    out, summ = build(pgn, json.loads(evals_json), json.loads(bests_json), json.loads(seconds_json), my_color, depth)
    rep = coach.report({"analysis": out, "summary": summ, "my_color": my_color, "my_result": my_result}, lang)
    return json.dumps({"analysis": out, "summary": summ, "report": rep}, ensure_ascii=False)

# ---------- for trying your own moves on the board (phone app) ----------
def legal(fen):
    b = chess.Board(fen)
    return json.dumps({m.uci(): b.san(m) for m in b.legal_moves})

def push(fen, uci):
    b = chess.Board(fen)
    m = chess.Move.from_uci(uci)
    san = b.san(m)
    b.push(m)
    return json.dumps({"fen": b.fen(), "san": san})

def san_line(fen, ucis_json):
    b = chess.Board(fen)
    out = []
    for u in json.loads(ucis_json):
        try:
            m = chess.Move.from_uci(u)
        except ValueError:
            break
        if m not in b.legal_moves:
            break
        out.append(b.san(m))
        b.push(m)
    return json.dumps(out)

# ---------- playing against the coach (phone app). The engine runs in JavaScript; Python does the chess and the coach's words ----------
def play_state(fen):
    b = chess.Board(fen)
    out = {"over": b.is_game_over(claim_draw=True), "check": b.is_check()}
    if out["over"]:
        o = b.outcome(claim_draw=True)
        out["result"] = o.result() if o else "1/2-1/2"
        out["reason"] = o.termination.name.lower() if o else "draw"
    return json.dumps(out)

def play_check(fen, uci, before_json, after_json, lang="he"):
    """Like the desktop program: is the player's move a serious mistake? If so, say why (without the answer).
    before/after = the engine's look at the position before and after the move: {"cp": from White's view, "pv": [uci, ...]}"""
    import coach
    b = chess.Board(fen)
    m = chess.Move.from_uci(uci)
    me = b.turn
    sgn = 1 if me == chess.WHITE else -1
    before, after = json.loads(before_json), json.loads(after_json)
    b2 = b.copy(stack=False)
    san = b2.san(m)
    b2.push(m)
    if b2.is_game_over(claim_draw=True):
        return json.dumps({"ok": True})
    cb, ca = sgn * before["cp"], sgn * after["cp"]
    drop = win_pct(cb) - win_pct(ca)
    if drop < 15 or ca >= 400:
        return json.dumps({"ok": True})
    reply = []
    tmp = b2.copy(stack=False)
    for u in (after.get("pv") or [])[:6]:
        try:
            mv = chess.Move.from_uci(u)
        except ValueError:
            break
        if mv not in tmp.legal_moves:
            break
        reply.append(tmp.san(mv)); tmp.push(mv)
    parts, key = [], None
    try:
        parts = [q for q in coach._explain_line(b, [san] + reply, me, lang, "reply", context=1)
                 if coach._key_of(q, lang) != "trade"]
        key = next((coach._LESSON.get(coach._key_of(q, lang)) for q in parts if coach._LESSON.get(coach._key_of(q, lang))), None)
    except Exception:
        pass
    T = coach.TXT["en" if lang == "en" else "he"]
    return json.dumps({"ok": False, "level": "blunder" if drop >= 30 else "mistake", "san": san,
            "hint": coach._join(parts, lang) if parts else "", "reply": reply[:1], "rule": T["L"].get(key or "free", ""),
            "before": coach._status(before["cp"], me == chess.WHITE, T), "after": coach._status(after["cp"], me == chess.WHITE, T)}, ensure_ascii=False)

def play_pgn(moves_json, color, elo, result, reason, me, lang="he"):
    import datetime
    g = chess.pgn.Game()
    bot = ("Coach %d" if lang == "en" else "המאמן %d") % int(elo)
    g.headers["Event"] = "ShahmatAnalyst - game with the coach"
    g.headers["Site"] = "ShahmatAnalyst"
    g.headers["Date"] = datetime.date.today().strftime("%Y.%m.%d")
    g.headers["White"], g.headers["Black"] = (me, bot) if color == "white" else (bot, me)
    g.headers["WhiteElo" if color != "white" else "BlackElo"] = str(int(elo))
    g.headers["Result"] = result
    g.headers["Termination"] = reason
    node, brd = g, chess.Board()
    for u in json.loads(moves_json):
        mv = chess.Move.from_uci(u)
        node = node.add_variation(mv); brd.push(mv)
    return str(g)
