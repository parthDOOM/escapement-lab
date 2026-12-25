"""Runs a share of the checks, one small unit at a time, and keeps every unit that passed.

  units.py KIND K N WORKERS [--done DIR] [--minutes M] [--list]      KIND: core, bmc, proof, teeth, sw, crtl, sdf-CORNER

A unit that passes leaves DIR/<unit>; a later run with the same DIR skips it, so after a failure, a time limit or
a stopped machine only the missing units run. Each unit works in its own copy of the tree. After M minutes the
units still running are stopped (they count as missing). The exit code is 0 only when every unit of the share has passed."""
import argparse, json, os, re, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ap = argparse.ArgumentParser()
ap.add_argument("kind"); ap.add_argument("k", type=int); ap.add_argument("n", type=int); ap.add_argument("workers", type=int)
ap.add_argument("--done", type=Path, default=ROOT / "done"); ap.add_argument("--minutes", type=float, default=330); ap.add_argument("--list", action="store_true")
a = ap.parse_args()
PROOF, TEST = ("src", "formal", "macro"), ("src", "formal", "test", "sw", "isa", "firmware", "contracts", "packages", "protocols", "macro")
SPLIT = {"core": "split_core.py", "bmc": "split_bmc.py"}


def units():
    """(name, weight, directories it needs, working directory, command)"""
    if a.kind in SPLIT:
        r = subprocess.run([sys.executable, SPLIT[a.kind], "nosuch"], cwd=ROOT / "formal", capture_output=True, text=True)
        names, past = re.search(r"\(tasks: ([^)]*)\)", r.stdout + r.stderr)[1].split(), json.loads((ROOT / "lab/weights.json").read_text())[a.kind]
        def weight(t):
            f, _, line = t.rpartition("_")          # a line that has moved: the nearest one of the same file
            near = [(abs(int(p.rpartition("_")[2]) - int(line)), -s) for p, s in past.items()
                    if line.isdigit() and p.rpartition("_")[0] == f and p.rpartition("_")[2].isdigit()]
            return past.get(t) or (-min(near)[1] if near else 600)
        return [(t, weight(t), PROOF, "formal", [sys.executable, "-u", SPLIT[a.kind], "--jobs", "1", "--timeout", "14400", t]) for t in names]
    if a.kind == "proof":                   # the Makefile's formal-props and formal-v2
        s = (ROOT / "Makefile").read_text(); s = "".join(re.findall(r"(?ms)^formal-(?:props|v2):.*?(?=^\n)", s))
        slow = {"isa_regs": 900, "isa_head": 900, "isa_tail": 900, "dg_bmc": 900, "tape_bmc": 300, "bmc": 1500, "base": 1500, "kind2": 900, "lubase": 1500, "lu": 300}
        return [(f"{f}-{t or 'all'}", slow.get(t, 60), PROOF, "formal", ["sby", "-f", f + ".sby", *([t] if t else [])])
                for f, t in dict.fromkeys(re.findall(r"(esc_\w+)\.sby(?::(\w+))?", s))
                if (f, t) != ("esc_line", "bmc")]      # its assertions are proved for every number of cycles by esc_line:kind; to depth 40 it runs past a job's limit
    if a.kind == "sw":
        return [(f.stem, f.stat().st_size // 1000 + 1, (*TEST, "scripts", "fpga"), "sw", [sys.executable, "-m", "pytest", "-q", f"tests/{f.name}"]) for f in sorted((ROOT / "sw/tests").glob("test_*.py"))
                if f.stem != "test_firmware_faults"]                   # (it needs the held-out programs, which are not here)
    if a.kind == "teeth":
        s = (ROOT / "formal/teeth.sh").read_text()
        names = re.findall(r"(?m)^(?:tooth|y10_tooth|ind_tooth|isa_tooth|dg_tooth|ff_tooth|s5_tooth) +([a-z0-9-]+)", s) + re.findall(r'\*" ([a-z0-9-]+) "\*', s)
        return [(t, 70, PROOF, ".", ["bash", "formal/teeth.sh", t]) for t in names]
    runs = {"i2c-measured-50mhz": (18, 20), "i2c-fast-25mhz": (12, 40), "spi-read-mode0-50mhz": (4, 20), "spi-read-mode3-50mhz": (4, 20)}
    if a.kind == "crtl":
        return [(f"{c}-{k}of{n}", 1, TEST, "test/cosim", ["make", "-B", "COCOTB_TEST_MODULES=test_contract_rtl", "COCOTB_RESULTS_FILE=result.xml",
                 f"!CONTRACT_RTL={c}", "!CONTRACT_RTL_SUITE=full", f"!CONTRACT_RTL_SHARD={k}/{n}"]) for c, (n, _) in runs.items() for k in range(n)]
    corner = a.kind.removeprefix("sdf-")
    sdf = ["GATES=yes", "FST=-none"] + ([f"SDF={ROOT}/sdf/tt_um_escapement__{corner}.sdf"] if corner != "zero" else [])
    return [(f"{c}-{k}of{n}", 1, TEST, "test", ["make", "-B", *sdf, "PYTHON=python", "COCOTB_TEST_MODULES=test_contract_pins_full", "COCOTB_RESULTS_FILE=result.xml",
             f"!CLK_NS={q}", f"!CONTRACT_PINS_FULL={c}", f"!CONTRACT_PINS_SHARD={k}/{n}", "!CONTRACT_PINS_OUT=result.json", "!CONTRACT_PINS_NETLIST=gate_level_netlist.v"])
            for c, (n, q) in runs.items() for k in range(n)]


def judge(cwd, log):
    """a simulation: at least one test ran, none failed, and with delays the SDF audit passes"""
    import xml.etree.ElementTree as E
    r = [t for t in E.parse(cwd / "result.xml").getroot().iter("testcase") if not any(x.tag == "skipped" for x in t)]
    bad = sum(any(x.tag in ("failure", "error") for x in t) for t in r)
    if a.kind.startswith("sdf-") and a.kind != "sdf-zero":
        if subprocess.run([sys.executable, "sdf_audit.py", str(log), "sim_build/gl_sdf_prep"], cwd=cwd).returncode:
            return "SDF audit failed"
    return None if r and not bad else f"{len(r)} tests, {bad} failed"


all_units = units()
assert len({u[0] for u in all_units}) == len(all_units)
load, share = [0] * a.n, [[] for _ in range(a.n)]
for u in sorted(all_units, key=lambda u: (-u[1], u[0])):
    i = load.index(min(load)); load[i] += u[1]; share[i].append(u)
mine = share[a.k]
a.done.mkdir(parents=True, exist_ok=True)
todo = [u for u in mine if not (a.done / u[0]).exists()]
print(f"{a.kind} share {a.k} of {a.n}: {len(mine)} of {len(all_units)} units, {len(mine) - len(todo)} passed before, {len(todo)} to run", flush=True)
if a.list:
    print(" ".join(u[0] for u in mine)); sys.exit()
work, logs = ROOT / "work" / f"{a.kind}-{a.k}", ROOT / "logs" / a.kind
logs.mkdir(parents=True, exist_ok=True)
end, lock, running, failed, count = time.monotonic() + 60 * a.minutes, threading.Lock(), set(), [], [0]
queue = list(todo)


def worker():
    while True:
        with lock:
            if not queue or time.monotonic() > end:
                return
            name, _, dirs, cwd, cmd = queue.pop(0)
        w, log, t = work / name, logs / f"{name}.log", time.monotonic()
        shutil.rmtree(w, ignore_errors=True)
        for d in dirs:
            shutil.copytree(ROOT / d, w / d)
        if a.kind.startswith("sdf-"):
            shutil.copy(ROOT / "sdf/gate_level_netlist.v", w / "test/gate_level_netlist.v")
        (w / "tmp").mkdir()
        env = dict(os.environ, PWD=str(w / cwd), TMPDIR=str(w / "tmp"), **dict(c[1:].split("=", 1) for c in cmd if c.startswith("!")))
        with open(log, "w") as f:
            p = subprocess.Popen([c for c in cmd if not c.startswith("!")], cwd=w / cwd, env=env, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        with lock:
            running.add(p)
        try:
            rc = p.wait(max(1, end - time.monotonic())); why = None if rc == 0 else f"exit code {rc}"
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL); p.wait(); why = "stopped at the time limit"
        if why is None and a.kind not in (*SPLIT, "teeth", "proof", "sw"):
            try:
                why = judge(w / cwd, log)
            except Exception as e:
                why = f"no result: {e}"
        s = round(time.monotonic() - t)
        with lock:
            running.discard(p); count[0] += 1
            if why:
                failed.append(name)
            else:
                (a.done / name).write_text(f"{s} s\n")
            print(f"[{count[0]}/{len(todo)}] {'FAIL' if why else 'PASS'} {name} {s} s{': ' + why if why else ''}", flush=True)
            if why:
                print("    " + "\n    ".join(log.read_text(errors="replace").splitlines()[-6:]), flush=True)
        shutil.rmtree(w, ignore_errors=True)


ts = [threading.Thread(target=worker) for _ in range(a.workers)]
[t.start() for t in ts]; [t.join() for t in ts]
missing = [u[0] for u in mine if not (a.done / u[0]).exists()]
print(f"{len(mine) - len(missing)} of {len(mine)} units passed; missing: {' '.join(missing) or 'none'}", flush=True)
sys.exit(bool(missing))
