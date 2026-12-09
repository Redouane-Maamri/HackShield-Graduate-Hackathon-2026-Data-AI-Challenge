# Hidden evaluation split (holdout)

22 synthetic claims used **only for measurement**, never to tune the rules.

- `claims.json`, `policies.json`, `expected-results.json`: same format as `data/synthetic-dataset/` (plus an optional `scenario` and `eligible_amount_eur` per expected result, and `declared_at` on one claim).
- `history.json`: earlier, already-paid claims (used to detect a reused photo).
- `docs/`: repair estimates (`.txt`, one real `.pdf`, one unreadable file, one unsupported `.docx`) and extra synthetic photos.
- `generate_holdout.py`: regenerates every file above (`python data/eval-holdout/generate_holdout.py data/eval-holdout`).

**Protocol.** Expected answers were decided from the contract `data/synthetic-dataset/contracts/auto-policy-synthetic.md` (clauses C-01..C-05) only, and committed before the decision code (`vericlaim/`) was read or changed. They were written with the help of an AI coding assistant; the team reviewed every label. Several labels are deliberately debatable (late declaration, +7.5 % vs +15 % amount gap, a photo reused from an earlier claim): disagreement there is reported as an error, not fixed by editing the label.

| Scenario | Claims | Expected |
|---|---|---|
| Clean collision (incl. European amounts, HT/TTC, PDF, late declaration, +7.5 %) | 001-005, 020, 021 | covered, automatic |
| Missing estimate / photo / everything | 006-008 | human_review, C-03 |
| Unreadable file, unsupported format | 018, 019 | human_review, C-03 |
| Estimate before incident, amount x3.8, wrong zone, reused photo | 009-012 | fraud_review, C-04 |
| Mechanical failure, glass / theft not in policy | 013-015 | not_covered |
| Outside policy dates | 016, 017 | not_covered, C-01 |
| Borderline +15 % amount gap | 022 | human_review |

All names, amounts and identifiers are fictional.
