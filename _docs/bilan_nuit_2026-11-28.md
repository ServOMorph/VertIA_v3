# Bilan de la nuit du 27 au 28 (complété le 28 au matin)

## Fait
- 4 images pour SerenIATech_dev livrées dans `outbox/vertia/` ; chemins envoyés à la session demandeuse (hors ligne : message en file d'attente).
- Galerie port 5000 : revue de sécurité (Codex, lecture seule) puis correctifs sans changement d'usage : requêtes anonymes refusées sans attente, suppression liée à la version affichée, marques « Gardé » indépendantes de la clé, journal écrit avant tout déplacement. 22 marques conservées, galerie redémarrée.
- Vos 16 suppressions faites avant le coucher sont dans `data/galerie/corbeille/`.
- Vidéo longue : reprise refusée si les réglages changent, segments copiés dans le dossier de travail. Aucun essai réel.
- Test fragile corrigé (`tests/test_engine_lifecycle.py`, action 13 de la roadmap en partie).
- Phase 7-ter : benchmark à cas verrouillés prêt (66 cas), jamais exécuté sur le GPU.
- `README.md` (outils autonomes) et `tests_manuels.md` à jour.

## Après la série
- 15 vidéos sur 15 livrées à 09:16.
- Pré-entraînement creation_llm relancé par le veilleur à 09:18 (`REPRISE_OK`, pas 67710 puis 67740). L'alerte `ESCALADE_REPRISE` de 02:01 venait de l'attente du GPU pendant la série.
- Suite de tests : 1164 verts (hors galerie), plus 41 verts pour la galerie.
- Bouton « Copier le chemin » ajouté à la galerie (245 médias, 26 marqués « Gardé »).
- Reste à recevoir : le chemin et le nombre de segments de la vidéo longue.

## Décisions pour vous
1. **Clé de la galerie.** Elle figure dans le lien, donc dans les historiques et dans cette conversation. Proposition : la passer dans la partie du lien non envoyée au serveur, ajouter une expiration aux sessions, puis changer de clé. Effet : il faudra ouvrir un nouveau lien sur le téléphone.
2. **Commit.** Rien n'est commité. Proposition : commits séparés (galerie, vidéo longue, chemins, benchmark, test, documentation).
3. **Anciens tests manuels.** Les sections « Phase 1 » à « Phase 8 » semblent dater d'une version antérieure : les trier à `/close`.

## Défauts connus non corrigés
- Vidéo longue : si la réponse du portail se perd juste après la création d'une demande, la reprise se bloque (il faudrait une modification du portail). Le prompt passe en ligne de commande.
- Galerie : remplacement d'un fichier par un programme local entre contrôle et déplacement non couvert. Elle ne redémarre pas seule après un redémarrage de Windows.

## Tests manuels, dans l'ordre conseillé
1. Galerie port 5000, sur le téléphone.
2. Chemins (artifact), sur le téléphone : copier, favoris, onglets.
3. Redémarrer le portail (hors génération), puis voix Piper et utilitaires LFM3.
4. Vidéo longue avec votre vidéo (environ 1 h par segment).
5. Phase 7-bis : retouche dialoguée, références du gate, ouverture de Discussion, retouche IA et logo.
6. Benchmark LFM3 : procédure dans `benchmarks/utilitaires_lfm3/README.md` (portail arrêté, creation_llm en pause).
