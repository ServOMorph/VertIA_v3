# Contexte — vertia

## Objectif (immuable sauf décision explicite)
Studio d'IA 100 % locale pour novices : un chat orchestrateur pilote la génération d'images (Qwen/ComfyUI), de musique (ACE-Step) puis de vidéo, avec file d'attente et gestion optimisée de la VRAM (RTX 4060 8 Go).

## Stack / contraintes techniques (stable, rarement modifié)
Python 3.11+ / FastAPI / SQLite, front HTML/CSS/JS vanilla, Ollama, ComfyUI (API), ACE-Step (API), pytest + Playwright

## État actuel (réécrit intégralement à chaque /close)
Portail v0.8.0 : phases 1 à 7 de `roadmap_portail.md` faites ; phase 7-bis codée, gate de la retouche dialoguée atteint (21/24 zones, références à valider), reste des tests manuels à l'écran ; phase 7-ter (LFM3) puis 11 à venir ; phases 8 à 10 abandonnées.
Modèles à la demande : aucun chargement au démarrage, l'interface ouverte réserve le jeton `vertia` sans modèle, gemma4:12b se charge à l'ouverture de Discussion ; page `/image` et références (`image.generer` mode `edit`) validées en réel le 2026-11-21 ; chat en charte verte.
Blocage intermittent du portail (« signal timed out ») de cause inconnue, suivi par l'avertissement `vertia.lag` ; creation_llm détient le jeton GPU depuis 21:09. Suite : 1080 tests verts (2026-11-21, avant deux modifications mineures).
FLUX 3 Klein en attente de la licence de l'utilisateur ; règle d'IA locale mesurée transmise à VibeObs (action P2 du kit).

## Décisions structurantes (append only — 10 entrées max, 5 lignes max/entrée, archiver au-delà)
- 2026-11-13 : Reprise auto des tâches GPU après redémarrage via `reprise_auto.py` + tâche Windows `VertIA_reprise_auto` ; pause Windows Update jusqu'au 2026-12-18.
- 2026-11-16 : Toute demande GPU passe avant creation_llm (reprise seule) ; toute demande d'IA locale passe par `vertia_gen.py` (ligne dans CLAUDE.md, diffusion aux autres sessions après la phase 5).
- 2026-11-16 : Délégation par type de tâche selon `_docs/benchmark_agents.md` ; relance du benchmark à l'apparition d'un modèle ou après deux échecs.
- 2026-11-16 : Poids de modèles déplacés vers `models/` avec jonction ; LFM3 évalué, décision d'usage en attente.
- 2026-11-18 : chat dans le cœur du portail plus module `chat.generer` sur le moteur ollama partagé ; ports IA_V7 retenus (/help, /write, /rgpd, capture, export typé, changement de modèle, renommage) ; mode Code, /controle_pc, taskkill écartés.
- 2026-11-19 : demandes rangées en phase 7-bis (VRAM à l'ouverture de l'UI, design IA_V7, retouche dialoguée) ; copie séparée de ComfyUI pour FLUX 3 ; logo VertIA remplacé.
- 2026-11-20 : roadmap_portail.md seule source des actions, creation_3d et WorldModel abandonnés ; retouche dialoguée = gemma4:12b (dialogue, sans réflexion) puis qwen2.5vl (zones), dans l'Atelier ; interrupteur Codex = drapeau de l'utilisateur, jamais contourné.
- 2026-11-21 : LFM3 adopté comme utilitaire texte + vision (phase 7-ter), gemma4:12b reste le modèle de discussion ; granite4.2:8b supprimé ; gate de la retouche dialoguée = `scripts/benchmark_retouche_gate.py` (6 images, références tracées par Claude, à valider).
- 2026-11-21 : Règle d'IA locale mesurée (`_docs/benchmark_texte_methodes.md`) : portail pour image/musique/voix/vidéo et texte < 20 appels ; texte >= 20 appels = un seul jeton pour le lot puis Ollama direct ; jamais un jeton par appel ; transmise à VibeObs (action P2 du kit, trois validations à venir).
- 2026-11-21 : Modèles à la demande : plus de préchargement au démarrage, jeton GPU réservé sans modèle à l'ouverture de l'UI, gemma chargé à l'ouverture de Discussion et déchargé avant toute génération ; chat en charte verte du portail ; page `/image` (références par `image.generer` mode `edit`).
