"""auto_loop.py -- overnight supervisor. Keeps train_odia.py running (restarts on exit/crash, resumes from newest
checkpoint), evaluates each new checkpoint on CPU via auto_eval.py, tracks the best by CER, prunes old checkpoints,
writes eval/STATUS.md. Stops at DEADLINE. 'Sounds real' is subjective: this only reports measurable proxies."""
import subprocess, sys, time, json, datetime, psutil
from pathlib import Path
D = Path(__file__).resolve().parent; CK = D / "checkpoints_v2"; EV = D / "eval"; EV.mkdir(exist_ok=True)
DEADLINE = datetime.datetime.now() + datetime.timedelta(hours=float(sys.argv[1]) if len(sys.argv) > 1 else 8)
PY = sys.executable; done = set(); fails = 0
for l in (EV / "results.jsonl").read_text(encoding="utf8").splitlines() if (EV / "results.jsonl").exists() else []:
    done.add(json.loads(l)["ckpt"])

def training():
    return any("train_odia.py" in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"]))

def log(s): print(time.strftime("%H:%M:%S"), s, flush=True)

def status():
    rs = [json.loads(l) for l in (EV / "results.jsonl").read_text(encoding="utf8").splitlines()] if (EV / "results.jsonl").exists() else []
    best = min(rs, key=lambda r: (r["capped"] > 0, r["cer"])) if rs else None
    L = ["# Overnight training status", f"updated {time.strftime('%H:%M:%S')}", f"best: {best and (best['ckpt'], best['cer'], best['floor'], best['snr'], best['ok'])}", "", "| ckpt | CER | floor dB | SNR | capped | ok |", "|---|---|---|---|---|---|"]
    L += [f"| {r['ckpt']} | {r['cer']} | {r['floor']} | {r['snr']} | {r['capped']} | {r['ok']} |" for r in rs]
    (EV / "STATUS.md").write_text("\n".join(L), encoding="utf8"); return best

def prune(best):
    cks = sorted(CK.glob("*.safetensors"), key=lambda p: p.stat().st_mtime)
    for p in cks[:-3]:
        if best and p.name == best["ckpt"]: continue
        if p.name in done: p.unlink()

log(f"supervisor up, deadline {DEADLINE}")
while datetime.datetime.now() < DEADLINE:
    if not training() and (DEADLINE - datetime.datetime.now()).seconds > 1500:
        t0 = time.time(); log("starting training run")
        subprocess.Popen([PY, "train_odia.py"], cwd=D, stdout=open(D / "train_v2.log", "a"), stderr=subprocess.STDOUT)
        time.sleep(90)
        if not training():
            fails += 1; log(f"training died at start ({fails})"); time.sleep(120 * fails)
            if fails >= 5: log("giving up on training"); break
        else: fails = 0
    new = sorted([p for p in CK.glob("*.safetensors") if p.name not in done and time.time() - p.stat().st_mtime > 60], key=lambda p: p.stat().st_mtime)
    if new:
        p = new[-1]  # newest only; skip older unevaluated
        for q in new[:-1]: done.add(q.name)
        log(f"eval {p.name}")
        r = subprocess.run([PY, "auto_eval.py", str(p)], cwd=D, capture_output=True, text=True, encoding="utf8", errors="replace")
        done.add(p.name)
        log([l for l in r.stdout.splitlines() if l.startswith("RESULT")][-1:] or ("eval failed: " + r.stderr[-300:]))
        prune(status())
    else:
        time.sleep(60)
log("deadline reached"); status()
for p in psutil.process_iter(["cmdline"]):
    if "train_odia.py" in " ".join(p.info["cmdline"] or []): p.terminate()
log("training stopped, done")
