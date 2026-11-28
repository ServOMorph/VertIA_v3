# Outil clip VertIA

Lancer les commandes depuis la racine avec le Python de `engines/clip/.venv`.

```text
python run_clip.py creer exemple --theme "Une ville la nuit" --titre "Minuit" --duree 30 --graine 42
python run_clip.py etat exemple
python run_clip.py oublier exemple [cle]
python run_clip.py script exemple proposer --consigne "Trois scènes"
python run_clip.py script exemple choisir --fichier chemin/vers/script.md
python run_clip.py style exemple proposer
python run_clip.py style exemple proposer --fichier chemin/vers/styles.json
python run_clip.py style exemple planches --ids style-a,style-b
python run_clip.py style exemple choisir --id style-a
```

Les fichiers sont rangés dans `outputs/clips/<nom>/`. Les propositions Markdown sont
numérotées dans `02_script/`. Les images, planches et choix de style sont dans
`03_style/`. Omettre `--ids` produit les planches de tous les styles proposés.
Le script et le style retenus servent d’entrées aux étapes suivantes.

Relancer la même commande après une interruption reprend la demande enregistrée.
Si aucun identifiant n’a été reçu, vérifier la demande au portail avant toute relance.
Une image d’aperçu intacte est réutilisée si ses paramètres sont identiques.

`VERTIA_CLIPS_DIR` et `VERTIA_INBOX_DIR` permettent de remplacer les répertoires
de travail. Les codes de sortie sont 0 pour le succès, 10 pour les arguments ou
données invalides, 130 pour une interruption et le code du portail pour ses erreurs.
