# Signals — vertia   (MAJ 2026-11-21, soir)

## Actions ouvertes
<!-- ≤ 20 entrées (ligne « Backlog » exclue) ; dette et findings non urgents -> _contexte/backlog.md -->
Toutes les actions et le backlog sont suivis dans `roadmap_portail.md` (phase 7-bis et section « Actions ouvertes hors phase »), depuis le 2026-11-20.
- [à transférer vers visioaide] `gemma4:e4b` reste chargé « Forever » par le backend VisioAide (`AIDE_VISIO_OLLAMA_KEEP_ALIVE` défaut -1, `config.py:91`) ; à corriger dans cette session, aucune écriture faite chez elle (règle : jamais d'écriture dans les autres sessions). fait quand: la session VisioAide a changé le défaut ou l'utilisateur a tranché. réf: `roadmap_portail.md` phase 7-bis.

## Contexte chaud
- Pause GPU utilisateur : non. Un `unhold` ne se fait que sur ordre de l'utilisateur. Jeton GPU : `python _orchestration/vram_lock.py status`.
- Portail : l'instance headless du gate est arrêtée (port 4310 libre) ; 5 demandes image du gate non clôturées par `retour` ; la demande de la page de cahier (0120328b…) volontairement non clôturée, sur ordre de l'utilisateur.
- Jeton `vertia` partagé entre le portail et les scripts : un `acquire` renvoie `DEJA_DETENU` si le portail le tient, puis le portail le rend sans prévenir (creation_llm a repris le GPU pendant le gate). `scripts/benchmark_retouche_gate.py` attend désormais.
- Règle d'IA locale mesurée (`_docs/benchmark_texte_methodes.md`) : inscrite en action P2 dans le `signals.md` du kit par VibeObs Général (2026-11-21) ; trois validations utilisateur à venir après son tri, rien écrit dans un CLAUDE.md.
- creation_llm : jeton repris le 2026-11-21 à 17:58:49 après une pause GPU, entraînement reparti (log.csv au pas 53 720 à 18:12) ; `REPRISE_OK` pas encore consigné dans `reprise.log` à ce moment.
- Mode téléphone utilisé cette session, aucune correction de format reçue.
- Résidus non commités : dossiers `.codex-test-*` (accès refusé), `.tmp_*`.

## Dernière session (2026-11-21)
# Session du 2026-11-21

## Décisions prises
- `veille/` et benchmarks versionnés ; LFM3 = utilitaire texte + vision (phase 7-ter [TODO]) ; granite4.2:8b supprimé.
- Règle d'IA locale mesurée : portail < 20 appels de texte et pour image/musique/voix/vidéo ; un jeton pour le lot au-delà ; jamais un jeton par appel. Transmise à VibeObs, qui l'inscrit en P2 dans le kit.
- Pause GPU levée sur ordre de l'utilisateur pour une retouche Qwen, puis reprise de creation_llm constatée.

## Livrables produits ou modifiés
- `benchmarks/retouche_gate/`, `scripts/benchmark_retouche_gate.py` : gate de la retouche dialoguée atteint (8ce600a).
- `scripts/benchmark_texte_*.py`, `benchmarks/texte_methodes/`, `_docs/benchmark_texte_methodes.md` : commités (39df4c4).
- `src/vertia/static/js/accueil.js` : carte sans lien n'ouvre plus `/null` (v0.7.0).

## Hypothèses validées / invalidées
- VALIDE : gate retouche dialoguée 21/24 zones IoU >= 0,5, JSON 6/6 ; retouche Qwen d'une page de cahier jugée parfaite par l'utilisateur.
- VALIDE : portail 5,6 s/appel contre 0,64 s en direct sous un jeton ; un jeton par appel inutilisable (120 à 300 s d'attente).
- EN ATTENTE : références du gate tracées par Claude, à valider ; seuil de 20 appels choisi par prudence, pas mesuré comme point d'équilibre ; un seul modèle, une passe.

## Prochaine étape exacte
Au PC : dérouler `tests_manuels.md` (design du chat, GPU réservé, retouche dialoguée, retouche IA et logo, références du gate), puis `/compact` et clôture de la phase 7-bis.

## Question bloquante pour la session suivante
Aucune.
