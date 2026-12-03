# Dream Pulse: neural voice conversion lab (v0.16.4 development)

Silero v5_5_ru remains the synthesis base. RVC v2 is an optional experiment
for genuine trainable neural speaker conversion after speech synthesis.
It does not replace Silero or Dream Pulse Core, and is not yet an Android backend.

## Private inputs and approval

The four existing reference identities are separate:
dream_ref_hello, dream_ref_calm, dream_ref_weather, dream_ref_long.
Irina is separate and is not part of this dataset.

```sh
python -m pip install numpy
python patches/v0164/tools/prepare_data.py prepare \
  --source /private/Dream-Pulse-PRIVATE-Voice-Dataset-v1.zip \
  --out /private/review
```

Energy-based cuts are candidates only. They do not remove music or verify
speaker identity. Review every WAV and set approved=yes in review.csv only
for clean single-speaker speech. Holdout is the final 20% of each recording,
split before segmentation; it is not an independent recording/session.
Use fresh phrases for final listening tests. No transcript is required
for this RVC conversion route. If necessary, obtain clean dry originals or
perform vocal separation first, then listen and review again.

```sh
python patches/v0164/tools/prepare_data.py export \
  --review-dir /private/review --out /private/approved
```

By default this gate requires 600 seconds of approved training material per
identity plus at least 2 seconds held out. Ten minutes is a quality target,
not a fundamental model minimum; a shorter experiment may explicitly lower
the threshold in both scripts, with no quality guarantee. Do not pad datasets
by duplicating audio. The four source recordings total about 260 seconds
BEFORE any cleaning. All approvals are initially no. Training is blocked.

## Actual neural training runner

Install a compatible official RVC checkout following its own requirements.
Use trusted, license-checked local v2 40k generator/discriminator, HuBERT,
and RMVPE assets. The runner checks for the documented train/ CLI layout and
fails on incompatible versions, missing assets, or insufficient data.

```sh
python patches/v0164/tools/train_rvc.py \
  --rvc-root /private/RVC \
  --dataset /private/approved \
  --voice dream_ref_hello \
  --config /private/RVC/your-upstream-40k-config.json
```

This is a dry-run plan. Add --execute only on a suitable GPU machine to
run preprocessing, F0 extraction, HuBERT features, and RVC v2 fine-tuning.
The config must be the matching upstream template, not the illustrative path.
The runner creates a new experiment, does not overwrite existing runs,
keeps the held-out samples out of training, and does not fetch or upload data.

Reference:
https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/main/docs/en/cli.md

## What is NOT complete

No RVC checkpoints have been trained or exported in this milestone.
The local environment has no CUDA GPU or required pretrained converter
assets, and the existing audio has not been approved as clean speech.
The runner has not been exercised against a full installed RVC checkout.
Training success, voice identity fidelity, export and Android compatibility
require real validation. No personal samples or derived voice checkpoints
are committed. Original Silero license remains CC BY-NC-SA 4.0.

## Android build

The v0.16.3 release assembly failed inside Android Lint's JavaDoc parser
on image_picker_android after the floating Flutter stable SDK moved
from 3.47.9 to 3.50.1. CI pins the previously passing Flutter 3.47.9
and verifies the selected SDK; lint remains enabled. The APK version
stays v0.16.3 because the neural lab is offline development code, not a
new integrated Android synthesizer. The pin still requires a CI rebuild.
