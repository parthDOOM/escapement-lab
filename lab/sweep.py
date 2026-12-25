"""Every clock from 4 to 50 MHz for every firmware program with a CLK_KHZ, share K of N: sweep.py OUT WORKERS K N [PIECES]"""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
OUT, W, K, N = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
LONG = {"sdi12_sensor": 256, "smbus_host": 1024, "lin_tx": 2048, "can_rx": 2048}   # kHz a piece
STEP = {"hd44780": 8192, "ws2812_lu": 8192, "modbus_full": 16384, "mil1553_rt": 8192, "em4100_tag": 8192, "cec": 16384, "usb_hid": 8192,
        "usbpd_tx": 8192, "eth_rx": 8192}
names = sorted(p.stem for p in (ROOT / "firmware").glob("*.asm") if "CLK_KHZ" in p.read_text(encoding="utf-8"))
pieces = [(s, a, min(a + st - 1, 50000)) for s in sorted(names, key=lambda s: (s not in LONG, s not in STEP, s))
          for st in [LONG.get(s) or STEP.get(s, 46001)] for a in range(4000, 50001, st)]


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
print(len(mine), "of", len(pieces), "pieces;", len(names), "programs", flush=True)
with ThreadPoolExecutor(W) as p:
    ok = list(p.map(one, mine))
print(f"finished: {sum(ok)} of {len(ok)} pieces all CHECKED")
sys.exit(not all(ok))
