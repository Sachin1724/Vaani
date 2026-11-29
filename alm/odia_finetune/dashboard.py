"""dashboard.py -- live monitor for the run_mix.sh pipeline (English clips -> cache -> mix -> train -> eval).
Reads the logs/files the pipeline already writes; touches nothing. Run: python dashboard.py, open http://127.0.0.1:8765
"""
import ast, json, re, subprocess, time, math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import psutil

D = Path(__file__).resolve().parent
EN_TOTAL, MIX_TOTAL = 420, 400
BATCH, ACCUM = 8, 2
# fallback timing when a stage hasn't started yet (measured on this RTX 4050)
SEC_PER_CLIP, SEC_PER_CACHE_ITEM, SEC_PER_UPDATE, SEC_EVAL, SEC_MIX = 26.0, 0.30, 5.0, 150.0, 60.0
STEP_RE = re.compile(r"^(\S+ \S+),\d+ INFO epoch=(\d+) step=(\d+) loss=([\d.]+) elapsed=([\d.]+)s")
_odia_n = None
# reference sentences auto_eval.py speaks (parsed, not imported: importing loads torch)
EVAL_TEXTS = next((ast.literal_eval(n.value) for n in ast.parse((D / "auto_eval.py").read_text(encoding="utf8")).body
                   if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TEXTS"), [])


def read(p, tail=None):
    p = D / p
    if not p.exists(): return ""
    if tail is None: return p.read_text(encoding="utf8", errors="replace")
    with open(p, "rb") as f:  # logs grow large; only read the end
        f.seek(0, 2); f.seek(max(0, f.tell() - tail)); return f.read().decode("utf8", "replace")


def running(name):
    return any(name in " ".join(p.info["cmdline"] or []) for p in psutil.process_iter(["cmdline"]))


def last_lines(text, n=10):
    lines = [s.rstrip() for l in text.splitlines() for s in l.split("\r") if s.strip()]
    bar = re.compile(r"\|\s*\d+/\d+ \[|[its]/[its]\]")  # tqdm frames (and their fragments): keep only the newest
    bars = [l for l in lines if bar.search(l)]
    lines = [l for l in lines if not bar.search(l)][-(n - 1):] + bars[-1:]
    return lines


def train_series(log):
    """steps of the LAST run in a log (step counter resets each run)"""
    runs, cur = [], []
    for l in read(log).splitlines():
        m = STEP_RE.match(l)
        if not m: continue
        step = int(m[3])
        if cur and step <= cur[-1][0]: runs.append(cur); cur = []
        cur.append((step, float(m[4]), float(m[5]), m[1]))
    if cur: runs.append(cur)
    return runs[-1] if runs else []


def thin(pts, n=600):
    k = max(1, math.ceil(len(pts) / n)); return pts[::k] + ([pts[-1]] if len(pts) % k != 1 and pts else [])


def gpu():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4).stdout.strip().split(", ")
        return {"name": out[0], "util": float(out[1]), "mem": float(out[2]), "mem_total": float(out[3]), "temp": float(out[4]),
                "power": float(out[5]) if out[5].replace(".", "").isdigit() else None}
    except Exception:
        return None


def status():
    # whichever pipeline was launched last owns the dashboard
    if (D / "run_indic.log").exists():
        return indic_status()
    if (D / "run_podcast.log").exists():
        return podcast_status()
    return mix_status()


def checkpoints_and_best():
    res = [json.loads(l) for l in read("eval/results.jsonl").splitlines() if l.strip()]
    clone = {}
    for l in read("eval/clone_results.jsonl").splitlines():
        if l.strip():
            r = json.loads(l); clone[r["ckpt"]] = r
    by = {r["ckpt"]: r for r in res}
    t_mix, t_pod = (D / "run_mix.sh").stat().st_mtime, (D / "run_podcast.sh").stat().st_mtime if (D / "run_podcast.sh").exists() else 9e18
    t_iv = (D / "run_indic.sh").stat().st_mtime if (D / "run_indic.sh").exists() else 9e18
    cks = []
    for p in sorted((D / "checkpoints_v2").glob("*.safetensors"), key=lambda p: p.stat().st_mtime):
        r, c, mt = by.get(p.name, {}), clone.get(p.name, {}), p.stat().st_mtime
        cks.append({"name": p.name, "mtime": mt, "gb": p.stat().st_size / 1e9, "cer": r.get("cer"),
                    "snr": r.get("snr"), "floor": r.get("floor"), "capped": r.get("capped"), "rows": r.get("rows", []),
                    "stage": "IndicVoices" if "upd" in p.name and mt > t_iv else "Podcast" if "upd" in p.name and mt > t_pod else "English mix" if "upd" in p.name and mt > t_mix else None,
                    "clone_sim": c.get("sim_ref"), "clone_collapse": c.get("collapse"), "para_cer": c.get("cer")})
    scored = [c for c in cks if c["cer"] is not None and not c["capped"]]
    return cks, (min(scored, key=lambda c: c["cer"])["name"] if scored else None)


def podcast_status():
    now = time.time()
    raw = D / "data/podcasts/raw"
    wavs = [p for p in raw.glob("*.wav") if not (raw / (p.stem + ".webm")).exists()]
    procs = {k: running(k) for k in ("yt_dlp", "prepare_podcasts.py", "precompute_cache.py", "train_odia.py", "auto_eval.py", "clone_eval.py", "run_podcast.sh")}
    prep = read("prepare_pod.log")
    eps = len(re.findall(r"EPISODE \S+ done", prep))
    spk = [ast.literal_eval(l) for l in prep.splitlines() if l.startswith("{'speaker'")]
    pod_n = None
    if (D / "data/manifest_podcast.json").exists():
        pod_n = len(json.load(open(D / "data/manifest_podcast.json", encoding="utf8")))
    pc = read("precompute.log", 200_000)
    hdr = re.findall(r"(\d+) utterances to cache", pc)
    pcm = re.findall(r"(\d+)/(\d+) processed", pc.split("utterances to cache")[-1]) if pod_n and hdr and int(hdr[-1]) == pod_n else []
    m = re.search(r"(\d+) (\d+) (\d+) -> (\d+)", read("run_podcast.log"))
    mix_items = int(m[4]) if m else 4500 + (pod_n or 1500) * 2 + 600
    total_updates = math.ceil(mix_items / BATCH) // ACCUM
    tr = train_series("train_pod.log")
    upd_rate = tr[-1][2] / tr[-1][0] if tr else SEC_PER_UPDATE
    train_done = "Final model saved" in read("train_pod.log", 4000)
    eval_done = "PODCAST STAGE DONE" in read("run_podcast.log")

    def st(done, run): return "done" if done else "running" if run else "pending"
    stages = [
        {"key": "dl", "name": "Download Podcasts", "detail": "5 Odia podcasts · ~4.6 h audio", "state": st(len(wavs) >= 5, procs["yt_dlp"]),
         "done": len(wavs), "total": 5, "unit": "episodes", "rate": 30, "eta": max(0, 5 - len(wavs)) * 30},
        {"key": "prep", "name": "Find Speakers", "detail": f"{len(spk)} speakers · {sum(s['kept_min'] for s in spk):.0f} min kept" if spk else "Diarize, male/female, ASR filter",
         "state": st(pod_n is not None, procs["prepare_podcasts.py"]), "done": eps, "total": 5, "unit": "episodes", "rate": 600, "eta": max(0, 5 - eps) * 600},
        {"key": "cache", "name": "Precompute Cache", "detail": "Speaker embedding + speech tokens", "state": st((D / "data/cache_pod.pt").exists(), procs["precompute_cache.py"]),
         "done": int(pcm[-1][0]) if pcm else 0, "total": pod_n or 1500, "unit": "clips", "rate": SEC_PER_CACHE_ITEM, "eta": 0},
        {"key": "train", "name": "Train 1 Epoch", "detail": f"Odia 4,500 + podcasts ×2 + English 600 = {mix_items:,}",
         "state": st(train_done, procs["train_odia.py"]), "done": tr[-1][0] if tr else (total_updates if train_done else 0), "total": total_updates,
         "unit": "updates", "rate": upd_rate, "eta": max(0, total_updates - (tr[-1][0] if tr else 0)) * upd_rate + (90 if not tr else 0)},
        {"key": "eval", "name": "Evaluate", "detail": "Odia CER + voice-cloning test", "state": st(eval_done, procs["auto_eval.py"] or procs["clone_eval.py"]),
         "done": int(eval_done), "total": 1, "unit": "", "rate": 600, "eta": 600},
    ]
    stages[2]["eta"] = max(0, stages[2]["total"] - stages[2]["done"]) * SEC_PER_CACHE_ITEM + 60
    for s in stages:
        if s["state"] == "done": s["eta"] = 0
    cks, best = checkpoints_and_best()
    active = next((s for s in stages if s["state"] == "running"), None)
    log_for = {"dl": "data/podcasts/download.log", "prep": "prepare_pod.log", "cache": "precompute.log", "train": "train_pod.log", "eval": "eval/clone_eval.log"}
    lf = log_for[active["key"]] if active else "run_podcast.log"
    male = sum(s["speaker"].endswith("_M") for s in spk)
    return {
        "now": now, "pipeline_alive": procs["run_podcast.sh"] or any(procs.values()), "title": "Podcast speakers stage",
        "stages": stages, "eta": sum(s["eta"] for s in stages),
        "data": {"mix_items": mix_items, "seen": min(mix_items, (tr[-1][0] if tr else 0) * BATCH * ACCUM),
                 "parts": [["Odia studio (2 speakers)", 4500, "4,500 of 17,809 clips"],
                           [f"Podcasts ×2 ({len(spk)} speakers: {male} M, {len(spk) - male} F)", (pod_n or 0) * 2, f"{pod_n or 0:,} clips"],
                           ["English (keeps last stage's fix)", 600, "600 of 820 clips"]]},
        "speakers": spk,
        "loss": [[s, l] for s, l, *_ in thin(tr)],
        "loss_prev": [[s, l] for s, l, *_ in thin(train_series("train_mix.log"))],
        "checkpoints": cks, "best": best, "eval_texts": EVAL_TEXTS, "gpu": gpu(),
        "log": {"file": lf, "lines": last_lines(read(lf, 60_000), 12)},
    }


def indic_status():
    now = time.time()
    procs = {k: running(k) for k in ("prepare_indicvoices.py", "precompute_cache.py", "train_odia.py", "auto_eval.py", "clone_eval.py", "run_indic.sh")}
    dl = len(re.findall(r"SHARD \d+ downloaded", read("data/indicvoices/download.log")))
    prep = read("prepare_indic.log")
    shards = len(re.findall(r"SHARD \S+ done", prep))
    fin = re.search(r"INDIC DONE (\d+) clips ([\d.]+) h (\d+) speakers \((\d+) M, (\d+) F\)", prep)
    iv_n = int(fin[1]) if fin else None
    pc = read("precompute.log", 200_000)
    hdr = re.findall(r"(\d+) utterances to cache", pc)
    pcm = re.findall(r"(\d+)/(\d+) processed", pc.split("utterances to cache")[-1]) if iv_n and hdr and int(hdr[-1]) == iv_n else []
    m = re.search(r"(\d+) (\d+) (\d+) -> (\d+)", read("run_indic.log"))
    mix_items = int(m[4]) if m else 4500 + (iv_n or 6000) + 600
    total_updates = math.ceil(mix_items / BATCH) // ACCUM
    tr = train_series("train_indic.log")
    upd_rate = tr[-1][2] / tr[-1][0] if tr else SEC_PER_UPDATE
    train_done = "Final model saved" in read("train_indic.log", 4000)
    eval_done = "INDIC STAGE DONE" in read("run_indic.log")

    def st(done, run): return "done" if done else "running" if run else "pending"
    dl_run = procs["run_indic.sh"] and dl < 4 and not procs["prepare_indicvoices.py"]
    stages = [
        {"key": "dl", "name": "Download IndicVoices", "detail": "4 Odia shards · ~2.1 GB", "state": st(dl >= 4, dl_run),
         "done": dl, "total": 4, "unit": "shards", "rate": 240, "eta": max(0, 4 - dl) * 240},
        {"key": "prep", "name": "Select Clips", "detail": f"{fin[3]} speakers ({fin[4]} M, {fin[5]} F) · {fin[2]} h" if fin else "Human transcripts, ≤3 min per speaker",
         "state": st(fin is not None, procs["prepare_indicvoices.py"]), "done": shards, "total": 4, "unit": "shards", "rate": 120, "eta": max(0, 4 - shards) * 120},
        {"key": "cache", "name": "Precompute Cache", "detail": "Speaker embedding + speech tokens", "state": st((D / "data/cache_indic.pt").exists(), procs["precompute_cache.py"]),
         "done": int(pcm[-1][0]) if pcm else 0, "total": iv_n or 6000, "unit": "clips", "rate": SEC_PER_CACHE_ITEM, "eta": 0},
        {"key": "train", "name": "Train 1 Epoch", "detail": f"Odia 4,500 + IndicVoices + English 600 = {mix_items:,}",
         "state": st(train_done, procs["train_odia.py"]), "done": tr[-1][0] if tr else (total_updates if train_done else 0), "total": total_updates,
         "unit": "updates", "rate": upd_rate, "eta": max(0, total_updates - (tr[-1][0] if tr else 0)) * upd_rate + (90 if not tr else 0)},
        {"key": "eval", "name": "Evaluate", "detail": "Odia CER + voice-cloning test", "state": st(eval_done, procs["auto_eval.py"] or procs["clone_eval.py"]),
         "done": int(eval_done), "total": 1, "unit": "", "rate": 600, "eta": 600},
    ]
    stages[2]["eta"] = max(0, stages[2]["total"] - stages[2]["done"]) * SEC_PER_CACHE_ITEM + 60
    for s in stages:
        if s["state"] == "done": s["eta"] = 0
    cks, best = checkpoints_and_best()
    active = next((s for s in stages if s["state"] == "running"), None)
    log_for = {"dl": "data/indicvoices/download.log", "prep": "prepare_indic.log", "cache": "precompute.log", "train": "train_indic.log", "eval": "eval/clone_eval.log"}
    lf = log_for[active["key"]] if active else "run_indic.log"
    return {
        "now": now, "pipeline_alive": procs["run_indic.sh"] or any(procs.values()), "title": "IndicVoices stage",
        "stages": stages, "eta": sum(s["eta"] for s in stages),
        "data": {"mix_items": mix_items, "seen": min(mix_items, (tr[-1][0] if tr else 0) * BATCH * ACCUM),
                 "parts": [["Odia studio (2 speakers)", 4500, "4,500 of 17,809 clips"],
                           [f"IndicVoices ({fin[3]} speakers)" if fin else "IndicVoices", iv_n or 0, f"{iv_n or 0:,} clips"],
                           ["English (keeps earlier fix)", 600, "600 of 820 clips"]]},
        "speakers": [],
        "loss": [[s, l] for s, l, *_ in thin(tr)],
        "loss_prev": [[s, l] for s, l, *_ in thin(train_series("train_pod.log"))],
        "checkpoints": cks, "best": best, "eval_texts": EVAL_TEXTS, "gpu": gpu(),
        "log": {"file": lf, "lines": last_lines(read(lf, 60_000), 12)},
    }


def mix_status():
    global _odia_n
    now = time.time()
    if _odia_n is None:
        _odia_n = len(json.load(open(D / "data/manifest.json", encoding="utf8")))
    en = sorted((D / "data/en").glob("en_*.wav"), key=lambda p: p.stat().st_mtime)
    mixc = len(list((D / "data/en").glob("mix_*.wav")))
    run_log = read("run_mix.log")
    m = re.search(r"(\d+) (\d+) -> (\d+)", run_log)
    mix_items = int(m[3]) if m else 4500 + (EN_TOTAL + MIX_TOTAL) * 3  # estimate until mix_cache prints it
    total_updates = math.ceil(mix_items / BATCH) // ACCUM
    procs = {k: running(k) for k in ("gen_english.py", "precompute_cache.py", "mix_cache.py", "train_odia.py", "auto_eval.py", "run_mix.sh")}

    # stage 1: English clips (rate from the last 10 clip mtimes)
    recent = [p.stat().st_mtime for p in en[-11:]]
    clip_rate = (recent[-1] - recent[0]) / (len(recent) - 1) if len(recent) > 2 else SEC_PER_CLIP
    gen_done = (D / "data/manifest_mix.json").exists()
    # stage 2: cache (only lines after the newest run header)
    pc = read("precompute.log", 200_000)
    hdr = re.findall(r"(\d+) utterances to cache", pc)
    pc_new = bool(hdr) and int(hdr[-1]) != _odia_n  # the old Odia-only run logged 17,809
    pcm = re.findall(r"(\d+)/(\d+) processed", pc.split("utterances to cache")[-1]) if pc_new else []
    cache_done = (D / "data/cache_new.pt").exists()
    mix_done = (D / "data/cache_mix.pt").exists()
    tr = train_series("train_mix.log")
    upd_rate = tr[-1][2] / tr[-1][0] if tr else SEC_PER_UPDATE
    train_done = "Final model saved" in read("train_mix.log", 4000)
    eval_txt = read("eval/mix_eval.log")
    eval_done = "RESULT" in eval_txt

    def st(done, run):
        return "done" if done else "running" if run else "pending"

    stages = [
        {"key": "gen", "name": "English Clips", "detail": f"{mixc}/{MIX_TOTAL} Odia+English mixes" if mixc else "Stock Chatterbox reads English lines",
         "state": st(gen_done, procs["gen_english.py"]), "done": len(en), "total": EN_TOTAL, "unit": "clips",
         "rate": clip_rate, "eta": 0 if gen_done else max(0, EN_TOTAL - len(en)) * clip_rate + 120},
        {"key": "cache", "name": "Precompute Cache", "detail": "Speaker embedding + speech tokens",
         "state": st(cache_done, procs["precompute_cache.py"]), "done": int(pcm[-1][0]) if pcm else (EN_TOTAL + MIX_TOTAL if cache_done else 0),
         "total": int(pcm[-1][1]) if pcm else EN_TOTAL + MIX_TOTAL, "unit": "items", "rate": SEC_PER_CACHE_ITEM, "eta": 0},
        {"key": "mix", "name": "Mix Dataset", "detail": f"4,500 Odia + new items ×3 = {mix_items:,}",
         "state": st(mix_done, procs["mix_cache.py"]), "done": int(mix_done), "total": 1, "unit": "", "rate": SEC_MIX, "eta": 0 if mix_done else SEC_MIX},
        {"key": "train", "name": "Train 1 Epoch", "detail": "LoRA r16 from best checkpoint (CER 0.071)",
         "state": st(train_done, procs["train_odia.py"]),
         "done": tr[-1][0] if tr else 0, "total": total_updates, "unit": "updates", "rate": upd_rate,
         "eta": max(0, total_updates - (tr[-1][0] if tr else 0)) * upd_rate + (90 if not tr else 0)},
        {"key": "eval", "name": "Evaluate", "detail": "Odia CER, noise floor, SNR",
         "state": st(eval_done, procs["auto_eval.py"]), "done": int(eval_done), "total": 1, "unit": "", "rate": SEC_EVAL, "eta": 0 if eval_done else SEC_EVAL},
    ]
    c = stages[1]
    c["eta"] = 0 if cache_done else max(0, c["total"] - c["done"]) * SEC_PER_CACHE_ITEM + 60
    for s in stages:
        if s["state"] == "done": s["eta"] = 0
    if stages[3]["state"] == "done": stages[3]["done"] = stages[3]["done"] or total_updates

    cks, best = checkpoints_and_best()

    active = next((s for s in stages if s["state"] == "running"), None)
    log_for = {"gen": "gen_en.log", "cache": "precompute.log", "mix": "run_mix.log", "train": "train_mix.log", "eval": "eval/mix_eval.log"}
    return {
        "now": now, "pipeline_alive": procs["run_mix.sh"] or any(procs.values()), "title": "English-mix stage",
        "stages": stages, "eta": sum(s["eta"] for s in stages),
        "data": {"odia": _odia_n, "odia_used": 4500, "english": len(en), "mixed": mixc, "mix_items": mix_items,
                 "seen": min(mix_items, (tr[-1][0] if tr else 0) * BATCH * ACCUM)},
        "loss": [[s, l] for s, l, *_ in thin(tr)],
        "loss_prev": [[s, l] for s, l, *_ in thin(train_series("train_v2.log"))],
        "checkpoints": cks, "best": best, "eval_texts": EVAL_TEXTS, "gpu": gpu(),
        "log": {"file": log_for[active["key"]] if active else "run_mix.log",
                "lines": last_lines(read(log_for[active["key"]] if active else "run_mix.log", 60_000), 12)},
    }


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/status"):
            try: body, ct, code = json.dumps(status()).encode(), "application/json", 200
            except Exception as e: body, ct, code = json.dumps({"error": repr(e)}).encode(), "application/json", 500
        elif self.path in ("/", "/index.html"):
            body, ct, code = (D / "dashboard.html").read_bytes(), "text/html; charset=utf-8", 200
        else:
            body, ct, code = b"not found", "text/plain", 404
        self.send_response(code); self.send_header("Content-Type", ct); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)

    def log_message(self, format, *args): pass


if __name__ == "__main__":
    print("Dashboard: http://127.0.0.1:8765", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), H).serve_forever()
