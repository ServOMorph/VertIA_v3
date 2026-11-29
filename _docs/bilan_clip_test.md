# Bilan du clip test (2026-11-28 au 29)

## Livré
MP4 de 30 s, 1080x1920, 32 images/s, H.264 et AAC. Contrôles automatiques réussis (960 images, aucune image noire, aucun plan figé). Workflow complet exécuté par la ligne de commande, tableau de bord disponible.

## Avis de l'utilisateur
Clip validé le 2026-11-29.

## Durées mesurées
| Étape | Durée |
|---|---|
| Moodboard (6 images, moteur à froid) | 12 min |
| Musique (3 propositions) | 6 min |
| Images de départ (7) | 17 min |
| Vidéos (7, un essai par plan, avec 3 images d'une autre demande entre deux) | 6 h 02 (20:36 à 02:38) |
| Export final | 3 à 5 min |

## Défauts et limites
- Plan 4 : bande noire en haut en fin de vidéo, masquée par un recadrage de 14 %.
- Niveau sonore de -21 LUFS : faible pour une mise en ligne, non normalisé.
- Coupes à 21,6 et 26,0 s hors des repères musicaux (choix de découpage).
- Détection du tempo en échec sur la musique retenue : repli sur les attaques.
- Musique choisie sur mesures, jamais écoutée par Claude ; mouvement et fluidité jugés sur images extraites.
- Images Qwen-Image 2.1 : licence recherche, ce clip n'est pas utilisable commercialement. Z-Image est branché mais jamais essayé sur le GPU.

## Corrections de l'outil faites pendant le test
- Une erreur passagère de suivi faisait perdre la demande au portail : corrigé.
- Calcul du nombre d'images avec les fondus d'entrée et de sortie.
- Recadrage par plan ajouté.

## Pour la suite
Normaliser le niveau sonore, redémarrer le portail puis essayer Z-Image, prévoir 2 essais pour les plans importants.
