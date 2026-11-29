# Outil clip VertIA

Lancer les commandes depuis la racine avec le Python de `engines/clip/.venv`.

```text
python run_clip.py creer exemple --theme "Une ville la nuit" --titre "Minuit" --duree 30 --graine 42
python run_clip.py etat exemple
python run_clip.py modele exemple --images z_image
python run_clip.py oublier exemple [cle]
python run_clip.py script exemple proposer --consigne "Trois scènes"
python run_clip.py script exemple choisir --fichier chemin/vers/script.md
python run_clip.py style exemple proposer
python run_clip.py style exemple proposer --fichier chemin/vers/styles.json
python run_clip.py style exemple planches --ids style-a,style-b
python run_clip.py style exemple choisir --id style-a
python run_clip.py musique exemple proposer --consigne "Ambiance nocturne"
python run_clip.py musique exemple proposer --fichier chemin/vers/propositions.json
python run_clip.py musique exemple generer --ids electro,acoustique --graine 42
python run_clip.py musique exemple retoucher --prise electro_s42 --bpm 120 --force-cover 0.4
python run_clip.py musique exemple prises
python run_clip.py musique exemple choisir --prise electro_s42_r1
python run_clip.py analyse exemple
python run_clip.py plans exemple proposer [--nombre 7]
python run_clip.py plans exemple choisir --fichier chemin/vers/plans.json
python run_clip.py prompts exemple proposer
python run_clip.py prompts exemple choisir --fichier chemin/vers/prompts.json
python run_clip.py images exemple produire [--plans 1,3] [--graine 42] [--reference 2]
python run_clip.py images exemple valider
python run_clip.py videos exemple produire [--plans 1,3] [--delai 28800]
python run_clip.py videos exemple produire --refaire 3
python run_clip.py videos exemple etat
python run_clip.py montage exemple
python run_clip.py effets exemple [--fichier effets.json]
python run_clip.py titrage exemple [--fichier titres.json]
python run_clip.py export exemple [--brouillon] [--interpolation repetition|mouvement] [--sans-effets]
```

Les fichiers sont rangés dans `outputs/clips/<nom>/`. Les propositions Markdown sont
numérotées dans `02_script/`. Les images, planches et choix de style sont dans
`03_style/`. Omettre `--ids` produit les planches de tous les styles proposés.
Le script est requis pour la musique et le style retenu enrichit les propositions.
`04_musique/` contient les propositions JSON, les prises WAV et `musique.wav`.
Le document importé contient une liste `propositions` avec `id`, `nom`,
`description` et `prompt`, et éventuellement `paroles`, `instrumental`, `langue`,
`bpm` et `tonalite`. `05_analyse/` contient les mesures JSON et le graphique PNG.
Choisir une autre prise périme l’analyse.

`06_plans/proposition.json` contient le découpage musical à relire. Adapter les
descriptions françaises avant le choix. Les coupes hors repères sont signalées.
`07_prompts/proposition.json` contient la réponse du chat et le JSON extrait.
Ce fichier ou un JSON rédigé à la main peut être choisi. Renseigner `image` et
`mouvement` en anglais par plan, avec un bloc `commun` facultatif.
`08_images/planche.png` permet de contrôler les images avant leur validation.
La graine et la référence retenues par plan sont réutilisées sans option.
Trois variantes d’image sont possibles par version de prompt. Les médias remplacés
sont conservés dans `anciennes/`. Un nouvel essai vidéo demande `--refaire N`.
Les durées des livraisons sont enregistrées dans `projet.json`.

`10_montage/montage.json` décrit les sources et leur calage sur la musique.
`11_effets/effets.json` enregistre les effets par plan et les effets globaux.
Le fichier fourni à `effets` remplace les effets des plans et accepte des
listes d’objets `{"nom":"halo","intensite":0.5}` sous `plans` (clés « 1 », « 2 »…)
et `global`. Noms disponibles : particules, halo, pulsation, balayage, grain
et vignettage. Régler à zéro un effet global pour le désactiver.
L’effet « recadrage » (par plan, 0 à 1) applique un zoom fixe jusqu’à 25 % pour écarter un défaut de bord.
`12_titrage/titrage.json` contient `titre`, `sous_titre`, `titre_debut`,
`titre_fin`, `credits` (1 à 12 lignes) et `credits_debut`, en secondes.
`VERTIA_CLIP_POLICES` remplace le dossier contenant CormorantGaramond.ttf et Inter.ttf.

`13_export/` reçoit le MP4 H.264/AAC à 1080 × 1920 et 32 images/s, le rapport
JSON et la planche de contrôle PNG, disponibles même si un contrôle bloque l’export.
Le brouillon prend les effets et le titrage par défaut et anime les plans sans vidéo.
Il écrit `brouillon.mp4` et les contrôles suffixés `_brouillon`, sans modifier les étapes.
Pour un projet nommé `brouillon`, ces fichiers vont dans `13_export/brouillon/`.

Relancer la même commande après une interruption reprend la demande enregistrée.
Si aucun identifiant n’a été reçu, vérifier la demande au portail avant toute relance.
Un aperçu ou une prise de génération intacte est réutilisé si ses paramètres sont identiques.

`VERTIA_CLIPS_DIR` et `VERTIA_INBOX_DIR` permettent de remplacer les répertoires
de travail. Les codes de sortie sont 0 pour le succès, 10 pour les arguments ou
données invalides, 130 pour une interruption et le code du portail pour ses erreurs.
