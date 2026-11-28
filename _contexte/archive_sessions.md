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

---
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

---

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
