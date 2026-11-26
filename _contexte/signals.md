# Signals — vertia   (MAJ 2026-11-26)

## Actions ouvertes
<!-- ≤ 20 entrées (ligne « Backlog » exclue) ; dette et findings non urgents -> _contexte/backlog.md -->
Toutes les actions et le backlog sont suivis dans `roadmap_portail.md` (phase 7-bis et section « Actions ouvertes hors phase »), depuis le 2026-11-20.
- [à transférer vers visioaide] `gemma4:e4b` reste chargé « Forever » par le backend VisioAide (`AIDE_VISIO_OLLAMA_KEEP_ALIVE` défaut -1, `config.py:91`) ; à corriger dans cette session, aucune écriture faite chez elle (règle : jamais d'écriture dans les autres sessions). fait quand: la session VisioAide a changé le défaut ou l'utilisateur a tranché. réf: `roadmap_portail.md` phase 7-bis.

## Contexte chaud
- Pause GPU utilisateur : oui depuis le 2026-11-26 09:15. `unhold` seulement sur ordre ; il relance creation_llm (`_orchestration/reprise.json` restauré le 26/11 à 04:55). Jeton : `python _orchestration/vram_lock.py status`.
- creation_llm arrêté au pas 63085. Au 2026-11-26 11:35 : jeton libre, VRAM utilisée 1932 MiB pour un seuil libre de 1900 MiB (au-dessus du seuil, `acquire` répond « VRAM occupée »).
- Portail : l'interface ouverte (accueil, chat) réserve le jeton et bloque creation_llm ; l'attente d'un jeton par creation_llm expire après 240 min, ensuite seul le veilleur relance.
- Veilleur `_orchestration/veilleur_reprise.py` : lit `reprise.json` à son démarrage seulement ; le redémarrer après toute modification de ce fichier (redémarré le 26/11 à 04:55).
- `_orchestration/reprise_suspendue.json` : copie de secours non suivie, devenue inutile depuis la restauration ; suppression non faite.
- File de nuit du 2026-11-25 : 48 images et 4 vidéos à l'état « livré », sans retour valide / à refaire de l'utilisateur.
- `.claude/memory.md` demande de relancer creation_llm sans demander ; l'ordre du 25/11 de ne pas le relancer a montré une limite de cette règle (corrigeable par `/create_memory`).
- Kit v8.1 (start, close, create_memory, telephone, ollama_call, protocole) : non appliqué au 2026-11-24, à reproposer par VibeObs.
- Blocage intermittent du portail (« signal timed out », 2026-11-21 et 22) : cause non identifiée, action 8 de `roadmap_portail.md`.

## Dernière session (2026-11-24 au 2026-11-26)
# Session du 2026-11-26 (du 24 au 26)

## Décisions prises
- `run.py` : rechargement automatique désactivé par défaut, `--reload` pour le développement ; rejeu des demandes interrompues à coder seulement si un plantage survient.
- creation_llm : relance demandée après la file de nuit du 25/11 ; pause GPU demandée le 26/11 à 09:15.
- Section « IA locale et GPU » ajoutée à `.claude/CLAUDE.md` après trois validations ; lot maintenance (3 fichiers) suivi par git.

## Livrables produits ou modifiés
- `run.py`, `vertia_gen.py` (interrogation toutes les 1 s, coupures réseau réessayées) et leurs tests : 41 verts (`test_launcher`, `test_vertia_gen`, 2026-11-26).
- `.claude/CLAUDE.md`, `README.md`, `MISE_EN_PROD.md`, `.claude/commands/maintenance.md`, `_contexte/maintenance_retours.md`, `regles_validation.md`.
- 53 dossiers temporaires de la racine supprimés (script administrateur) ; image de fond pour VibeObs livrée (demande 668098b8).

## Hypothèses validées / invalidées
- VALIDE : file de nuit du 25/11 livrée sans échec (48 images, 4 vidéos), sans lecture des prompts ni des fichiers produits.
- INVALIDE : creation_llm repart dès la fin de la file -> un onglet VertIA ouvert a gardé le jeton, l'attente a expiré à 08:55 (code 2).
- EN ATTENTE : reprise effective de l'entraînement (pas 63085) ; cause de la panne mémoire du 25/11 vers 22:20 (mémoire système saturée, cause probable) ; effet du correctif WinError 10048 en usage long.

## Prochaine étape exacte
Sur « reprise GPU » (relance creation_llm automatiquement), constater un nouveau pas après 63085 ; puis tests manuels de la phase 7-bis.

## Question bloquante pour la session suivante
Quand lever la pause GPU ?
