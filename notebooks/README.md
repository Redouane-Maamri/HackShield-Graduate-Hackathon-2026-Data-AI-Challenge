# Image model (VehiDE)

`vehide_damage_classifier.ipynb` trains a ResNet-18 (ImageNet weights) with two heads on a VehiDE subset — damage type (multi-label) and severity (from the annotated area) — and exports `damage_classifier.onnx` + `damage_classifier.labels.json`. Default: 4,000 training images, 1,000 validation images, 4 epochs, images pre-shrunk once → **about 15-25 min on a Kaggle T4**.

## Run it on Kaggle

1. kaggle.com → **Create → New Notebook**.
2. **File → Import Notebook** → upload `notebooks/vehide_damage_classifier.ipynb`.
3. Right panel → **Add Input** → search `vehide` → add *VehiDE Dataset - Automatic Vehicle Damage Detection* (`hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`).
4. Right panel → **Session options**: Accelerator **GPU T4 x1**; **Internet on** (needs a phone-verified Kaggle account; it downloads the ImageNet weights).
5. **Run All**. The first cell must print `cuda`. The last cell prints `TERMINE en … min`.
6. Read the line `VALIDATION ACCURACY (type principal) = …` in section 5.
7. Right panel → **Output** (`/kaggle/working`) → download `damage_classifier.onnx`, `damage_classifier.labels.json`, `vehide_metrics.json`.

If it is too slow, edit the first code cell: `SUBSET_TRAIN = 2000`, `EPOCHS = 3`.

## Plug it into VeriClaim

```bash
pip install -r requirements-vision.txt                 # onnxruntime
# put damage_classifier.onnx and damage_classifier.labels.json in models/ (ignored by git, never committed)
python -m vericlaim serve                              # → Nouveau dossier → upload a car photo
```

Copy `vehide_metrics.json` to `results/vehide_metrics.json`.

## What the model can and cannot do

- **Damage type** (scratch, dent, tear, puncture, broken glass, broken lamp, missing part) and a **severity** bucket, with a confidence. Below 0.55 the image agent raises `low_quality` and the claim goes to human review.
- **No zone**: VehiDE does not annotate the car part, so the zone shown in the app is the declared one.
- **No "undamaged" class**: every VehiDE image is damaged, so the model cannot certify a car is intact; an unsure output is treated as uncertain, not as "no damage".

Without the model, VeriClaim still runs: a real photo gets quality checks (size, blur, EXIF date, duplicate hash) but its damage is **not guessed** — the claim goes to human review. VehiDE images are never committed (licence and size).
