# Resultats - synthetic-dataset (4 dossiers)

| Metrique | Valeur |
|---|---|
| Exactitude de la decision | 1.0 |
| Exactitude du routage | 1.0 |
| Decision + routage exacts | 1.0 |
| Exactitude du niveau de risque fraude | 1.0 |
| Taux de revue humaine / fraude (predit / attendu) | 0.5 / 0.5 |
| Rappel des clauses obligatoires | 1.0 |
| Taux de citations invalides | 0.0 |
| Decisions sans citation | 0 |
| Detection revue fraude (P / R / F1) | 1.0 / 1.0 / 1.0 |
| Latence moyenne / p95 (ms) | 4.944 / 5.142 |
| Cout estime par dossier | 0.0 EUR |

## Matrice de confusion du routage (lignes = attendu, colonnes = predit)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 2 | 0 | 0 |
| human_review | 0 | 1 | 0 |
| fraud_review | 0 | 0 | 1 |

## Detail par dossier

| Dossier | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |
|---|---|---|---|---|---|
| CLM-SYN-001 | covered (covered) | automatic (automatic) | 0.00 low | - | oui |
| CLM-SYN-002 | undetermined (undetermined) | human_review (human_review) | 0.20 unknown | - | oui |
| CLM-SYN-003 | undetermined (undetermined) | fraud_review (fraud_review) | 0.77 high | - | oui |
| CLM-SYN-004 | not_covered (not_covered) | automatic (automatic) | 0.00 low | - | oui |
