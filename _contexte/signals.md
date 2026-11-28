# Signals — vertia   (MAJ 2026-11-28)

## Actions ouvertes
<!-- ≤ 20 entrées (ligne « Backlog » exclue) ; dette et findings non urgents -> _contexte/backlog.md -->
Toutes les actions et le backlog sont suivis dans `roadmap_portail.md` (phases 7-bis, 7-ter et section « Actions ouvertes hors phase »), depuis le 2026-11-20.
- [à transférer vers visioaide] `gemma4:e4b` reste chargé « Forever » par le backend VisioAide (`AIDE_VISIO_OLLAMA_KEEP_ALIVE` défaut -1, `config.py:91`) ; à corriger dans cette session, aucune écriture faite chez elle (règle : jamais d'écriture dans les autres sessions). fait quand: la session VisioAide a changé le défaut ou l'utilisateur a tranché. réf: `roadmap_portail.md` phase 7-bis.

## Contexte chaud
- creation_llm s'entraîne (pas 68820 au 2026-11-28 18:02, jeton détenu) ; un onglet VertIA ouvert le bloque après une génération. Jeton : `python _orchestration/vram_lock.py status`.
- Portail redémarré le 28/11 à 12:48 en `--headless` (processus caché, code à jour).
- Galerie `run_galerie.py` en marche sur le port 5000 (processus caché), joignable depuis Internet par le service cloudflared, sans autre protection que sa clé (`data/galerie/cle.txt`) ; ne survit pas à un redémarrage de Windows ; corbeille `data/galerie/corbeille/`.
- Dépôt public : ne jamais versionner l'adresse publique du tunnel, la clé, ni les noms de dossiers personnels (liste locale `data/chemins/fermes.txt`).
- `.claude/memory.md` demande de relancer creation_llm sans demander ; l'ordre du 25/11 de ne pas le relancer a montré une limite de cette règle (corrigeable par `/create_memory`).
- `_orchestration/reprise_suspendue.json` : copie de secours non suivie, devenue inutile ; suppression non faite.
- Kit v8.1 (start, close, create_memory, telephone, ollama_call, protocole) : non appliqué au 2026-11-24, à reproposer par VibeObs.
- Blocage intermittent du portail (« signal timed out », 2026-11-21 et 22) : cause non identifiée, action 8 de `roadmap_portail.md`.

## Dernière session (2026-11-26 au 2026-11-28)
# Session du 2026-11-28 (du 26 au 28)

## Décisions prises
- Confidentialité : ne jamais lire les prompts ni regarder les générations faites par l'utilisateur dans l'interface (`.claude/memory.md`).
- Phase 7-ter engagée avant les tests manuels de la 7-bis ; LFM3 hors chat seulement.
- Galerie web (port 5000) exposée par tunnel, clé obligatoire ; supprimer = corbeille ; une vignette par contenu ; dossier de travail affiché.
- Portail : dossier de travail effacé après livraison réussie (nouvelles générations) ; redémarrages en `--headless`.
- Artifact « Galerie » supprimé au profit de la galerie port 5000.

## Livrables produits ou modifiés
- Commités en session : Piper (c2f5fd4), LFM3 lot 1 (95dcd5a), prompt i2v facultatif (2730360).
- `outils/galerie_serveur/` + `run_galerie.py`, `outils/video_longue.py`, `outils/chemins/` (artifact privé), benchmark 7-ter, nettoyage après livraison.
- Générations : 7 vidéos (nuit du 26), 15 vidéos (nuit du 27), 1 vidéo longue de 15 s, 4 images pour une autre session.

## Hypothèses validées / invalidées
- VALIDE : creation_llm reprend seul après les séries (REPRISE_OK à 12:47 le 28 ; pas 68820 à 18:02).
- INVALIDE : alerte ESCALADE_REPRISE de 02:01 = incident -> simple attente du GPU pendant la série.
- EN ATTENTE : essais réels Piper, LFM3 et benchmark ; avis sur les raccords de la vidéo longue ; nettoyage après livraison sur une vraie génération.

## Prochaine étape exacte
Recueillir l'avis sur la vidéo longue et la galerie, dérouler les tests manuels (Piper, LFM3, 7-bis), décider du renforcement de la clé de la galerie.

## Question bloquante pour la session suivante
Retirer la clé du lien de la galerie et ajouter une expiration des sessions (un nouveau lien sera à ouvrir) ?
