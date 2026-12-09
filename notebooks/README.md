# Image model (VehiDE)

`vehide_damage_classifier.ipynb` trains a ResNet-18 with two heads on VehiDE (damage type, multi-label; severity from annotated area) and exports `damage_classifier.onnx` + `damage_classifier.labels.json`.

1. On Kaggle: *New notebook* → *File → Import notebook* → this file. Add the dataset `hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`. Settings: accelerator **GPU T4**, **Internet on**. *Run all* (~30-40 min with the default 6,000-image subset).
2. Download from `/kaggle/working/`: `damage_classifier.onnx`, `damage_classifier.labels.json`, `vehide_metrics.json`.
3. Put the first two in `models/` (ignored by git, never committed) and `pip install -r requirements-vision.txt`.
4. Copy `vehide_metrics.json` to `results/vehide_metrics.json` and the numbers into the report.

Without the model, VeriClaim still runs: a real photo gets quality checks (size, blur, EXIF date, duplicate hash) but its damage is **not guessed** — the claim goes to human review. VehiDE images are never committed (licence and size).
