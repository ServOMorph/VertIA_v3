# Roadmap — Génération de clips vidéo

Demande utilisateur du 2026-11-28, prioritaire, juste devant le pré-entraînement de creation_llm. Conception : `_docs/conception_clip.md`.

## Règles d'exécution
- Autonomie complète jusqu'à la livraison du clip test (phases 1 à 5). Sans checkpoint `/compact` (demande de l'utilisateur). Reprise après coupure : `_contexte/journal_session.md` et `outputs/clips/<nom>/projet.json`.
- Délégation : Codex (`_codex/run_codex.ps1`, `high` pour l'état et le GPU, `medium` sinon), Ollama (`ollama_call.py`) pour les textes répétitifs. Aucun sous-agent Claude. Codex indisponible ou deux échecs : Claude code. Chaque délégation inscrite dans `file_agents.md`.
- Fin de phase : tests verts, revue du diff, commit, `pre_push_check.py`, push.
- Blocage : avancer sur ce qui est indépendant et poser la question aussitôt. Information : blocages et livraison.
- Sollicitation obligatoire : téléchargement > 20 Go ou < 100 Go libres sur D:, installation système, suppression de vraies données, dépense.

## Phase 1 — Socle, brief, script et style [EN COURS]
- Environnement `engines/clip/.venv`, paquet `outils/clip/`, `run_clip.py`.
- `projet.json` (états, empreintes, écriture atomique, verrou), client du portail reprenable.
- Étapes brief, script (aide à l'écriture), style (propositions, planches, choix).
- Tests avec portail simulé.

## Phase 2 — Musique et analyse [TODO]
- Propositions, génération des propositions retenues, retouches (graine, paramètres, reprise d'un morceau), choix.
- Analyse : tempo, temps, attaques, énergie, sections, montées et chutes ; graphique de contrôle.
- Tests sur signaux synthétiques à tempo et ruptures connus.

## Phase 3 — Plans, prompts, images et vidéos [TODO]
- Découpage calé sur l'analyse, `plans.json` modifiable et validé.
- Prompts, images de départ, planche de contrôle, vidéos i2v (un essai), reprise.
- Tests : découpage à cas verrouillés, portail simulé.

## Phase 3-bis — Tableau de bord des clips sur le port 5000 (demande du 2026-11-28) [TODO]
- Menée en parallèle des générations, avancée avant l'interface de la phase 7.
- Page ludique (esprit jeu : carte des étapes, progression, succès, animations), lisible sur téléphone : suivi complet, tous les fichiers produits, vue « Tableau de bord » et vue « Cinéma ».
- Lecture seule, derrière la clé de la galerie, limitée à `outputs/clips/`.
- Tests serveur, contrôle navigateur, revue de sécurité (page exposée sur Internet), redémarrage de la galerie, test manuel sur téléphone.
- Avant la mise en ligne (accord du 2026-11-28) : renforcement de l'accès (clé hors du lien envoyé au serveur, sessions qui expirent) ; changement de clé par l'utilisateur à son retour au PC.

## Phase 4 — Montage, transitions, effets, titrage, crédits, export [TODO]
- Peut être développée pendant les générations de la phase 5.
- Rendu en une passe, transitions centrées sur les temps, registre d'effets, titres, crédits, contrôles.
- Tests : rendu de bout en bout sur médias synthétiques, écart coupes/temps mesuré.

## Phase 5 — Clip test autonome de 30 s [TODO]
- Claude fait tous les choix et les consigne dans `outputs/clips/<nom>/choix.md`.
- Workflow complet, contrôles, examen des images, corrections de l'outil.
- Livraison : MP4, bilan (durées réelles, défauts, limites).
- Gate : avis de l'utilisateur.

## Phase 5-bis — Modèle d'images libre pour l'usage commercial [TODO]
- Décision du 2026-11-28 : la licence de Qwen-Image 2.1 réserve l'usage à la recherche ou à l'évaluation ; brancher Z-Image Turbo (Apache 2.0, fichiers présents dans `models/comfy/`) à `image.generer`.
- Choix du modèle dans l'outil de clip et crédits adaptés.
- Codée pendant la phase 5 ; essai réel après les vidéos du clip test (redémarrage du portail nécessaire).

## Phase 6 — Clip co-créé avec l'utilisateur [TODO]
- Sujet donné le 2026-11-28 : promotion d'un événement de l'utilisateur, diffusée sur messagerie et chaîne vidéo, avec invitation à prendre rendez-vous (détails hors dépôt, `data/rencontre_ia/`). Usage commercial : licences des modèles à vérifier avant toute génération ; format pour la chaîne vidéo à confirmer ; diffusion après validation du premier test de l'événement.
- Déroulé pas à pas, une décision à la fois (liste ci-dessous) ; corrections de l'outil.
- Gate : clip et workflow validés par l'utilisateur.

## Phase 7 — Interface dans le portail [TODO]
- Seulement après le gate de la phase 6.
- Module et page du portail sur le même `projet.json` ; maquette validée avant le code ; tests API et navigateur ; tests manuels.

## Décisions que l'utilisateur aura à donner

### Phases 1 à 5 (autonomie)
Aucune prévue. Seulement en cas de blocage ou de seuil de sollicitation, puis :

| # | Moment | Décision |
|---|---|---|
| D1 | Livraison du clip test | Avis : validé, ou défauts à corriger |

### Phase 6 (clip co-créé)
| # | Moment | Décision |
|---|---|---|
| D2 | Brief | Idée, intention, public |
| D3 | Brief | Durée (détermine le temps GPU) |
| D4 | Brief | Format : 9:16 seul ou autre format à ajouter |
| D5 | Brief | Usage prévu, commercial ou non (licences) |
| D6 | Script | Validation ou corrections du script |
| D7 | Style | Choix du style sur le moodboard |
| D8 | Musique | Genre, ambiance, paroles ou instrumental, langue |
| D9 | Musique | Propositions à générer |
| D10 | Musique | Morceau retenu et retouches |
| D11 | Plans | Validation du découpage et des descriptions |
| D12 | Images | Validation ou reprise des images de départ |
| D13 | Vidéos | Accord pour le temps GPU ; nombre d'essais par plan |
| D14 | Montage | Transitions et effets |
| D15 | Titrage | Texte du titre, apparence |
| D16 | Crédits | Noms et mentions |
| D17 | Export | Validation du MP4 ; diffusion éventuelle et lieu |
| D18 | Fin | Validation du workflow : feu vert pour l'interface |

### Phase 7 (interface)
| # | Moment | Décision |
|---|---|---|
| D19 | Maquette | Validation des écrans |
| D20 | Tests manuels | Validation à l'écran |
| D21 | Clôture | Archivage de cette roadmap |
