# Signals — vertia   (MAJ 2026-11-21, nuit)

## Actions ouvertes
<!-- ≤ 20 entrées (ligne « Backlog » exclue) ; dette et findings non urgents -> _contexte/backlog.md -->
Toutes les actions et le backlog sont suivis dans `roadmap_portail.md` (phase 7-bis et section « Actions ouvertes hors phase »), depuis le 2026-11-20.
- [à transférer vers visioaide] `gemma4:e4b` reste chargé « Forever » par le backend VisioAide (`AIDE_VISIO_OLLAMA_KEEP_ALIVE` défaut -1, `config.py:91`) ; à corriger dans cette session, aucune écriture faite chez elle (règle : jamais d'écriture dans les autres sessions). fait quand: la session VisioAide a changé le défaut ou l'utilisateur a tranché. réf: `roadmap_portail.md` phase 7-bis.

## Contexte chaud
- Pause GPU utilisateur : non. Un `unhold` ne se fait que sur ordre de l'utilisateur. Jeton GPU : `python _orchestration/vram_lock.py status`.
- Portail : plus aucun modèle au démarrage ; l'interface ouverte réserve le jeton sans charger de modèle (creation_llm se met en pause, délai variable : `vertia` est resté en file plus de 4 min à 21:17), gemma4:12b se charge à l'ouverture de Discussion. L'instance lancée par l'utilisateur tourne avec rechargement automatique : toute modification de `.py`, `.js` ou `.html` la redémarre et interrompt les demandes en cours.
- Blocage intermittent du portail constaté deux fois le 2026-11-21 (« signal timed out » ; serveur sans réponse puis rétabli) : cause non identifiée, action 8 de `roadmap_portail.md`.
- Demandes du portail restées « échec : Interruption du serveur » (video 19:44, image 20:05 UTC) : non rejouées.
- Règle d'IA locale mesurée (`_docs/benchmark_texte_methodes.md`) : inscrite en action P2 dans le `signals.md` du kit par VibeObs Général (2026-11-21) ; trois validations utilisateur à venir après son tri, rien écrit dans un CLAUDE.md.
- creation_llm : détient le jeton depuis 21:09:36 (long=True, expire le 2026-11-22 21:09) ; `REPRISE_OK` non consigné dans `reprise.log` après les reprises du 2026-11-21.
- Mode téléphone utilisé en début de session puis désactivé (`/telephone off`), aucune correction de format reçue.
- Résidus non commités : dossiers `.codex-test-*` (accès refusé), `.tmp_*`.

## Dernière session (2026-11-21, soir)
# Session du 2026-11-21 (soir)

## Décisions prises
- Plus de préchargement Ollama au démarrage ; l'interface ouverte réserve le jeton GPU sans modèle, gemma4:12b se charge à l'ouverture de Discussion et se décharge avant toute génération (arbitre GPU).
- Chat dans la charte verte du portail, sans suivi du thème Windows (remplace le design IA_V7 validé le matin).
- Page `/image` pour le module Image (génération par références incluse).

## Livrables produits ou modifiés
- `src/vertia/static/css/chat.css`, `accueil.js`, `gpu/reservation.py`, `jobs/arbiter.py`, `web/chat.py`, `config.py` : modèles à la demande et charte.
- `modules/image/outil.py`, `module.py`, `static/image.html`, `static/image.js`, `web/pages.py`, `app.py` : page `/image`, mode `edit` de `image.generer`, avertissement `vertia.lag`.
- `src/vertia/gpu/verrou.py` : bail du jeton renouvelé dès l'acquisition.
- Tests : `test_module_image.py`, `test_reservation_ui.py`, `test_ollama_service.py`, `test_verrou_gpu.py` ; `tests_manuels.md` (sections GPU réservé et design du chat validées et supprimées, section de chargement à l'ouverture de Discussion ajoutée).

## Hypothèses validées / invalidées
- VALIDE : GPU réservé tant que l'interface est ouverte (5 étapes constatées par l'utilisateur) ; design du chat ; génération d'image avec référence depuis `/image` (demande d067c5ff… livrée en 6 min).
- EN ATTENTE : cause du blocage intermittent du portail (hypothèse non vérifiée : charge de la machine pendant l'entraînement) ; chargement de gemma à l'ouverture de Discussion et déchargement avant Qwen, jamais constatés en réel (tests simulés seulement) ; 1080 tests verts avant `image.js` et `vertia.lag` (sous-ensemble relancé).

## Prochaine étape exacte
Au PC : dérouler `tests_manuels.md` (chargement à l'ouverture de Discussion, retouche dialoguée, retouche IA et logo, références du gate), puis `/compact` et clôture de la phase 7-bis.

## Question bloquante pour la session suivante
Aucune.
