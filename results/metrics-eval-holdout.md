# Resultats - eval-holdout (22 dossiers)

Genere par `python -m vericlaim evaluate`. Ne pas modifier a la main.

| Metrique | Valeur |
|---|---|
| Exactitude de la decision | 0.955 |
| Exactitude du routage | 0.955 |
| Decision + routage exacts | 0.955 |
| Exactitude du niveau de risque fraude | 0.882 |
| Montant eligible exact (dossiers couverts) | 1.0 |
| Taux de revue humaine / fraude (predit / attendu) | 0.409 / 0.455 |
| Taux d'abstention (undetermined) | 0.409 |
| Rappel des clauses obligatoires | 1.0 |
| Taux de citations invalides | 0.0 |
| Decisions sans citation | 0 |
| Detection revue fraude (P / R / F1) | 1.0 / 1.0 / 1.0 |
| Faux positifs fraude | aucun |
| Faux negatifs fraude | aucun |
| Latence p50 / p95 (ms, agents en parallele) | 16.345 / 22.359 |
| Latence p50 agents en sequence (ms) | 16.242 |
| Cout estime par dossier | 0.0 EUR |

## Matrice de confusion du routage (lignes = attendu, colonnes = predit)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 12 | 0 | 0 |
| human_review | 1 | 5 | 0 |
| fraud_review | 0 | 0 | 4 |

## Analyse de sensibilite des seuils (arbitre rejoue sur les memes EvidenceStores)

| Seuil revue fraude | Seuil doute | Routage exact | Taux de revue | Fraude P / R / F1 | |
|---|---|---|---|---|---|
| 0.3 | 0.2 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.4 | 0.2 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.4 | 0.3 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.5 | 0.2 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.5 | 0.3 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 | **actuel** |
| 0.5 | 0.4 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.2 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.3 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.4 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.2 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.3 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.4 | 0.955 | 0.409 | 1.0 / 1.0 / 1.0 |  |

Le routage est domine par les contradictions materielles (regle 4) : sur ce jeu, deplacer les seuils ne change aucune route. Le tableau suivant isole le score de fraude seul.

## Score de fraude seul comme detecteur (score >= seuil)

| Seuil | Precision | Rappel | F1 | Part signalee |
|---|---|---|---|---|
| 0.1 | 0.8 | 1.0 | 0.889 | 0.294 |
| 0.2 | 1.0 | 1.0 | 1.0 | 0.235 |
| 0.3 | 1.0 | 1.0 | 1.0 | 0.235 |
| 0.4 | 1.0 | 0.75 | 0.857 | 0.176 |
| 0.5 | 1.0 | 0.25 | 0.4 | 0.059 |
| 0.6 | - | 0.0 | - | 0.0 |
| 0.7 | - | 0.0 | - | 0.0 |
| 0.8 | - | 0.0 | - | 0.0 |

## Detail par dossier

| Dossier | Scenario | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |
|---|---|---|---|---|---|---|
| CLM-HO-001 | clean collision | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-002 | clean collision, European amount format | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-003 | clean collision, estimate with HT/TVA/TTC lines | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-004 | clean front collision, new photo | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-005 | tricky: estimate 7.5% above declared amount, still acceptable | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-006 | missing repair estimate | undetermined (undetermined) | human_review (human_review) | 0.00 unknown (unknown) | - | oui |
| CLM-HO-007 | missing damage photo | undetermined (undetermined) | human_review (human_review) | 0.00 unknown (unknown) | - | oui |
| CLM-HO-008 | no attachment at all | undetermined (undetermined) | human_review (human_review) | 0.00 unknown (unknown) | - | oui |
| CLM-HO-009 | estimate dated 7 days BEFORE the incident | undetermined (undetermined) | fraud_review (fraud_review) | 0.45 medium (medium) | - | oui |
| CLM-HO-010 | estimate 3.8x the declared amount, light damage described | undetermined (undetermined) | fraud_review (fraud_review) | 0.45 medium (high) | - | oui |
| CLM-HO-011 | photo shows left door damage, declaration and estimate say rear | undetermined (undetermined) | fraud_review (fraud_review) | 0.35 medium (medium) | - | oui |
| CLM-HO-012 | photo identical to one already paid in claim CLM-2025-118 (history) | undetermined (undetermined) | fraud_review (fraud_review) | 0.50 medium (medium) | - | oui |
| CLM-HO-013 | mechanical failure exclusion | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-014 | glass damage, policy covers collision only | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-015 | theft, policy covers third-party liability only | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-016 | incident before policy start (2026-06-01) | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-017 | incident after policy end (2026-09-30) | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-018 | unreadable estimate file | undetermined (undetermined) | human_review (human_review) | 0.00 unknown (unknown) | - | oui |
| CLM-HO-019 | unsupported estimate format (.docx) | undetermined (undetermined) | human_review (human_review) | 0.00 unknown (unknown) | - | oui |
| CLM-HO-020 | late declaration (84 days) - the contract sets no deadline | covered (covered) | automatic (automatic) | 0.15 low (low) | - | oui |
| CLM-HO-021 | clean collision, real PDF estimate | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-HO-022 | borderline: estimate 15% above declared amount - doubtful, needs a human | covered (undetermined) | automatic (human_review) | 0.00 low (medium) | - | **NON** |

## Erreurs a analyser

- **CLM-HO-022** (borderline: estimate 15% above declared amount - doubtful, needs a human) : attendu undetermined / human_review, obtenu covered / automatic. Collision couverte. Montant eligible = devis 1725 EUR - franchise 500 EUR = 1225 EUR (clauses C-01 et C-05).
