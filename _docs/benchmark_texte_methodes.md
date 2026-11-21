# Appels de texte en rafale : portail ou jeton direct (2026-11-21)

Question : quand une session fait beaucoup d'appels à un LLM de texte, vaut-il mieux passer par `vertia_gen.py chat.generer` ou prendre le jeton GPU et appeler Ollama directement ?

## Protocole
Modèle llama3.2:3b (Ollama), 48 jetons maximum, température 0, 20 invites courtes en français (10 pour la méthode « jeton par appel »), modèle chargé avant chaque mesure. Scripts : `scripts/benchmark_texte_methodes.py` (résultats : `benchmarks/texte_methodes/resultats.json`) et `scripts/benchmark_texte_direct.py`. GPU partagé avec l'entraînement de creation_llm. Une seule passe, une seule machine : indicatif.

## Résultats
| Méthode | Durée par appel | Constat |
|---|---|---|
| Portail, CLI un appel par processus | 5,84 s | 20/20 livrés |
| Portail, API HTTP séquentielle | 5,63 s | 20/20 livrés |
| Portail, API HTTP en lot (20 demandes postées d'un coup) | 5,57 s | 20/20 livrés ; la file sérialise, aucun gain |
| Direct, un jeton pour tout le lot | 0,64 s | boucle de 20 appels en 12,75 s |
| Direct, un jeton par appel | 120 à 300 s d'attente par appel | 10 appels en 2 465 s, 29 événements de jeton (va-et-vient avec creation_llm) |

- La génération elle-même dure 0,7 à 1,1 s dans le portail (`elapsed_s` des métadonnées) : le portail ajoute environ 4,5 s fixes par appel (planification, arbitrage, interrogation, livraison de fichiers), soit un facteur 9 face au direct.
- Prendre le jeton demande d'attendre la pause de creation_llm : 120 s à la première prise, 300 s aux reprises suivantes. Cette attente existe aussi pour le premier appel du portail.
- Après la dernière demande, le portail garde le jeton vertia environ 310 s : creation_llm reste en pause pendant ce délai.

## Conclusion
- Image, musique, voix, vidéo : portail (un livrable par demande, 5 s négligeables, un seul moteur et une seule file).
- Texte, moins de 20 appels : portail acceptable (5 s par appel).
- Texte, 20 appels ou plus : un seul jeton pour tout le lot et Ollama en direct. Seuil de 20 : choix de prudence, pas un point d'équilibre mesuré (l'attente du jeton est commune aux deux voies, l'écart est de 5 s par appel).
- Jamais un jeton par appel.
- Piste non réalisée : capacité `chat.lot` du portail (N invites, un jeton, une demande) pour supprimer les 5 s par appel.
