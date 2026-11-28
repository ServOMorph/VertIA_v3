# Mémoire projet
<!-- Fichier géré via /create_memory. Ne pas modifier manuellement sauf pour supprimer des entrées. -->

## 2026-11-15 — Reprise creation_llm vérifiée
Chaque fois que creation_llm reprend le jeton GPU après une pause, vérifier qu'il est bien reparti : nouvelle ligne `step N` dans `_orchestration/state/reprise_sortie.log`, REPRISE_OK dans `reprise.log`, aucune alerte dans `vram_lock.py status`. Sinon, le faire repartir sans demander (`reprise_auto.py --apres-pause`, sauf pause utilisateur active). Ne solliciter l'utilisateur que pour un problème majeur (échec persistant après relance, disque, GPU ou pilote en défaut, checkpoint illisible). Contrôle automatique : `_orchestration/verif_reprise.py` ; consulter les alertes à chaque réveil de la session.

## 2026-11-27 — Confidentialité de l'interface VertIA
Quand l'utilisateur se sert de l'interface (UI) VertIA, ne jamais lire ses prompts et ne jamais regarder ses générations, en aucun cas, y compris pour un suivi ou un débogage (donc ni la base, ni les journaux, ni les fichiers livrés d'une façon qui les afficherait). Les prompts ne peuvent être lus que pour une génération demandée par une autre session, ou pour une génération avec prompts que l'utilisateur demande à Claude de lancer de façon automatisée.
