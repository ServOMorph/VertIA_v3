# Signals — vertia   (MAJ 2026-11-24)

## Actions ouvertes
<!-- ≤ 20 entrées (ligne « Backlog » exclue) ; dette et findings non urgents -> _contexte/backlog.md -->
Toutes les actions et le backlog sont suivis dans `roadmap_portail.md` (phase 7-bis et section « Actions ouvertes hors phase »), depuis le 2026-11-20.
- [à transférer vers visioaide] `gemma4:e4b` reste chargé « Forever » par le backend VisioAide (`AIDE_VISIO_OLLAMA_KEEP_ALIVE` défaut -1, `config.py:91`) ; à corriger dans cette session, aucune écriture faite chez elle (règle : jamais d'écriture dans les autres sessions). fait quand: la session VisioAide a changé le défaut ou l'utilisateur a tranché. réf: `roadmap_portail.md` phase 7-bis.
- [P2] Supprimer les 51 dossiers `.tmp_*` et `.codex-test-*` de la racine (droits NTFS hérités de Codex, suppression refusée sans terminal administrateur) ; décider du sort de `.tmp_bench`. fait quand: `Get-ChildItem -Force -Directory` ne liste plus ces motifs à la racine. réf: `roadmap_portail.md` action 12.
- [P2] File de demandes non persistante : un redémarrage du portail (rechargement automatique de `src/`, plantage) marque les demandes en attente ou actives « Interruption du serveur ». Pour un long run : `python run.py --no-reload`, sans toucher à `src/`. fait quand: décision de rejouer les demandes interrompues au démarrage, ou usage de `--no-reload` acté. réf: `src/vertia/demandes/service.py`, `roadmap_portail.md` action 13.

## Contexte chaud
- Pause GPU utilisateur : non (levée le 2026-11-23 21:52 sur demande de l'utilisateur pour une file nocturne). Un `unhold` ne se fait que sur ordre de l'utilisateur. Jeton GPU : `python _orchestration/vram_lock.py status`.
- Portail : plus aucun modèle au démarrage ; l'interface ouverte (accueil, chat) réserve le jeton, pas les pages /image et /video. Avec rechargement automatique (défaut), toute modification de `.py`, `.js` ou `.html` sous `src/` redémarre le portail et interrompt la file ; les statiques de `modules/` ne le font pas.
- Reprise de creation_llm : `_orchestration/veilleur_reprise.py` (lancé par `run.py`, désactivable par `VERTIA_SANS_VEILLEUR`) relance l'entraînement quand le portail est inactif ; constaté `REPRISE_OK` aux pas 54350 (2026-11-23 00:37) et 59430 (2026-11-24 01:28). Au 2026-11-24 03:24 : jeton détenu par `vertia`, creation_llm en file.
- File nocturne du 2026-11-23 : 18 images et 4 vidéos livrées ; 2 vidéos refusées pour RAM 94 % (garde mémoire appliquée à un moteur déjà chargé), relancées après correction ; nouvelles tentatives automatiques ajoutées (`reessais_auto`, 5 par défaut). Hypothèse de cause non mesurée ; l'effet sur de longs runs reste à constater.
- Blocage intermittent du portail (« signal timed out », constaté le 2026-11-21 et le 2026-11-22 20:2x, boucle bloquée 37,5 s, Ollama sain) : cause non identifiée, action 8 de `roadmap_portail.md`.
- Test dépendant de l'ordre : `tests/test_engine_lifecycle.py::test_external_comfy_without_gpu_measurement_refuses_handoff` importe `REAL_HEALTH` de `test_tools` ; passe en suite complète, échoue seul.
- Règle d'IA locale mesurée (`_docs/benchmark_texte_methodes.md`) : inscrite en action P2 dans le `signals.md` du kit par VibeObs Général (2026-11-21) ; trois validations utilisateur à venir après son tri, rien écrit dans un CLAUDE.md.
- Résidus non commités après `/close` : `.claude/commands/maintenance.md`, `_contexte/maintenance_retours.md`, `regles_validation.md` (origine non vérifiée dans cette session), dossiers `.codex-test-*` et `.tmp_*`.

## Dernière session (2026-11-23 et 2026-11-24)
# Session du 2026-11-24

## Décisions prises
- File d'attente commune /image et /video (images avant vidéos, nombre illimité, annulation, progression) ; l'utilisateur la valide après la file nocturne (18 images, 4 vidéos).
- Garde mémoire : attente jusqu'à 180 s, puis plafond RAM ignoré pour un moteur déjà chargé ; nouvelles tentatives automatiques (5 max, 60 s à 15 min) sur refus mémoire, GPU occupé ou erreur moteur, pour des générations de plusieurs jours sans intervention.
- Veilleur de reprise de creation_llm accepté par l'utilisateur (automatisation) ; maintenance.md : limite prudente et chemins sensibles confirmés.
- Ménage de la racine : le reste des 51 dossiers demande un terminal administrateur (non forcé).

## Livrables produits ou modifiés
- `modules/image/static/` (file.js, image.js/html), `modules/video/static/` : file commune, annulation, progression.
- `src/vertia/jobs/arbiter.py`, `resources/monitor.py`, `demandes/service.py`, `config.py`, `engines/comfy_qwen.py`, `engines/process.py`, `app.py` : garde mémoire, nouvelles tentatives, reprise des coupures ComfyUI, arrêt de moteur plus patient.
- `_orchestration/veilleur_reprise.py`, `run.py` : veilleur de reprise.
- Tests : 1012 verts (suite complète, `.venv`) ; `tests_manuels.md` : sections de la file validées et supprimées, section Veilleur conservée.

## Hypothèses validées / invalidées
- VALIDE : file de bout en bout (images puis vidéos, retouches) ; reprise de l'entraînement par le veilleur (pas 54350 puis 59430).
- INVALIDE : « le travailleur vidéo redémarre à chaque demande » (il est réutilisé) ; Ollama figé (sain, le blocage venait de la boucle du portail).
- EN ATTENTE : cause du refus RAM (hypothèse non mesurée, 2 vidéos passées après correction) ; efficacité des nouvelles tentatives sur plusieurs jours ; cause du blocage intermittent du portail.

## Prochaine étape exacte
Lancer la file longue avec `python run.py --no-reload`, relever tout échec (`data/vertia.db`, motif et erreur), puis valider la section Veilleur de `tests_manuels.md` ; supprimer les dossiers temporaires depuis un terminal administrateur.

## Question bloquante pour la session suivante
Faut-il rejouer au démarrage les demandes interrompues par un redémarrage du portail, ou imposer `--no-reload` pour les longs runs ?
