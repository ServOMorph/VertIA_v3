# Changelog

## v0.11.0 - 2026-11-28

### Ajouté
- Galerie web (`run_galerie.py`, port 5000) : clé d'accès, écran d'entrée, vignettes sans doublon, Garder, Supprimer vers une corbeille, Copier le chemin, vidéos longues en tête.
- `outils/video_longue.py` : prolongation d'une vidéo par dernière image puis image vers vidéo, reprise possible.
- `outils/chemins/` : liste des chemins du disque pour un artifact privé.
- Moteur Piper (sans jeton GPU) ; moteur llama.cpp LFM3 et capacités `texte.utilitaire`, `vision.lire`, `vision.decrire` (`VERTIA_LLAMACPP_PORT`) ; benchmark à cas verrouillés.

### Modifié
- `video.generer` : description facultative en image vers vidéo.
- Livraison : le dossier de travail de l'essai est supprimé après une livraison réussie.

### Corrigé
- `tests/test_engine_lifecycle.py` ne dépend plus de l'ordre de collecte.

### Vérifié
- Suite complète : 1239 tests verts (2026-11-28).

## v0.10.0 - 2026-11-26

### Ajouté
- Section « IA locale et GPU » dans `.claude/CLAUDE.md` ; commande `maintenance` et `regles_validation.md` suivies par git.

### Modifié
- `run.py` : rechargement automatique désactivé par défaut, activé par `--reload` (`--no-reload` accepté sans effet).
- `vertia_gen.py` : interrogation de l'état toutes les secondes au lieu de toutes les 0,1 s.

### Corrigé
- `vertia_gen.py` : une coupure réseau passagère (WinError 10048 constaté) est réessayée ; code 9 après 10 coupures consécutives.

## v0.9.0 - 2026-11-24

### Ajouté
- File de générations commune `/image` et `/video` (`modules/image/static/file.js`) : images avant vidéos, nombre illimité par description, annulation par génération et globale, progression estimée.
- `_orchestration/veilleur_reprise.py` (lancé par `run.py`) : relance creation_llm après les générations quand le portail est inactif.
- Nouvelles tentatives automatiques des demandes sur refus mémoire, GPU occupé ou erreur moteur (`VERTIA_REESSAIS_AUTO`, 5 par défaut, délais 60 s à 15 min) ; `ComfyQwenEngine.reessayer_connexion`.

### Modifié
- `MemoryGuard` attend jusqu'à 180 s que la RAM redescende (`VERTIA_RAM_ATTENTE_S`) et ignore le plafond RAM pour un moteur déjà chargé et réutilisé.
- `ProcessOwner` attend 90 s après l'arrêt forcé d'un moteur volumineux (`delai_apres_kill`).

### Corrigé
- Vidéos enchaînées refusées pour « RAM à 9x % » alors que le moteur était déjà chargé ; coupures ComfyUI de moins de 2 minutes pendant le chargement de l'encodeur.

## v0.8.0 - 2026-11-21

### Ajouté
- Page `/image` (`modules/image/static/`) et lien de la carte Image de l'accueil ; `image.generer` accepte le mode `edit` avec 1 à 3 images de référence de l'inbox ; génération réelle avec référence validée.
- `ArbitreGpu.reserver` et route `POST /api/ollama/charger` : l'interface ouverte réserve le jeton sans charger de modèle, gemma4:12b se charge à l'ouverture de Discussion.
- Avertissement `vertia.lag` si la boucle du portail reste bloquée plus de 2 s ; l'étape en échec est nommée dans les erreurs de la page `/image`.

### Modifié
- Plus de préchargement Ollama au démarrage (`VERTIA_PRELOAD_OLLAMA=1` pour le rétablir).
- Chat : charte du portail (vert) à la place du design IA_V7, sans suivi du thème Windows (`chat.css`).

### Corrigé
- Le bail du jeton GPU hérité d'une instance précédente expirait en cours de génération : renouvellement immédiat après l'acquisition (`gpu/verrou.py`).

## v0.7.0 - 2026-11-21

### Corrigé
- Accueil : la carte d'un module sans lien (Image) ouvrait `/null` (404) ; elle reste informative (`src/vertia/static/js/accueil.js`).

### Ajouté
- `scripts/benchmark_texte_methodes.py`, `scripts/benchmark_texte_direct.py`, `_docs/benchmark_texte_methodes.md` : règle d'IA locale mesurée (portail 5,6 s/appel, direct 0,64 s, jeton par appel exclu).

## v0.6.0 - 2026-11-21

### Ajouté
- Gate benchmark de la retouche dialoguée : `scripts/benchmark_retouche_gate.py`, `benchmarks/retouche_gate/` (6 images, 24 zones de référence) ; 21/24 zones IoU >= 0,5, JSON 6/6.
- Veille du 2026-11-19 et benchmarks associés versionnés (`veille/`, `benchmarks/veille/`, `scripts/benchmark_*_veille.py`).
- Phase 7-ter dans `roadmap_portail.md` : LFM3 comme utilitaire texte et vision.

### Modifié
- granite4.2:8b et le fichier partiel MOSS-Image supprimés (hors dépôt).

## v0.5.0 - 2026-11-20

### Ajouté
- GPU réservé tant que l'interface est ouverte (`ReservationUi`, variable `VERTIA_RESERVER_GPU_UI`), besoin en jeton de Qwen déclaré (`MemoryNeeds.jeton_gb`).
- Capacité `image.analyser` (dialogue gemma4:12b, repérage de zones qwen2.5vl) et outil « Retouche dialoguée » de l'Atelier (routes `/api/analyse`).
- Design du chat repris d'IA_V7 (`chat.css`).
- `_docs/conception_retouche_dialoguee.md`.

### Modifié
- Roadmaps : `roadmap_portail.md` seule source des actions, `roadmap_vertia_v1.md` et `roadmap_orchestration.md` archivées ; creation_3d et WorldModel abandonnés. `run_codex.ps1` remplacé par la version du kit.

### Corrigé
- Lecture du JSON du dialogue tolérante au texte environnant ; gemma4 sans réflexion (157 s -> 46 s par tour).

## v0.4.0 - 2026-11-19

### Ajouté
- Modules du portail : voix (Chatterbox, Kokoro, Whisper), musique (ACE-Step, branchement de la génération de CreaZik_V3), vidéo (WanGP), chat (`chat.generer`, commandes /help /write /rgpd, capture, export typé, changement de modèle) ; Atelier servi sous `/atelier/`.
- Veille et benchmarks (`veille/`, `benchmarks/veille/`, `scripts/benchmark_*_veille.py`) ; phase 7-bis de la roadmap.
- Logo VertIA : arbre-circuit.

### Corrigé
- Verrou GPU : repli en thread quand la boucle asyncio ne permet pas les sous-processus (serveur à rechargement sous Windows), cause de l'échec de la retouche IA dans l'UI.
- Erreurs de demande jamais vides, trace complète journalisée, sortie de ComfyUI dans `data/logs/comfy_qwen.log`.

## v0.3.0 - 2026-11-16

### Ajouté
- Portail : registre de modules (`modules/`), chemins par `config/chemins.toml`, API `/api/v1`, commande `vertia_gen.py` avec boucle demande / essai / retour et livraison dans `outbox/`, écran d'accueil par activité, verrou GPU pris par le portail (creation_llm en pause puis reprise vérifiée).
- Modules : image (`image.generer`, `image.retoucher` par masque depuis `inbox/`), Atelier (éditeur d'image local avec outil Retouche IA, port 4320).
- Outils : `outils/deplacer_poids.py` (déplacement de poids avec jonction, simulation, retour arrière), banc des agents (`outils/bench_agents.py`), comparaison LFM3 (`outils/comparer_lfm3.py`).
- Documentation : `_docs/architecture_portail.md`, `_docs/migration_module.md`, `_docs/benchmark_agents.md`, `_docs/lfm3.md`.

### Modifié
- Poids ComfyUI-Qwen déplacés vers `models/comfy/` (54 Go, jonctions). Kit de protocole v6.5. `run_codex.ps1` : `-Model` et `-Effort`.
- Orchestration : session `shorts`, vérification automatique de la reprise de creation_llm (`verif_reprise.py`).

## v0.2.0 - 2026-11-13

### Ajouté
- Orchestration des sessions IA locales : jeton VRAM par script, contrôle anti-secrets avant push, protocole v2, reprise automatique après redémarrage (tâche Windows), 31 tests.
- Commande /telephone (kit VibeObs).

## v0.1.0 — 2026-10-31
- Création du dépôt, protocole vibecoding (zone vertia), kit de délégation Codex/OpenCode.
- Roadmap V1, architecture, recherche vidéo locale.
- Fondations : FastAPI, run.py (autoreload + navigateur), SQLite à migrations, bus SSE, préférences UI, interface à panneaux masquables, charte SérénIA Tech.
