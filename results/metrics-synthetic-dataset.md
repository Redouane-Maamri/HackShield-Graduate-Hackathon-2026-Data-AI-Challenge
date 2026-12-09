# Resultats - synthetic-dataset (4 dossiers)

Genere par `python -m vericlaim evaluate`. Ne pas modifier a la main.

| Metrique | Valeur |
|---|---|
| Exactitude de la decision | 1.0 |
| Exactitude du routage | 1.0 |
| Decision + routage exacts | 1.0 |
| Exactitude du niveau de risque fraude | 1.0 |
| Montant eligible exact (dossiers couverts) | - |
| Taux de revue humaine / fraude (predit / attendu) | 0.5 / 0.5 |
| Taux d'abstention (undetermined) | 0.5 |
| Rappel des clauses obligatoires | 1.0 |
| Taux de citations invalides | 0.0 |
| Decisions sans citation | 0 |
| Detection revue fraude (P / R / F1) | 1.0 / 1.0 / 1.0 |
| Faux positifs fraude | aucun |
| Faux negatifs fraude | aucun |
| Latence p50 / p95 (ms, agents en parallele) | 1.617 / 2.211 |
| Latence p50 agents en sequence (ms) | 1.522 |
| Cout estime par dossier | 0.0 EUR |

## Extraction : valeurs lues dans les pieces (comparees a extraction-labels.json)

3 pieces, 6 champs : **6 / 6 exacts (1.0)**. Pieces illisibles correctement refusees : 0 / 0.

| Champ | Exacts | Exactitude |
|---|---|---|
| document.amount_eur | 1 / 1 | 1.0 |
| document.estimate_date | 1 / 1 | 1.0 |
| document.zones | 1 / 1 | 1.0 |
| image.damage_visible | 2 / 2 | 1.0 |
| image.zones | 1 / 1 | 1.0 |

## Exploitation : execution des agents

| Agent | Executions | OK | Probleme signale | Plantage | Taux de plantage |
|---|---|---|---|---|---|
| document_agent | 3 | 3 | 0 | 0 | 0.0 |
| form_agent | 4 | 4 | 0 | 0 | 0.0 |
| image_agent | 3 | 3 | 0 | 0 | 0.0 |

Erreurs de schema : 0. Decisions rejetees par le controle des citations : 0. Sorties regenerees : 0 (Chaine deterministe : une sortie invalide est rejetee et envoyee en revue, jamais regeneree.)

## Les citations soutiennent-elles la conclusion ?

Verificateur independant de l'arbitre : il refait le raisonnement a partir des seules preuves citees (ex. devis cite - franchise citee = montant accorde ; date citee hors periode citee).

- Decisions entierement soutenues : **4 / 4** (1.0)
- Preuves citees pertinentes pour la regle appliquee : 1.0 (22 citations)

## Matrice de confusion du routage (lignes = attendu, colonnes = predit)

| attendu \ predit | automatic | human_review | fraud_review |
|---|---|---|---|
| automatic | 2 | 0 | 0 |
| human_review | 0 | 1 | 0 |
| fraud_review | 0 | 0 | 1 |

## Analyse de sensibilite des seuils (arbitre rejoue sur les memes EvidenceStores)

| Seuil revue fraude | Seuil doute | Routage exact | Taux de revue | Fraude P / R / F1 | |
|---|---|---|---|---|---|
| 0.3 | 0.2 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.4 | 0.2 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.4 | 0.3 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.5 | 0.2 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.5 | 0.3 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 | **actuel** |
| 0.5 | 0.4 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.2 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.3 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.6 | 0.4 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.2 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.3 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |
| 0.7 | 0.4 | 1.0 | 0.5 | 1.0 / 1.0 / 1.0 |  |

Le routage est domine par les contradictions materielles (regle 4) : sur ce jeu, deplacer les seuils ne change aucune route. Le tableau suivant isole le score de fraude seul.

## Score de fraude seul comme detecteur (score >= seuil)

| Seuil | Precision | Rappel | F1 | Part signalee |
|---|---|---|---|---|
| 0.1 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.2 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.3 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.4 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.5 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.6 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.7 | 1.0 | 1.0 | 1.0 | 0.333 |
| 0.8 | - | 0.0 | - | 0.0 |

## Detail par dossier

| Dossier | Scenario | Decision (attendu) | Route (attendu) | Fraude | Clauses manquantes | OK |
|---|---|---|---|---|---|---|
| CLM-SYN-001 |  | covered (covered) | automatic (automatic) | 0.00 low (low) | - | oui |
| CLM-SYN-002 |  | undetermined (undetermined) | human_review (human_review) | 0.20 unknown (unknown) | - | oui |
| CLM-SYN-003 |  | undetermined (undetermined) | fraud_review (fraud_review) | 0.77 high (high) | - | oui |
| CLM-SYN-004 |  | not_covered (not_covered) | automatic (automatic) | 0.00 low (low) | - | oui |
