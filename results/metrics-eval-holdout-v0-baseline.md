# Resultats - eval-holdout, v0 BASELINE (moteur inchange, avant toute modification) - 22 dossiers

| Metrique | Valeur |
|---|---|
| Exactitude de la decision | 0.864 |
| Exactitude du routage | 0.864 |
| Decision + routage exacts | 0.864 |
| Exactitude du niveau de risque fraude | 0.765 |
| Taux de revue humaine / fraude (predit / attendu) | 0.318 / 0.455 |
| Rappel des clauses obligatoires | 0.935 |
| Taux de citations invalides | 0.0 |
| Decisions sans citation | 0 |
| Detection revue fraude (P / R / F1) | 1.0 / 0.5 / 0.667 |
| Latence moyenne / p95 (ms) | 85.274 / 177.32 |
| Cout estime par dossier | 0.0 EUR |

## Matrice de confusion du routage (lignes = attendu, colonnes = predit)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 12 | 0 | 0 |
| human_review | 1 | 5 | 0 |
| fraud_review | 2 | 0 | 2 |

## Detail par dossier

| Dossier | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |
|---|---|---|---|---|---|
| CLM-HO-001 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-002 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-003 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-004 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-005 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-006 | undetermined (undetermined) | human_review (human_review) | 0.00 unknown | - | oui |
| CLM-HO-007 | undetermined (undetermined) | human_review (human_review) | 0.00 unknown | - | oui |
| CLM-HO-008 | undetermined (undetermined) | human_review (human_review) | 0.00 unknown | - | oui |
| CLM-HO-009 | undetermined (undetermined) | fraud_review (fraud_review) | 0.45 medium | - | oui |
| CLM-HO-010 | undetermined (undetermined) | fraud_review (fraud_review) | 0.45 medium | - | oui |
| CLM-HO-011 | covered (undetermined) | automatic (fraud_review) | 0.00 low | C-04 | NON |
| CLM-HO-012 | covered (undetermined) | automatic (fraud_review) | 0.00 low | C-04 | NON |
| CLM-HO-013 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-014 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-015 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-016 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-017 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-018 | undetermined (undetermined) | human_review (human_review) | 0.00 unknown | - | oui |
| CLM-HO-019 | undetermined (undetermined) | human_review (human_review) | 0.00 unknown | - | oui |
| CLM-HO-020 | covered (covered) | automatic (automatic) | 0.15 low | - | oui |
| CLM-HO-021 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-HO-022 | covered (undetermined) | automatic (human_review) | 0.00 low | - | NON |
