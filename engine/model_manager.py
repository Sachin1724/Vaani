import fnmatch
import os
import re
import shutil
import stat
import threading
from pathlib import Path
from typing import Callable, Optional, List, Dict, Any

# plain HTTP download so partial files grow on disk and progress can be measured
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")


class _Lazy:
    """Imports huggingface_hub on first use so it stays off the startup path."""

    def __getattr__(self, name):
        if name == "constants":
            import huggingface_hub.constants as hfc
            return hfc
        import huggingface_hub as hf
        return getattr(hf, name)


huggingface_hub = _Lazy()


# Standard faster-whisper models table
_MODELS = {
    f"{size}{suffix}": f"Systran/faster-whisper-{size}{suffix}"
    for size in ("tiny", "base", "small", "medium")
    for suffix in ("", ".en")
}
_MODELS.update({
    "distil-large-v3": "Systran/faster-distil-whisper-large-v3",
    "large-v2": "Systran/faster-whisper-large-v2",
    "large-v3": "Systran/faster-whisper-large-v3",
    "parakeet": "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    # AI4Bharat IndicConformer (CC-BY-4.0), sulabhkatiyar's ONNX export with MatMuls quantized to int8
    "odia": "sachinmallick/openflow-odia-asr-int8",
    # AI4Bharat IndicTrans2 Indic->En distilled 200M, CTranslate2 build (MIT); not a speech model
    "odia-en": "adalat-ai/ct2-rotary-indictrans2-indic-en-dist-200M",
    # Indian-accent & podcast fine-tuned Whisper-small (local int8 CTranslate2 build in vaani/models/whisper_small_in_ct2)
    "small-in": "Systran/faster-whisper-small",
    # Qwen2.5-1.5B-Instruct (Apache-2.0), int8 CTranslate2 build: voice edits and meeting notes
    "writer": "jncraton/Qwen2.5-1.5B-Instruct-ct2-int8",
    "mira": "jncraton/Qwen2.5-1.5B-Instruct-ct2-int8",
})

# OpenVINO IR builds for the Intel NPU engine ("base-ov" -> OpenVINO/whisper-base-int8-ov)
_MODELS.update({f"{size}-ov": f"OpenVINO/whisper-{size}-int8-ov" for size in ("tiny", "base", "small", "medium")})
_MODELS["distil-large-v3-ov"] = "OpenVINO/distil-whisper-large-v3-int8-ov"

_PATTERNS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
_OV_PATTERNS = ["*.xml", "*.bin", "*.json"]
_PARAKEET_PATTERNS = ["encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"]
_ODIA_PATTERNS = ["or/model.onnx", "or/vocab.json", "or/lm.npz"]
TRANSLATOR_DIR = "indic-en-200m-ct2/ctranslate2_model"
_TRANSLATOR_PATTERNS = [TRANSLATOR_DIR + "/*", TRANSLATOR_DIR + "/vocab/*"]


def _patterns(name: str) -> List[str]:
    if name.endswith("-ov"):
        return _OV_PATTERNS
    if name == "odia":
        return _ODIA_PATTERNS
    if name == "odia-en":
        return _TRANSLATOR_PATTERNS
    if name in ("writer", "mira"):
        return ["config.json", "generation_config.json", "model.bin", "tokenizer.json", "tokenizer_config.json", "vocabulary.json"]
    return _PARAKEET_PATTERNS if name == "parakeet" else _PATTERNS


def _weights_file(name: str) -> str:
    """The big file whose presence and size proves a download finished."""
    if name.endswith("-ov"):
        return "openvino_encoder_model.bin"
    if name == "odia":
        return "or/model.onnx"
    if name == "odia-en":
        return TRANSLATOR_DIR + "/model.bin"
    return "encoder.int8.onnx" if name == "parakeet" else "model.bin"

# Accurate offline known sizes for fallback progress calculation (in bytes)
_KNOWN_SIZES: Dict[str, int] = {
    "tiny": 78_203_619,
    "tiny.en": 78_090_594,
    "base": 147_882_941,
    "base.en": 147_769_510,
    "small": 486_212_372,
    "small-in": 256_480_000,
    "small.en": 486_098_798,
    "medium": 1_530_571_735,
    "medium.en": 1_530_457_748,
    "distil-large-v3": 1_510_000_000,
    "large-v2": 3_090_000_000,
    "large-v3": 3_090_000_000,
    "parakeet": 670_478_772,
    "odia": 209_792_458,  # with the 12.7 MB word LM
    "odia-en": 856_259_538,
    "writer": 1_558_000_000,
    "mira": 1_558_000_000,
}

MODEL_METADATA = [
    {
        "id": "base",
        "name": "Base (Multilingual)",
        "description": "Recommended: fast & accurate for English, Hinglish & Indian English (~141 MB)",
        "speed": "Fast (1.2x)",
        "accuracy": "High",
        "recommended": True,
    },
    {
        "id": "tiny",
        "name": "Tiny (Multilingual)",
        "description": "Ultra-lightweight, minimal memory footprint (~75 MB)",
        "speed": "Ultra-Fast (3.5x)",
        "accuracy": "Good",
        "recommended": False,
    },
    {
        "id": "small-in",
        "name": "Small · Indian English (Vaani Trained)",
        "description": "Fine-tuned on AI4Bharat Svarah (19 states) + Raj Shamani & Indian podcasts (~245 MB)",
        "speed": "Fast (1.2x)",
        "accuracy": "Indian Optimized",
        "recommended": False,
    },
    {
        "id": "small",
        "name": "Small (Multilingual)",
        "description": "Enhanced vocabulary recognition for heavy accents & mixed code (~464 MB)",
        "speed": "Moderate (0.8x)",
        "accuracy": "Very High",
        "recommended": False,
    },
    {
        "id": "medium",
        "name": "Medium (Multilingual)",
        "description": "Maximum transcription fidelity across technical & medical jargon (~1.46 GB)",
        "speed": "Heavy (0.4x)",
        "accuracy": "State-of-the-art",
        "recommended": False,
    },
    {
        "id": "distil-large-v3",
        "name": "Distil Large v3 (English)",
        "description": "Near Large-v3 English accuracy at 2x speed for NVIDIA GPUs (~1.51 GB)",
        "speed": "Fast on GPU",
        "accuracy": "Very High (English)",
        "recommended": False,
    },
    {
        "id": "large-v3",
        "name": "Large v3 (Multilingual)",
        "description": "Highest accuracy for Indian accents & multilingual speech on GPU (~3.09 GB)",
        "speed": "GPU Recommended",
        "accuracy": "Highest",
        "recommended": False,
    },
    {
        "id": "parakeet",
        "name": "Parakeet V3 (CPU)",
        "description": "Fast on computers without a GPU. English + 24 European languages; others use Whisper (~640 MB)",
        "speed": "Fast on CPU",
        "accuracy": "Very High",
        "recommended": False,
    },
    {
        "id": "odia",
        "name": "Odia (AI4Bharat IndicConformer)",
        "description": "Native Odia speech-to-text in Odia script. Used when the language is Odia; others use Whisper (~190 MB)",
        "speed": "Fast",
        "accuracy": "High (Odia)",
        "recommended": False,
    },
    {
        "id": "writer",
        "name": "Writing model (Qwen2.5 1.5B)",
        "description": "Not a speech model: AI polish, voice edits and meeting notes. Turn on Voice edits to use it (~1.45 GB)",
        "speed": "~1 s per edit",
        "accuracy": "Writing",
        "recommended": False,
    },
]


CAPSULE_SPEECH_MODELS = [
    ("small-in", "Small · Indian EN", "245 MB"),
    ("base", "Base · Balanced", "141 MB"),
    ("tiny", "Tiny · Fastest", "75 MB"),
    ("small", "Small · Accurate", "464 MB"),
    ("medium", "Medium · Best", "1.46 GB"),
    ("distil-large-v3", "Distil Large v3 · EN", "1.51 GB"),
    ("large-v3", "Large v3 · Max", "3.09 GB"),
    ("parakeet", "Parakeet V3 · CPU", "640 MB"),
    ("odia", "Odia · IndicConformer", "190 MB"),
]


def _repo(name: str) -> str:
    if re.match(r".*/.*", name):
        return name
    repo = _MODELS.get(name)
    if repo is None:
        raise ValueError(f"Unknown model '{name}'")
    return repo


def sanitize_cache_symlinks(model_dir: Path):
    """
    On Windows, symlinks in HF cache can trigger:
    [WinError 448] The path cannot be traversed because it contains an untrusted mount point.
    Replacing symlinks with standard files prevents Windows NTFS untrusted mount point traversal blocks.
    """
    if os.name != "nt":
        return
    try:
        snapshots = model_dir / "snapshots"
        if not snapshots.is_dir():
            return
        for snap in snapshots.iterdir():
            if not snap.is_dir():
                continue
            # every folder, not only the top: the Odia model keeps its files in or/, and a symlink left
            # there reads as "weights not verified" after every download
            for folder, _dirs, files in os.walk(str(snap)):
                for fname in files:
                    item = Path(folder) / fname
                    try:
                        if item.is_symlink():
                            target = os.readlink(str(item))
                            abs_target = os.path.normpath(os.path.join(folder, target))
                            if os.path.isfile(abs_target):
                                # copy aside then swap in: UI and engine processes both run this at boot, and a
                                # remove-then-copy interrupted midway left a 0-byte model.bin (re-download forever)
                                tmp = f"{item}.{os.getpid()}.tmp"
                                shutil.copyfile(abs_target, tmp)
                                os.replace(tmp, str(item))
                    except OSError:
                        pass
    except Exception:
        pass


def sanitize_all_cached_models():
    """Sanitizes all cached model snapshots on Windows to eliminate untrusted mount points."""
    if os.name != "nt":
        return
    try:
        hub_cache = Path(huggingface_hub.constants.HF_HUB_CACHE)
        if not hub_cache.is_dir():
            return
        for folder in hub_cache.iterdir():
            if folder.is_dir() and folder.name.startswith("models--"):
                sanitize_cache_symlinks(folder)
    except Exception:
        pass


def get_model_cache_dir(name: str) -> Path:
    """Return the Path to the Hugging Face hub model cache folder."""
    repo = _repo(name)
    hub_cache = Path(huggingface_hub.constants.HF_HUB_CACHE)
    return hub_cache / ("models--" + repo.replace("/", "--"))


_LOCAL_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
_USER_MODELS_DIR = Path.home() / ".vaani" / "models"

_CUSTOM_MODEL_SUBDIRS: Dict[str, str] = {
    "small-in": "whisper_small_in_ct2",
    "mira": "mira_v2_ct2_int8",
    "mira-v2": "mira_v2_ct2_int8",
    "mira-in": "mira_in_ct2_int8",
}

_GITHUB_RELEASES: Dict[str, str] = {
    "small-in": "https://github.com/Sachin1724/Vaani/releases/download/v1.6.0/whisper-small-in-ct2.zip",
    "mira": "https://github.com/Sachin1724/Vaani/releases/download/v1.6.0/mira-in-ct2-int8.zip",
    "mira-in": "https://github.com/Sachin1724/Vaani/releases/download/v1.6.0/mira-in-ct2-int8.zip",
}


def _custom_model_dirs(name: str) -> List[Path]:
    sub = _CUSTOM_MODEL_SUBDIRS.get(name)
    if not sub:
        return []
    subs = [sub, "mira_in_ct2_int8"] if name == "mira" else [sub]
    return [d / s for s in subs for d in (_LOCAL_MODELS_DIR, _USER_MODELS_DIR)]


def cached_path(name: str) -> Optional[str]:
    """Local model folder if already completely downloaded, else None."""
    for candidate in _custom_model_dirs(name):
        model_bin = candidate / _weights_file(name)
        if model_bin.is_file() and model_bin.stat().st_size > 5_000_000:
            return str(candidate)

    model_dir = get_model_cache_dir(name)
    sanitize_cache_symlinks(model_dir)

    try:
        # First check fast snapshot_download in local-only mode
        path = huggingface_hub.snapshot_download(_repo(name), local_files_only=True, allow_patterns=_patterns(name))
        model_bin = os.path.join(path, _weights_file(name))
        try:
            if os.path.isfile(model_bin) and os.path.getsize(model_bin) > 5_000_000:
                return path
        except OSError:
            pass
    except Exception:
        pass

    # Direct filesystem fallback: inspect snapshots folder
    try:
        snapshots_dir = model_dir / "snapshots"
        if snapshots_dir.is_dir():
            for snap in snapshots_dir.iterdir():
                try:
                    if snap.is_dir():
                        model_bin = snap / _weights_file(name)
                        try:
                            if os.path.isfile(str(model_bin)) and os.path.getsize(str(model_bin)) > 5_000_000:
                                return str(snap)
                        except OSError:
                            pass
                except OSError:
                    pass
    except Exception:
        pass
    return None


def variants(name: str) -> List[str]:
    """A library id and its English-only twin ('base' -> ['base', 'base.en']); both count as that model."""
    clean = name.replace(".en", "")
    twin = f"{clean}.en"
    return [clean, twin] if twin in _MODELS else [clean]


def any_cached_path(name: str) -> Optional[str]:
    """Like cached_path, but accepts the other variant of the same size (base <-> base.en)."""
    for v in sorted(variants(name), key=lambda v: v != name):
        p = cached_path(v)
        if p:
            return p
    return None


def is_model_downloaded(name: str) -> bool:
    """True if model weights (either variant) exist on disk and are non-empty."""
    try:
        return any_cached_path(name) is not None
    except Exception:
        return False


active_device = "cpu"  # set by Transcriber on load; the NPU engine uses its own "-ov" model builds


def is_ready(name: str) -> bool:
    """Downloaded for the engine that is running now (Model Library and capsule badges)."""
    if active_device == "npu" and name not in ("parakeet", "odia", "writer"):
        return cached_path(name.replace(".en", "") + "-ov") is not None
    return is_model_downloaded(name)


def list_downloaded_models() -> List[str]:
    """Speech model IDs ready in the local disk cache (the transcriber picks fallbacks from these)."""
    downloaded: List[str] = []
    for m in MODEL_METADATA:
        mid = str(m["id"])
        if mid != "writer" and is_model_downloaded(mid):
            downloaded.append(mid)
    return downloaded



def get_model_disk_size(name: str) -> int:
    """Calculate total bytes occupied on disk by this model (custom local dirs or HF cache)."""
    for candidate in _custom_model_dirs(name):
        if candidate.is_dir():
            return _dir_size(candidate)
    return sum(_dir_size(get_model_cache_dir(v)) for v in variants(name))


def _dir_size(model_dir: Path) -> int:
    if not model_dir.exists():
        return 0
    total = 0
    try:
        for root, _, files in os.walk(model_dir):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
    except Exception:
        pass
    return total


def format_size_mb(size_bytes: int) -> str:
    """Format bytes into friendly MB string."""
    if size_bytes <= 0:
        return "0 MB"
    if size_bytes >= 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def clean_incomplete_downloads(name: Optional[str] = None):
    """Clean up stale .incomplete or lock files to prevent stuck download loops."""
    targets = [name] if name else list(_MODELS.keys())
    for target in targets:
        try:
            model_dir = get_model_cache_dir(target)
            if not model_dir.exists():
                continue
            blobs_dir = model_dir / "blobs"
            if blobs_dir.exists():
                for f in blobs_dir.iterdir():
                    if f.name.endswith(".incomplete") or f.name.endswith(".lock"):
                        try:
                            f.unlink(missing_ok=True)
                        except OSError:
                            pass
        except Exception:
            pass


def _remove_readonly(func, path, excinfo):
    """Windows error handler for shutil.rmtree on read-only files."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


def delete_model(name: str) -> bool:
    """Safely delete model cache (custom local dirs + HF variants) from disk."""
    ok = True
    for candidate in _custom_model_dirs(name):
        try:
            if candidate.exists():
                shutil.rmtree(str(candidate), onerror=_remove_readonly)
                ok = ok and not candidate.exists()
        except Exception as e:
            print(f"[Vaani] Failed to delete local model {candidate}: {e}")
            ok = False
    ov = f"{name.replace('.en', '')}-ov"
    for v in variants(name) + ([ov] if ov in _MODELS else []):  # the NPU build goes with it
        try:
            model_dir = get_model_cache_dir(v)
            if model_dir.exists():
                shutil.rmtree(str(model_dir), onerror=_remove_readonly)
                ok = ok and not model_dir.exists()
        except Exception as e:
            print(f"[Vaani] Failed to delete model {v}: {e}")
            ok = False
    return ok


def list_available_models(active_model: str = "base") -> List[Dict[str, Any]]:
    """Return model library listing with status, size on disk, and active state."""
    active_clean = active_model.replace(".en", "").lower()
    res = []
    for meta in MODEL_METADATA:
        m_id = str(meta["id"])
        is_dl = is_ready(m_id)
        disk_bytes = get_model_disk_size(m_id) if is_dl else 0
        expected_bytes = _KNOWN_SIZES.get(m_id, 0)

        is_active = (active_clean == m_id or active_clean.startswith(m_id))

        res.append({
            "id": m_id,
            "name": meta["name"],
            "description": meta["description"],
            "speed": meta["speed"],
            "accuracy": meta["accuracy"],
            "recommended": meta["recommended"],
            "is_downloaded": is_dl,
            "is_active": is_active,
            "disk_bytes": disk_bytes,
            "disk_size_str": format_size_mb(disk_bytes if is_dl else expected_bytes),
            "expected_size_str": format_size_mb(expected_bytes),
        })
    return res


def _total_bytes(repo: str, model_name: str = "") -> int:
    """Determine expected total bytes, with reliable offline fallback."""
    clean_name = model_name.replace(".en", "")
    known = _KNOWN_SIZES.get(model_name) or _KNOWN_SIZES.get(clean_name)
    try:
        info = huggingface_hub.HfApi().model_info(repo, files_metadata=True)
        api_total = sum(
            f.size or 0 for f in info.siblings
            if any(fnmatch.fnmatch(f.rfilename, p) for p in _patterns(model_name))
        )
        if api_total > 5_000_000:
            return api_total
    except Exception:
        pass
    return known or 147_882_941


def _blob_bytes(repo: str) -> int:
    """Bytes on disk for this repo, including in-flight .incomplete files."""
    blobs = Path(huggingface_hub.constants.HF_HUB_CACHE) / ("models--" + repo.replace("/", "--")) / "blobs"
    try:
        return sum(f.stat().st_size for f in blobs.iterdir() if f.is_file())
    except OSError:
        return 0


def _download_github_zip(name: str, url: str, on_progress: Optional[Callable[[int], None]] = None, force: bool = False) -> str:
    """Download and extract a custom fine-tuned model archive from GitHub Releases into ~/.vaani/models/."""
    import urllib.request
    import zipfile

    if force:
        delete_model(name)

    sub = _CUSTOM_MODEL_SUBDIRS[name]
    dest = _USER_MODELS_DIR / sub
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = dest.parent / f"{sub}.zip.part"

    if on_progress:
        try:
            on_progress(0)
        except Exception:
            pass

    req = urllib.request.Request(url, headers={"User-Agent": "Vaani-ModelManager/1.6"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        total = int(resp.headers.get("Content-Length") or _KNOWN_SIZES.get(name, 0))
        got = 0
        last = 0
        with open(tmp_zip, "wb") as out:
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                got += len(chunk)
                if total > 0 and on_progress:
                    pct = min(95, int(got * 95 / total))
                    if pct != last:
                        last = pct
                        try:
                            on_progress(pct)
                        except Exception:
                            pass

    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(tmp_zip, "r") as zf:
        for member in zf.infolist():
            target = (dest_resolved / member.filename).resolve()
            if not str(target).startswith(str(dest_resolved)):
                raise RuntimeError(f"Unsafe path in release archive: {member.filename}")
        zf.extractall(dest_resolved)
    tmp_zip.unlink(missing_ok=True)

    verified_path = cached_path(name)
    if not verified_path:
        raise RuntimeError(f"GitHub model download for {name} finished but weights were not verified.")
    if on_progress:
        try:
            on_progress(100)
        except Exception:
            pass
    return verified_path


CANCEL_FILE = Path.home() / ".vaani" / "cancel_download"


class DownloadCancelled(RuntimeError):
    """The user pressed Cancel on a download."""


def request_cancel():
    """Asks the running download, in this process or the engine's, to stop (it checks every 0.2 s)."""
    try:
        CANCEL_FILE.parent.mkdir(parents=True, exist_ok=True)
        CANCEL_FILE.write_text("1", encoding="utf-8")
    except OSError:
        pass


def _cancel_requested() -> bool:
    return CANCEL_FILE.exists()


def _clear_cancel():
    try:
        CANCEL_FILE.unlink()
    except OSError:
        pass


def _snapshot_worker(repo, patterns, force):
    """Runs in its own process, so Cancel can stop a download the hub library cannot interrupt."""
    huggingface_hub.snapshot_download(repo, allow_patterns=patterns, force_download=force, resume_download=True)


def download(name: str, on_progress: Optional[Callable[[int], None]] = None, force: bool = False) -> str:
    """
    Downloads a model, reporting overall percent (0-100).
    Supports fine-tuned GitHub Release models (small-in, mira) and HuggingFace Hub models.
    """
    if name in _GITHUB_RELEASES:
        return _download_github_zip(name, _GITHUB_RELEASES[name], on_progress=on_progress, force=force)
    repo = _repo(name)
    total = _total_bytes(repo, model_name=name)

    if force:
        clean_incomplete_downloads(name)
        delete_model(name)

    base = 0 if force else _blob_bytes(repo)
    done_evt = threading.Event()

    def poll():
        last = -1
        while not done_evt.wait(0.20):
            if total > 0:
                current = _blob_bytes(repo)
                # Ensure monotonic progress
                pct = max(0, min(99, int((current - base) * 100 / total)))
                if pct != last and on_progress:
                    last = pct
                    try:
                        on_progress(pct)
                    except Exception:
                        pass

    if on_progress:
        try:
            on_progress(0)
        except Exception:
            pass
        threading.Thread(target=poll, daemon=True).start()

    _clear_cancel()  # a Cancel from an earlier download never stops this one
    try:
        import multiprocessing as mp
        if mp.current_process().daemon:
            # the engine process may not start children: download here; Cancel stops the engine instead
            huggingface_hub.snapshot_download(repo, allow_patterns=_patterns(name), force_download=force,
                                              resume_download=True)
        else:
            proc = mp.get_context("spawn").Process(target=_snapshot_worker, args=(repo, _patterns(name), force),
                                                   daemon=True, name="vaani-download")
            proc.start()
            while proc.is_alive():
                proc.join(0.2)
                if _cancel_requested():
                    proc.terminate()
                    proc.join(3)
                    _clear_cancel()
                    clean_incomplete_downloads(name)
                    raise DownloadCancelled(f"Download of {name} cancelled")
            if proc.exitcode not in (0, None):
                raise RuntimeError(f"Model download for {name} stopped (exit {proc.exitcode}).")
    finally:
        done_evt.set()
    sanitize_cache_symlinks(get_model_cache_dir(name))

    # Validate that model.bin exists and has valid size
    verified_path = cached_path(name)
    if not verified_path:
        clean_incomplete_downloads(name)
        raise RuntimeError(f"Model download for {name} finished but weights were not verified.")

    if on_progress:
        try:
            on_progress(100)
        except Exception:
            pass

    return verified_path
