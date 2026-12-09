# VeriClaim — équipe ATLASMIND

Prototype de tri de sinistres automobiles : à partir d'un dossier (formulaire + photos + devis), il produit une **décision traçable** — couvert, non couvert, revue humaine ou revue fraude — avec un **score de fraude explicable** et la **citation de chaque preuve et clause** utilisée.

**Équipe :** Redouane Maamri · Kajaj Fatima Ezzahra — HackShield Graduate Hackathon 2026, défi Data & AI
**Branche :** `BRANCH_ATLASMIND` · Kit de départ d'origine : [docs/kit/README_KIT.md](docs/kit/README_KIT.md)

| Résultat sur les 4 cas officiels | |
|---|---|
| Décision + routage exacts | **4 / 4** |
| Clauses obligatoires citées | **100 %** |
| Citations invalides | **0** |
| Tests automatisés | **52 / 52** (dont 17 perturbations) |
| Latence moyenne | **≈ 5 ms / dossier**, coût **0 €** (100 % local) |

Détail : [results/metrics-synthetic-dataset.md](results/metrics-synthetic-dataset.md). Ces 4 cas ont servi au développement ; les métriques honnêtes sont calculées sur le jeu caché `data/eval-holdout/` (cas rédigés sans lire le code).

---

## 1. Installation

Python 3.11 ou plus récent.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
```

Aucune clé API n'est nécessaire.

## 2. Exécution

```bash
# Les 4 cas officiels -> une ligne par dossier + JSON détaillés dans results/runs/
python -m vericlaim run data/synthetic-dataset/claims.json

# Le dossier de démonstration du kit (autre format d'entrée)
python -m vericlaim run data/sample-claim/claim.json

# Décision complète en JSON
python -m vericlaim run data/synthetic-dataset/claims.json --json

# Évaluation + métriques (écrit results/metrics-<jeu>.json et .md)
python -m vericlaim evaluate data/synthetic-dataset
python -m vericlaim evaluate data/eval-holdout

# Tests
python -m pytest -q

# Démonstration (interface web, http://localhost:8501)
streamlit run app.py
```

La démo montre, pour chaque dossier : les pièces jointes, l'EvidenceStore (preuves citées marquées), les contradictions et les signaux de fraude pondérés, la décision avec citations vérifiées, le brouillon de lettre au client et les erreurs. La barre latérale permet de créer un **cas dégradé** en direct (retirer une pièce, changer la date ou le montant).

Exemple de sortie : [results/example-decision.json](results/example-decision.json).

## 3. Architecture

```text
dossier ─► intake (validation) ─► agents spécialistes ─────────────► EvidenceStore
                                   ├─ formulaire  (form)                  │
                                   ├─ devis       (pdf/txt, regex)        │
                                   ├─ images      (svg / modèle VehiDE)   │
                                   └─ police      (contract)              │
                                                                          ▼
                 auditeur de cohérence ─► agrégateur fraude ─► recherche de clauses (TF-IDF)
                                                                          │
                                       validation du schéma officiel ◄────┘
                                                   │
                                   arbitre AVEUGLE (ne lit que l'EvidenceStore)
                                                   │
                                  contrôle des citations ─► Décision JSON
```

| Module | Rôle | Déterministe ? |
|---|---|---|
| [vericlaim/intake.py](vericlaim/intake.py) | Valide le dossier, les types et la présence des fichiers | oui |
| [vericlaim/agents/](vericlaim/agents/) | Chaque agent lit ses pièces et écrit des preuves `ev-...` | oui (modèle de vision : probabiliste) |
| [vericlaim/consistency.py](vericlaim/consistency.py) | Recoupe les preuves : dates, montants, zones, période de police, pièces manquantes | oui |
| [vericlaim/fraud.py](vericlaim/fraud.py) | Score = 1 − Π(1 − poidsᵢ), chaque signal relié à ses preuves | oui |
| [vericlaim/contract.py](vericlaim/contract.py) | Retrouve les clauses pertinentes (TF-IDF) et les dépose dans l'EvidenceStore | oui |
| [vericlaim/arbiter.py](vericlaim/arbiter.py) | Décide à partir de l'EvidenceStore seul ; rejette toute citation inexistante | oui |
| [vericlaim/pipeline.py](vericlaim/pipeline.py) | Orchestrateur : étapes, erreurs, chronométrage | oui |
| [vericlaim/letter.py](vericlaim/letter.py) | Brouillon de lettre au client, sans accusation | oui |
| [app.py](app.py) | Interface de démonstration (Streamlit) | - |

### Règles non négociables respectées
- **Arbitre aveugle** : `arbiter.decide(store)` ne reçoit que l'EvidenceStore ; le test `test_arbiter_is_blind` supprime les pièces du disque et vérifie que la décision est identique.
- **Citations vérifiées** : chaque `ev-...` et chaque `C-xx` cité doit exister dans l'EvidenceStore ; sinon la décision est rejetée (`citation_invalid`) et le dossier part en revue humaine.
- **Erreurs observables** : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid` apparaissent dans la sortie, avec l'étape concernée.
- **Fraude ≠ preuve** : un score élevé envoie en revue fraude, jamais en refus automatique (clause C-04).

### Ordre de décision de l'arbitre
1. Type de sinistre sans garantie dans la police → **non couvert** (C-02 pour une panne mécanique)
2. Sinistre hors période de validité → **non couvert** (C-01)
3. Pièce manquante ou illisible → **revue humaine** (C-03), risque de fraude « unknown »
4. Contradictions matérielles ou score ≥ 0,5 → **revue fraude** (C-01, C-04)
5. Doute faible (score ≥ 0,3 ou dossier ambigu) → **revue humaine** (C-01)
6. Sinon → **couvert**, montant = devis − franchise (C-01, C-05)

## 4. Choix techniques

- **Pas de LLM dans la décision.** Règles explicites + extraction déterministe : reproductible, gratuit, chaque conclusion est vérifiable. Un LLM pourrait être ajouté pour lire des devis mal formatés ou rédiger la lettre, sans jamais décider.
- **On paie le devis, pas la déclaration** : le montant éligible vient de la pièce justificative.
- **Score de fraude = risque de paiement injustifié** : si le contrat exclut déjà le sinistre, aucun paiement n'est en jeu et le score est ramené à 0 (les signaux restent affichés).

## 5. Limites connues
- Les images du kit sont des SVG synthétiques : l'agent image analyse leurs formes (marqueurs rouges) et leur description. Les vraies photos nécessitent le modèle VehiDE (voir `notebooks/`) ; sans lui, une photo n'est **pas devinée** et le dossier part en revue humaine.
- Extraction du devis par expressions régulières : une mise en page très différente échoue (proprement, en `extraction_failed`).
- Poids des signaux de fraude fixés à la main, faute de données étiquetées réelles.

## 6. Transparence
Un assistant de programmation IA a été utilisé pendant le développement. Tout le code a été relu, exécuté et compris par l'équipe, qui en assume les choix.

## Données et licences
- Dossiers, polices et contrat : synthétiques, fournis par le kit (`data/`).
- VehiDE (si utilisé) : Kaggle, licence Apache 2.0 indiquée — images non versionnées.
