"""Every clock from 4 to 50 MHz for four firmware programs, share K of N: sweep.py OUT WORKERS K N [PIECES]"""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
OUT, W, K, N = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
KHZ = {"sdi12_sensor": 256, "smbus_host": 1024, "lin_tx": 2048, "can_rx": 2048}   # kHz a piece
pieces = [(s, a, min(a + st - 1, 50000)) for s, st in KHZ.items() for a in range(4000, 50001, st)]


def one(j):
    t, q = monotonic(), OUT / ("%s-%d-%d.json" % j)
    r = subprocess.run([sys.executable, "-m", "escert.band", j[0], "--lo", str(j[1]), "--hi", str(j[2]), "--json", str(q), "--quiet"],
                       cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT / "sw")), capture_output=True, text=True)
    if r.returncode not in (0, 1) or not q.is_file():
        print("ERROR", j, r.stderr[-400:], flush=True)
        return False
    d = json.loads(q.read_text())[0]
    print(f"{j[0]} {j[1]}-{j[2]}: {d['admitted']} accepted, {d['refused']} refused, {len(d['not_checked'])} not CHECKED, {monotonic() - t:.0f}s", flush=True)
    return not d["not_checked"]


OUT = OUT.resolve()
OUT.mkdir(parents=True, exist_ok=True)
mine = pieces[K::N][:int(sys.argv[5]) if len(sys.argv) > 5 else None]
print(len(mine), "of", len(pieces), "pieces", flush=True)
with ThreadPoolExecutor(W) as p:
    ok = list(p.map(one, mine))
print(f"finished: {sum(ok)} of {len(ok)} pieces all CHECKED")
sys.exit(not all(ok))
