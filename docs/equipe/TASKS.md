# ATLASMIND — task split

Team: **Redouane Maamri** · **Kajaj Fatima Ezzahra**
Fork: https://github.com/Redouane-Maamri/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
Branch: `BRANCH_ATLASMIND`
Safe deadline: **everything pushed by Dec 11, 11:00** (the official deadline is unclear: noon or midnight)

## Rule to avoid conflicts: each person owns their own folders

| Folder | Owner |
|---|---|
| `vericlaim/` (code), `tests/`, `scripts/`, `README.md`, `results/` | Redouane |
| `data/eval-holdout/` (hidden test cases), `notebooks/` (image model), `docs/rapport/` (report) | Fatima |
| `docs/equipe/` | both |

Always `git pull` before `git push`. Small commits, often.

---

## Redouane — the decision engine
1. Pipeline: intake → agents (form, quote, image, policy) → EvidenceStore → clauses → consistency → fraud → blind arbiter → decision.
2. The 4 official cases (CLM-SYN-001..004) give the expected answers.
3. Automated tests + perturbations (missing document, changed date, unreadable file, invented citation).
4. Metrics: decision accuracy, routing, human-review rate, invalid-citation rate, fraud precision/recall, latency, cost.
5. README + demo.

## Fatima — honest evaluation + image + report

### Task 1 (priority, today): hidden test cases in `data/eval-holdout/`
The jury checks that we measure on **cases not used to build the rules**. That's what you're building, so **don't read the code in `vericlaim/`** before you finish.

Create **15 to 20 fake claims** in the same format as `data/synthetic-dataset/`:
- `data/eval-holdout/claims.json`: the claims (same fields as `data/synthetic-dataset/claims.json`)
- `data/eval-holdout/policies.json`: you can reuse the 4 existing policies or create new ones
- `data/eval-holdout/expected-results.json`: the expected answer for each claim (same format as `data/synthetic-dataset/expected-results.json`)
- `data/eval-holdout/docs/`: your own repair quotes (`.txt`, same style as `data/sample-claim/repair-estimate.txt`, with different amounts, dates and areas)
- images: reuse the 3 SVGs in `data/sample-claim/` (paths like `../sample-claim/damage-left-side.svg`)

Decide each expected answer by reading **only** the contract `data/synthetic-dataset/contracts/auto-policy-synthetic.md` (clauses C-01 to C-05).

Suggested mix:
| Situation | Count | Expected |
|---|---|---|
| Normal collision, complete file | 5 | covered, automatic, deductible applied |
| Missing quote or photo | 3 | human_review, C-03 |
| Contradictions (quote dated before the accident, very different amount, wrong area) | 4 | fraud_review, C-04 |
| Mechanical failure / glass or theft not covered by the policy | 3 | not_covered, C-02 or the policy coverage |
| Accident outside the policy's dates | 2 | not_covered, C-01 |
| Unreadable file or unsupported format (e.g. `.docx`) | 2 | human_review |
| Tricky case: amount slightly different (≤10 %), should still be accepted | 1 | covered |

Allowed values: `coverage_decision` = covered / not_covered / undetermined · `route` = automatic / human_review / fraud_review · `fraud_risk` = low / medium / high / unknown.

All names, amounts and identifiers must be fake. Never use real people.

### Task 2 (tomorrow): image model on VehiDE (Kaggle notebook, free GPU)
Redouane provides `notebooks/vehide_damage_classifier.ipynb`. You run it on Kaggle (the dataset is already there, nothing to download), note the accuracy, export the model, and push the notebook with its results.

### Task 3: report, first draft in `docs/rapport/`
Sections you write: team table (names, emails, team name ATLASMIND), project description, datasets + sources + licenses (VehiDE: Apache 2.0, Kaggle link), challenges, improvements. Redouane writes architecture, models, metrics and results.

---

## Commands for Fatima (first time)
```bash
git clone https://github.com/Redouane-Maamri/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge.git
cd HackShield-Graduate-Hackathon-2026-Data-AI-Challenge
git checkout BRANCH_ATLASMIND
```
Then, each time you work:
```bash
git pull origin BRANCH_ATLASMIND
# ... edit your files ...
git add data/eval-holdout
git commit -m "data: add hidden evaluation cases"
git push origin BRANCH_ATLASMIND
```
