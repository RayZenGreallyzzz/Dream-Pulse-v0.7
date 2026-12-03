"""Local RVC v2 fine-tuning runner for ONE approved Dream Pulse identity.

Silero stays the text-to-speech front end. This optional neural converter is
trained outside Android; its mobile export is a separate unverified step.
No downloads, no GitHub uploads, no public reference audio. Uses the upstream
RVC documented train/ CLI layout; other checkout layouts fail explicitly.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import wave

VOICES = ("dream_ref_hello", "dream_ref_calm", "dream_ref_weather", "dream_ref_long")

def duration(folder):
    files = sorted(folder.glob("*.wav"))
    if not files:
        raise ValueError(f"No approved WAV clips: {folder}")
    total = 0.0
    for file in files:
        with wave.open(str(file), "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 24000):
                raise ValueError(f"Bad dataset audio format: {file}")
            total += w.getnframes() / w.getframerate()
    return total

def build_filelist(experiment):
    rows = []
    for wav in sorted((experiment / "0_gt_wavs").glob("*.wav")):
        files = [wav,
                 experiment / "3_feature768" / (wav.stem + ".npy"),
                 experiment / "2a_f0" / (wav.name + ".npy"),
                 experiment / "2b-f0nsf" / (wav.name + ".npy")]
        if not all(p.is_file() and p.stat().st_size for p in files):
            raise RuntimeError(f"Missing features for {wav.name}")
        if any("|" in str(p) or "\n" in str(p) for p in files):
            raise ValueError("Unsupported separator in RVC file path")
        rows.append("|".join(p.as_posix() for p in files) + "|0")
    if not rows:
        raise RuntimeError("RVC preprocessing produced no usable training clips")
    (experiment / "filelist.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rvc-root", type=Path, required=True)
    p.add_argument("--dataset", type=Path, required=True, help="Output of prepare_data.py export")
    p.add_argument("--voice", choices=VOICES, required=True)
    p.add_argument("--config", type=Path, required=True, help="Trusted upstream RVC 40 kHz config JSON")
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--gpu", type=int, default=0)
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--min-seconds", type=float, default=600)
    p.add_argument("--execute", action="store_true", help="Actually start local training")
    a = p.parse_args()
    if not (1 <= a.epochs <= 1200 and a.batch > 0 and a.workers > 0 and a.gpu >= 0 and a.min_seconds > 0):
        p.error("Invalid training parameters")
    root = a.rvc_root.resolve()
    dataset = a.dataset.resolve()
    manifest = json.loads((dataset / "training_manifest.json").read_text())
    if manifest.get("format") != "dream-pulse-neural-approved-v1" or manifest.get("manual_approval") is not True:
        raise ValueError("Dataset must be manually approved before training")
    # Require every training input to be listed in the approved manifest.
    records = [r for r in manifest.get('files', []) if r['voice_id'] == a.voice]
    listed = set()
    digests = set()
    for record in records:
        rel = Path(record['clip'])
        part = record['split']
        if part not in ('train', 'holdout') or rel.parts[:2] != (a.voice, part) or len(rel.parts) != 3:
            raise ValueError('Invalid approved file path')
        clip = (dataset / rel).resolve()
        if not clip.is_relative_to(dataset) or clip in listed or not clip.is_file():
            raise ValueError('Missing or duplicate approved file')
        digest = hashlib.sha256(clip.read_bytes()).hexdigest()
        if digest != record['sha256'] or digest in digests:
            raise ValueError('Approved file modified or duplicated')
        listed.add(clip)
        digests.add(digest)
    actual = {p.resolve() for part in ('train', 'holdout') for p in (dataset / a.voice / part).glob('*.wav')}
    if not listed or listed != actual:
        raise ValueError('Approved manifest must match all WAV training/holdout inputs exactly')
    training = dataset / a.voice / "train"
    holdout = dataset / a.voice / "holdout"
    train_seconds, heldout_seconds = duration(training), duration(holdout)
    if train_seconds < a.min_seconds or heldout_seconds < 2:
        raise ValueError(f"Insufficient approved material: {train_seconds:.1f}s train, {heldout_seconds:.1f}s holdout")
    experiment_name = "dp_" + a.voice
    experiment = root / "logs" / experiment_name
    if experiment.exists():
        raise FileExistsError(f"Existing experiment preserved: {experiment}")
    scripts = ["train/preprocess.py", "train/dataset/extract_f0.py",
               "train/dataset/extract_hubert_feature.py", "train/train.py"]
    g = root / "assets/pretrained_v2/f0G40k.pth"
    d = root / "assets/pretrained_v2/f0D40k.pth"
    required = [root / s for s in scripts] + [g, d,
                root / "assets/hubert/hubert_base.pt", root / "assets/rmvpe/rmvpe.pt", a.config.resolve()]
    missing = [str(f) for f in required if not f.is_file() or not f.stat().st_size]
    if missing:
        raise FileNotFoundError("Missing compatible RVC checkout or trusted pretrained models:\n" + "\n".join(missing))
    config = json.loads(a.config.read_text())
    if config.get("data", {}).get("sampling_rate") != 40000 or not isinstance(config.get("model"), dict):
        raise ValueError("Use the upstream RVC 40 kHz model config")
    commands = [
        [scripts[0], str(training), "40000", str(a.workers), str(experiment), "False", "3.7"],
        [scripts[1], "cpu", str(experiment), str(a.workers), "rmvpe"],
        [scripts[2], f"cuda:{a.gpu}", "1", "0", str(a.gpu), str(experiment), "v2", "false"],
        [scripts[3], "-e", experiment_name, "-sr", "40k", "-f0", "1", "-bs", str(a.batch),
         "-g", str(a.gpu), "-te", str(a.epochs), "-se", str(min(a.epochs, 10)), "-pg", str(g), "-pd", str(d),
         "-l", "0", "-c", "0", "-sw", "1", "-v", "v2"],
    ]
    print(json.dumps({"voice_id": a.voice, "train_seconds": train_seconds,
                      "holdout_seconds": heldout_seconds, "training_started": a.execute,
                      "commands": [[a.python] + cmd for cmd in commands]}, indent=2))
    if not a.execute:
        return
    subprocess.run([a.python, "-c", f"import torch; assert torch.cuda.device_count() > {a.gpu}, 'CUDA GPU unavailable'"], cwd=root, check=True)
    experiment.mkdir(parents=True)
    (experiment / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    for command in commands[:3]:
        subprocess.run([a.python] + command, cwd=root, check=True)
    build_filelist(experiment)
    subprocess.run([a.python] + commands[3], cwd=root, check=True)
    print("Training command completed; inspect actual checkpoints and test held-out speech. No Android-ready status is implied.")

if __name__ == "__main__":
    main()
