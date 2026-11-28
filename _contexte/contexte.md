# Contexte — vertia

## Objectif (immuable sauf décision explicite)
Studio d'IA 100 % locale pour novices : un chat orchestrateur pilote la génération d'images (Qwen/ComfyUI), de musique (ACE-Step) puis de vidéo, avec file d'attente et gestion optimisée de la VRAM (RTX 4060 8 Go).

## Stack / contraintes techniques (stable, rarement modifié)
Python 3.11+ / FastAPI / SQLite, front HTML/CSS/JS vanilla, Ollama, ComfyUI (API), ACE-Step (API), pytest + Playwright

## État actuel (réécrit intégralement à chaque /close)
Portail v0.11.0 : phases 1 à 7 de `roadmap_portail.md` faites ; 7-bis codée (tests à l'écran restants) ; 7-ter : lot 1 et benchmark prêts, mesures réelles à faire ; puis 11 ; 8 à 10 abandonnées.
Nouveaux : moteur Piper, `video.generer` sans prompt en i2v, capacités LFM3, dossier de travail effacé après livraison.
Outils hors portail : galerie web port 5000 (exposée par tunnel), vidéo longue, chemins du disque (artifact privé).
creation_llm en entraînement (pas 68820 au 2026-11-28) ; reprise automatique après les générations constatée.
Tests : voir `CHANGELOG.md` v0.11.0 ; blocage intermittent du portail de cause inconnue ; FLUX 3 Klein en attente de licence.

## Décisions structurantes (append only — 10 entrées max, 5 lignes max/entrée, archiver au-delà)
- 2026-11-18 : chat dans le cœur du portail plus module `chat.generer` sur le moteur ollama partagé ; ports IA_V7 retenus (/help, /write, /rgpd, capture, export typé, changement de modèle, renommage) ; mode Code, /controle_pc, taskkill écartés.
- 2026-11-19 : demandes rangées en phase 7-bis (VRAM à l'ouverture de l'UI, design IA_V7, retouche dialoguée) ; copie séparée de ComfyUI pour FLUX 3 ; logo VertIA remplacé.
- 2026-11-20 : roadmap_portail.md seule source des actions, creation_3d et WorldModel abandonnés ; retouche dialoguée = gemma4:12b (dialogue, sans réflexion) puis qwen2.5vl (zones), dans l'Atelier ; interrupteur Codex = drapeau de l'utilisateur, jamais contourné.
- 2026-11-21 : LFM3 adopté comme utilitaire texte + vision (phase 7-ter), gemma4:12b reste le modèle de discussion ; granite4.2:8b supprimé ; gate de la retouche dialoguée = `scripts/benchmark_retouche_gate.py` (6 images, références tracées par Claude, à valider).
- 2026-11-21 : Règle d'IA locale mesurée (`_docs/benchmark_texte_methodes.md`) : portail pour image/musique/voix/vidéo et texte < 20 appels ; texte >= 20 appels = un seul jeton pour le lot puis Ollama direct ; jamais un jeton par appel ; transmise à VibeObs (action P2 du kit, trois validations à venir).
- 2026-11-21 : Modèles à la demande : plus de préchargement au démarrage, jeton GPU réservé sans modèle à l'ouverture de l'UI, gemma chargé à l'ouverture de Discussion et déchargé avant toute génération ; chat en charte verte du portail ; page `/image` (références par `image.generer` mode `edit`).
- 2026-11-24 : Générations longues sans intervention : plafond RAM ignoré pour un moteur déjà chargé, nouvelles tentatives automatiques (5 max, 60 s à 15 min) sur refus mémoire, GPU occupé ou erreur moteur ; file non persistante, `run.py --no-reload` pour les longs runs ; veilleur de reprise de creation_llm accepté.
- 2026-11-26 : `run.py` sans rechargement par défaut (`--reload` pour le développement) ; rejeu des demandes interrompues à coder seulement si un plantage survient ; règle « IA locale et GPU » du kit inscrite dans `.claude/CLAUDE.md`.
- 2026-11-28 : Confidentialité : prompts et générations de l'utilisateur jamais lus ni regardés (exception : prompts des demandes d'autres sessions ou lancées à sa demande par Claude).
- 2026-11-28 : Galerie web hors portail (port 5000, clé obligatoire, suppression vers corbeille) exposée par le tunnel ; dépôt public, donc aucune adresse, clé ni nom personnel versionné.
