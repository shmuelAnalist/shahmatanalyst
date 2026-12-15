"""Check of the phone version's Python on the PC: the same steps the phone does, with the desktop Stockfish."""
import glob, json, os, sys, time
import chess, chess.engine
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import core

PGN = """[White "shmuel_1989"]
[Black "Vyslyk"]
[Result "1-0"]
[WhiteElo "958"]
[BlackElo "1017"]

1. e4 e5 2. Nf3 Nc6 3. d4 f6 4. Bc4 exd4 5. Nxd4 Nxd4 6. Qxd4 c5 7. Qd5 Ne7 8. Qf7# 1-0
"""
exe = (glob.glob(os.path.join(os.environ.get("APPDATA", ""), "ShahmatAnalyst", "engine", "**", "*.exe"), recursive=True) or [None])[0]
print("engine:", exe)
t0 = time.time()
P = json.loads(core.prepare(PGN))
print("positions:", len(P["fens"]), "opening:", P["opening"])
ev, bs, sc = [None] * len(P["fens"]), [None] * len(P["fens"]), [None] * len(P["fens"])
with chess.engine.SimpleEngine.popen_uci(exe) as eng:
    for i in range(len(P["fens"]) - 1, -1, -1):
        if P["over"][i] is not None:
            ev[i] = P["over"][i]; continue
        info = eng.analyse(chess.Board(P["fens"][i]), chess.engine.Limit(depth=12), multipv=2)
        def cp(x):
            s = x["score"].white()
            return (10000 - abs(s.mate())) * (1 if s.mate() > 0 else -1) if s.is_mate() else s.score()
        ev[i] = cp(info[0]); bs[i] = [m.uci() for m in info[0].get("pv", [])]
        sc[i] = cp(info[1]) if len(info) > 1 else None
res = json.loads(core.run_build(PGN, json.dumps(ev), json.dumps(bs), json.dumps(sc), "white", "win", 12, "he"))
print("time: %.1fs" % (time.time() - t0))
print("classes:", " ".join(m["san"] + ":" + m["cls"] for m in res["analysis"]))
print("accuracy:", res["summary"]["w"]["accuracy"], res["summary"]["b"]["accuracy"])
for line in res["report"]["summary"]:
    print(line)
print("moments:", len(res["report"]["moments"]))
print("OK - the phone version's Python works")
input("Enter to close")
