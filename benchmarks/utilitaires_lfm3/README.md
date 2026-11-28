# Benchmark utilitaires LFM3

La version 1 comporte 12 cas par tâche texte (`titre`, `resume`, `extraction`, `choix_outil`, `reecriture_prompt`), trois documents pour `vision.lire` et trois objets pour `vision.decrire`. Les entrées sont en français. La réécriture de prompt produit une phrase en anglais. Les textes, noms et montants sont inventés. Les six PNG sont dessinés avec Pillow, avec Arial pour les documents.

## Simulation

Depuis la racine de VertIA, dans PowerShell.

```powershell
.venv\Scripts\python.exe outils/bench_utilitaires.py --simulation --sortie .tmp_tests_bench/simulation.json
```

La simulation utilise les exemples de référence du corpus comme réponses fictives. Elle fonctionne sans jeton, sans GPU et sans réseau. Le score teste le chemin de notation et les mesures moteur restent vides. Sans `--sortie`, le fichier de simulation est `benchmarks/utilitaires_lfm3/resultats_simulation.json`.

## Exécution GPU

Réserver le créneau à ce benchmark. Arrêter le portail et les autres clients GPU, ainsi que toute instance de llama-server déjà active. Garder le service Ollama local accessible, avec `gemma4:12b` et `qwen2.5vl:latest` installés et aucun modèle chargé. Le script utilise les chemins, ports et fabriques du module `utilitaires` pour les deux GGUF LFM3, le projecteur vision et llama-server.

Exécuter ces commandes dans une même console PowerShell, depuis la racine.

```powershell
& {
    $acquisition = .venv\Scripts\python.exe _orchestration/vram_lock.py acquire vertia --wait --note "Benchmark utilitaires LFM3"
    $codeAcquisition = $LASTEXITCODE
    $acquisition
    if ($codeAcquisition -ne 0 -or -not ($acquisition -match '^JETON ')) {
        throw "Nouveau jeton vertia indisponible"
    }
    .venv\Scripts\python.exe outils/bench_utilitaires.py
}
```

La durée par défaut du jeton est de 45 minutes. Pour une exécution courte, ajouter par exemple `--filtre titre --filtre vision.lire` à la commande du benchmark. La durée du jeton doit couvrir les complétions et l’arrêt du dernier moteur.

Après la fin du benchmark, libérer le jeton. En cas d’erreur ou d’interruption, s’assurer que le llama-server du benchmark est arrêté et qu’Ollama a déchargé son modèle avant d’exécuter la commande de libération.

```powershell
.venv\Scripts\python.exe _orchestration/vram_lock.py release vertia
```

Le script relit le jeton et la demande de pause avant chaque lot et chaque essai. Il charge et décharge successivement LFM3 texte, gemma4:12b, LFM3 vision et qwen2.5vl. Les paires utilisent la même consigne, une température de 0,1 et le même budget initial. LFM3 réessaie avec réflexion et un budget de 1 500 jetons uniquement si le validateur du module rejette sa première réponse.

## Notation et mesures

- Le résultat automatique est binaire. Le validateur du module et tous les critères du cas doivent réussir. L’extraction exige un objet JSON brut avec les clés, types et valeurs exacts. Le choix d’outil exige le seul identifiant attendu, espaces extérieurs ignorés.
- Les mots et expressions sont comparés aux limites de mots, en Unicode NFC, avec espaces normalisés et sans distinction de casse. Chaque groupe obligatoire exige au moins une de ses variantes. Les longueurs comptent les mots séparés par des espaces. Le comptage de phrases utilise les ponctuations finales et ignore les séparateurs décimaux entre chiffres.
- La lecture d’image calcule `max(0, 1 − distance de Levenshtein / longueur de la référence)` après normalisation NFC et réduction des blancs. Les accents, la casse, les chiffres et les symboles restent significatifs. Le seuil est de 95 %, avec des expressions obligatoires pour vérifier notamment les montants.
- Les contrôles de fidélité, de qualité rédactionnelle et de description spatiale sont renseignés dans `lecture_humaine` et séparés du score automatique.
- La latence par cas additionne les durées côté client des complétions, hors chargement explicite et déchargement. Le débit effectif divise les jetons de complétion signalés par le moteur par cette latence, réessai compris. Le tableau donne les réussites, les latences médiane et maximale et le débit médian disponible pour chaque tâche et modèle.

Le tableau s’affiche dans la console. `benchmarks/utilitaires_lfm3/resultats.json` contient les mesures, réponses de chaque essai, contrôles et points de lecture humaine. `--sortie` permet de nommer des fichiers distincts, par exemple pour comparer des exécutions filtrées.

## Verrou du corpus

`cas.json` contient la version et le SHA-256 de son contenu JSON hors champ `empreinte`, sérialisé en UTF-8 avec clés triées et séparateurs compacts. Chaque image a son propre SHA-256 dans le corpus. Toute modification des cas ou des images requiert une nouvelle version, les nouveaux SHA-256 des images modifiées et une nouvelle entrée `version → empreinte` dans `EMPREINTES` du script. Conserver les entrées des versions déjà publiées.
