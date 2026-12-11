# VeriClaim — équipe ATLASMIND

Prototype de tri de sinistres automobiles : à partir d'un dossier (formulaire, photos, devis texte ou PDF, contrat, historique), il produit une **décision traçable** — couvert, non couvert, revue humaine ou revue fraude — avec un **score de fraude explicable** et la **citation de chaque preuve et de chaque clause** utilisée. Un gestionnaire valide ou corrige dans une console web dédiée.

**Équipe :** Redouane Maamri · Fatima Ezzahra Kajaj — HackShield Graduate Hackathon 2026, défi Data & AI
**Branche :** `BRANCH_ATLASMIND` · Kit de départ d'origine : [docs/kit/README_KIT.md](docs/kit/README_KIT.md) · Rapport : [docs/rapport/ATLASMIND_VeriClaim_Rapport.pdf](docs/rapport/ATLASMIND_VeriClaim_Rapport.pdf)

| Résultats | 4 cas officiels | Jeu de test (22 cas) |
|---|---|---|
| Décision + routage exacts | **4 / 4** | **21 / 22** (moteur initial v0 : 19 / 22) |
| Revue fraude — précision / rappel / F1 | 1,00 / 1,00 / 1,00 | 1,00 / 1,00 / 1,00 (v0 : 1,00 / 0,50 / 0,67) |
| Taux de revue humaine (prédit / attendu) | 50 % / 50 % | 40,9 % / 45,5 % |
| Clauses obligatoires citées · citations invalides | 100 % · 0 | 100 % · 0 |
| Latence médiane · coût | ≈ 1,5-30 ms / dossier selon la machine · **0 €** (100 % local) | |
| Extraction (champs lus correctement) · citations qui soutiennent la décision | 6 / 6 · 4 / 4 | 58 / 59 · 22 / 22 |
| Classifieur d'images VehiDE (1 000 photos de validation) | exactitude du type principal **0,753** · gravité 0,659 · mAP 0,737 | |
| Tests automatisés | **100 / 100** (avec et sans modèle d'images) | |

Détail et erreurs : [results/metrics-eval-holdout.md](results/metrics-eval-holdout.md), [results/metrics-synthetic-dataset.md](results/metrics-synthetic-dataset.md), moteur initial : [results/metrics-eval-holdout-v0-baseline.md](results/metrics-eval-holdout-v0-baseline.md). Protocole du jeu de test : [data/eval-holdout/README.md](data/eval-holdout/README.md).

![Vue dossier : revue fraude](docs/screenshots/3-case-fraud-review.png)

---

## 1. Installation

Python 3.11 à 3.14 (vérifié sur 3.13 et 3.14). Aucune clé API n'est nécessaire. Le modèle d'images est optionnel (section 5).

```bash
python -m venv .venv
.venv\Scripts\activate             # macOS / Linux : source .venv/bin/activate
pip install -r requirements.txt
```

> Windows + OneDrive : si `pip` échoue avec « filename too long », créez l'environnement dans un chemin court (`python -m venv C:\venvs\vericlaim`).

## 2. Lancer la démo (une commande)

```bash
python -m vericlaim serve          # puis ouvrir http://127.0.0.1:8000
```

| Écran | Ce qu'on y voit |
|---|---|
| **Dossiers** | 27 dossiers (4 officiels, 1 démo du kit, 22 de test) + ceux créés via « Nouveau dossier », filtres par issue et par jeu |
| **Nouveau dossier** | déclaration de sinistre (police, date, type, montant, circonstances) + dépôt des pièces par glisser-déposer (photo SVG/PNG/JPG, devis PDF/TXT, 5 Mo max) ; bouton « Remplir avec le dossier de démo » ; à l'envoi, la chaîne complète traite le dossier et ouvre sa décision. Pièces enregistrées dans `var/uploads/` (ignoré par git), noms de fichiers nettoyés, formats dangereux refusés, SVG servis sans script. Pour chaque **vraie photo**, la vue dossier affiche l'analyse du classifieur VehiDE : type de dommage, gravité, confiance vs seuil 0,55, zone (déclarée) ; sous le seuil → revue humaine |
| **Vue dossier** | décision, montant, confiance, jauge de fraude ; frise de la chaîne avec le temps de chaque agent ; pièces (photos, devis) ; EvidenceStore avec preuves citées ; « Pourquoi cette décision » : règles 1 à 6, clauses citées, signaux pondérés (survoler un signal surligne ses preuves) ; erreurs ; brouillon de lettre |
| **Simulation** (dans la vue dossier) | retirer une pièce, changer la date, le montant ou le récit, rejouer la chaîne et voir la décision changer |
| **File de revue** | dossiers non tranchés ; approuver, demander une pièce, refuser (motif obligatoire) ; piste d'audit dans `var/reviews.json` |
| **Évaluation** | jeu de test vs cas officiels vs moteur v0, matrice de confusion, score de fraude seul selon le seuil, erreurs restantes, latence par étape ; qualité des étapes : extraction champ par champ, exécution des agents, soutien des citations ; encadré « Limites connues » |

Parcours de démo conseillé (5 min) : **Nouveau dossier** → « Remplir avec le dossier de démo » → Envoyer (couvert 1 550 €) → `CLM-SYN-001` (normal, couvert 1 550 €) → `CLM-SYN-003` (revue fraude, 4 signaux) → simulation sur `CLM-SYN-001` : décocher le devis → revue humaine (C-03) → `CLM-HO-012` (photo déjà réglée en 2025) → **Nouveau dossier** avec une vraie photo de voiture accidentée (modèle installé) → onglet Évaluation.

L'ancienne interface Streamlit reste disponible : `streamlit run app.py`.

| | |
|---|---|
| ![Dossiers](docs/screenshots/1-inbox.png) | ![Évaluation](docs/screenshots/6-evaluation.png) |
| ![Couvert](docs/screenshots/2-case-covered.png) | ![Photo réutilisée](docs/screenshots/4-case-reused-photo.png) |

**Vraie photo téléversée, analysée par le classifieur VehiDE** — type « pièce manquante », gravité modérée, confiance 0,89 (seuil 0,55), zone déclarée ; dossier couvert 4 350 € (devis − franchise) :

![Photo réelle analysée par le modèle](docs/screenshots/10-real-photo-vehide.png)

<sub>Photo : « Car crash 1.jpg », Thue, domaine public, Wikimedia Commons (commons.wikimedia.org/wiki/File:Car_crash_1.jpg). Elle n'est pas versionnée dans le dépôt.</sub>

## 3. Ligne de commande

```bash
python -m vericlaim run data/synthetic-dataset/claims.json        # 4 cas officiels, JSON dans results/runs/
python -m vericlaim run data/sample-claim/claim.json              # dossier démo du kit (autre format)
python -m vericlaim run data/synthetic-dataset/claims.json --json # décisions complètes
python -m vericlaim metrics                                       # les deux jeux + toutes les métriques du rapport
python -m vericlaim evaluate data/eval-holdout                    # un seul jeu
python -m vericlaim download-model                                # modèle VehiDE (GitHub Release) -> models/
python -m pytest -q                                               # 100 tests
python docs/rapport/build_pdf.py                                  # régénère le PDF du rapport (Edge/Chrome)
```

Exemple de sortie : [results/example-decision.json](results/example-decision.json).

## 4. Architecture

```text
dossier ─► intake (validation) ─► agents spécialistes EN PARALLÈLE ──────────► EvidenceStore
                                   ├─ formulaire (form)                           │
                                   ├─ devis .txt / .pdf (pypdf, regex)            │
                                   ├─ image : SVG du kit | photo : qualité, EXIF, │
                                   │          empreintes, classifieur VehiDE ONNX │
                                   ├─ police (contract)                           │
                                   └─ historique : photo déjà présentée ?         │
                                                                                  ▼
                 auditeur de cohérence ─► agrégateur fraude ─► recherche de clauses (TF-IDF)
                                                                                  │
                                         validation du schéma officiel ◄──────────┘
                                                     │
                                     arbitre AVEUGLE (ne lit que l'EvidenceStore)
                                                     │
                                    contrôle des citations ─► Décision JSON ─► API / console
```

| Module | Rôle | Déterministe ? |
|---|---|---|
| [vericlaim/intake.py](vericlaim/intake.py) | Valide le dossier, les types et la présence des fichiers | oui |
| [vericlaim/agents/](vericlaim/agents/) | Chaque agent lit ses pièces et écrit des preuves `ev-...` | oui (modèle de vision : probabiliste) |
| [vericlaim/history.py](vericlaim/history.py) | Photo réutilisée : SHA-256 + empreinte perceptuelle vs sinistres réglés | oui |
| [vericlaim/consistency.py](vericlaim/consistency.py) | Recoupe : dates, montants, zones (déclaration / devis / photo), EXIF, période, pièces manquantes | oui |
| [vericlaim/fraud.py](vericlaim/fraud.py) | Score = 1 − Π(1 − poidsᵢ), chaque signal relié à ses preuves | oui |
| [vericlaim/contract.py](vericlaim/contract.py) | Retrouve les clauses pertinentes (TF-IDF) et les dépose dans l'EvidenceStore | oui |
| [vericlaim/arbiter.py](vericlaim/arbiter.py) | Décide à partir de l'EvidenceStore seul ; chemin de règles ; rejette toute citation inexistante | oui |
| [vericlaim/pipeline.py](vericlaim/pipeline.py) | Orchestrateur : agents en parallèle, erreurs, chronométrage par étape et par agent | oui |
| [vericlaim/evaluate.py](vericlaim/evaluate.py) | Métriques, faux positifs / négatifs, sensibilité des seuils | oui |
| [vericlaim/letter.py](vericlaim/letter.py) | Brouillon de lettre au client, sans accusation | oui |
| [api.py](api.py), [web/](web/) | API FastAPI et console du gestionnaire (HTML/CSS/JS, sans build) | - |

### Règles non négociables respectées
- **Arbitre aveugle** : `arbiter.decide(store)` ne reçoit que l'EvidenceStore (ses autres paramètres sont des seuils numériques) ; `test_arbiter_is_blind` supprime les pièces du disque et vérifie que la décision est identique.
- **Citations vérifiées** : chaque `ev-...` et chaque `C-xx` cité doit exister dans l'EvidenceStore ; sinon la décision est rejetée (`citation_invalid`) et le dossier part en revue humaine.
- **Erreurs observables** : `invalid_input`, `low_quality`, `extraction_failed`, `citation_invalid` apparaissent dans la sortie et dans la console, avec l'étape concernée.
- **Fraude ≠ preuve** : un score élevé ou une contradiction envoie en revue fraude, jamais en refus automatique (clause C-04) ; la console ne permet pas de refuser sans motif.

### Ordre de décision de l'arbitre
1. Type de sinistre sans garantie dans la police → **non couvert** (C-02 pour une panne mécanique)
2. Sinistre hors période de validité → **non couvert** (C-01)
3. Pièce manquante ou illisible → **revue humaine** (C-03), risque de fraude « non évalué »
4. Contradiction matérielle ou score ≥ 0,5 → **revue fraude** (C-01, C-04)
5. Doute faible (score ≥ 0,3 ou dossier ambigu) → **revue humaine** (C-01)
6. Sinon → **couvert**, montant = devis − franchise (C-01, C-05) ; si confiance < 0,70 → validation humaine

**Confiance** = complétude des pièces exigées × plus faible confiance d'extraction des preuves utilisées × accord des signaux (1 − score pour une décision automatique). Les trois facteurs sont rendus avec la décision (`confidence_breakdown`).

## 5. Modèle d'image (VehiDE)

Le notebook [notebooks/vehide_damage_classifier.ipynb](notebooks/vehide_damage_classifier.ipynb) entraîne sur Kaggle un ResNet-18 (poids ImageNet) à deux têtes — type de dommage multi-étiquette, gravité — et l'exporte en ONNX. Procédure : [notebooks/README.md](notebooks/README.md).

**Résultats** (split de validation VehiDE, 1 000 images ; 4 000 images d'entraînement, 4 époques, 3,3 min sur GPU T4) — fichier [results/vehide_metrics.json](results/vehide_metrics.json) :

| Exactitude du type principal | Exactitude de la gravité | mAP macro | F1 micro / macro (seuil 0,5) |
|---|---|---|---|
| **0,753** | 0,659 | 0,737 | 0,647 / 0,644 |

F1 par type : vitre brisée 0,78 · rayure 0,69 · pièce manquante 0,65 · feu cassé 0,63 · enfoncement 0,62 · déchirure 0,62 · perforation 0,50.

**Installer le modèle entraîné (une commande, aucun compte nécessaire) :**

```bash
pip install -r requirements-vision.txt     # onnxruntime
python -m vericlaim download-model         # télécharge damage_classifier.onnx (45 Mo) + labels depuis la GitHub Release, dans models/
```

Les fichiers du modèle ne sont jamais versionnés (`models/` est ignoré par git) : ils sont publiés dans la Release `vehide-model-v1` du dépôt.

**Sans modèle**, VeriClaim fonctionne normalement : une photo réelle est contrôlée (taille, netteté, date EXIF, empreinte de réutilisation) mais son dommage n'est **pas deviné** → `extraction_failed` → revue humaine. Avec le modèle, une prédiction sous 0,55 de confiance → `low_quality` → revue humaine. Les images VehiDE ne sont jamais versionnées.

## 6. Choix techniques

- **Pas de LLM dans la décision.** Règles explicites + extraction déterministe : reproductible, gratuit, chaque conclusion est vérifiable.
- **On paie le devis, pas la déclaration** : le montant éligible vient de la pièce justificative.
- **Score de fraude = risque de paiement injustifié** : si le contrat exclut déjà le sinistre, aucun paiement n'est en jeu et le score est ramené à 0 (les signaux restent affichés).
- **Agents en parallèle** (pool de threads), fusion dans l'ordre des pièces : même sortie qu'en séquence (testé). Gain nul aujourd'hui (agents de quelques ms), utile avec la vision ou un OCR.

## 7. Limites connues
- Les images du kit sont des SVG synthétiques : l'agent les analyse (marqueurs rouges + description), ce n'est pas de la vision par ordinateur.
- Classifieur VehiDE : **pas de classe « intact »** (toutes les images VehiDE sont endommagées) ; **zone non estimée** (VehiDE n'annote pas la pièce du véhicule : la zone affichée est celle déclarée) ; **gravité dérivée de la surface annotée** (< 2 % mineur, 2-10 % modéré, > 10 % sévère), pas d'une expertise. Sa confiance est **trop optimiste hors de son domaine** : une photo de rue sans dommage, recadrée de notre photo de test, obtient « vitre brisée » à 0,89, et de l'herbe « rayure » à 0,57-0,61. Le seuil de 0,55 filtre les prédictions incertaines, pas les images hors sujet : la décision finale reste au gestionnaire.
- La détection de photo réutilisée ne voit que l'historique fourni (`history.json`).
- Extraction du devis par expressions régulières : une mise en page très différente échoue (proprement, en `extraction_failed`).
- Poids des signaux de fraude fixés à la main ; jeu de test de 22 cas, rédigé par l'équipe : chaque pourcentage est très incertain. Erreur restante assumée : `CLM-HO-022` (écart de 15 % accepté, tolérance 25 %).
- Polices Google (IBM Plex, Source Serif) chargées par la console si Internet est disponible ; sinon polices système.

## 8. Transparence
Un assistant de programmation IA a été utilisé pendant le développement, y compris pour le jeu de test, la console web et le rapport. Le jeu de test a été figé dans git (commit « data: add 22-case hidden evaluation split », 9 décembre 2026) avant toute lecture du code de décision. Tout le code a été relu, exécuté et compris par l'équipe, qui en assume les choix.

## Données et licences
- Dossiers, polices et contrat : synthétiques, fournis par le kit (`data/`) ; jeu de test synthétique de l'équipe (`data/eval-holdout/`).
- VehiDE : Kaggle (`hendrichscullen/vehide-dataset-automatic-vehicle-damage-detection`), licence Apache 2.0 indiquée — images non versionnées.
- Aucune donnée personnelle ni secret dans le dépôt. Les adresses e-mail de l'équipe figurent uniquement dans la version du rapport remise aux organisateurs.

_Derniere verification : installation depuis un clone neuf, 100 tests OK._
