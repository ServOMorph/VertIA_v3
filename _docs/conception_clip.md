# Conception — Génération de clips vidéo

Date : 2026-11-28. Planning : `roadmap_clip.md`.

## 1. But
Produire un clip musical MP4 à partir d'une idée, avec des modèles locaux : écriture, style graphique, musique, découpage calé sur la musique, images, vidéos, transitions, effets, titrage, crédits, export. L'outil sert d'abord en ligne de commande (Claude pilote), puis par une page du portail, codée après validation d'un clip co-créé.

## 2. Cadrage (réponses de l'utilisateur du 2026-11-28)
| Sujet | Décision |
|---|---|
| Durée du clip test | 30 s |
| GPU | Le clip passe devant creation_llm, qui reprend seul entre deux générations |
| Format | 9:16 vertical : génération 480x832, export 1080x1920 |
| Clip test terminé | Tout le workflow exécuté, contrôles techniques réussis, examen des images par Claude, puis avis de l'utilisateur |
| Vidéo ratée | Un seul essai par plan ; le plan reste, le défaut est noté |
| Blocage | Avancer sur les parties indépendantes et poser la question dès le blocage |
| Ajouts logiciels | Bibliothèques dans les dossiers du projet, modèles libres sous 20 Go ; aucune installation système |
| Git | Commit et push à chaque phase, après contrôle de push |
| Codex indisponible | Claude code lui-même, sans sous-agent Claude |
| Information | Blocages et livraison du clip |

Clip test : Claude fait tous les choix artistiques.

## 3. Architecture
- Paquet `outils/clip/`, point d'entrée `run_clip.py`. Hors du portail : une étape appelle des capacités du portail, dont la file est séquentielle.
- Générations uniquement par `vertia_gen.py --session vertia` : `chat.generer`, `image.generer`, `musique.generer`, `video.generer`. Aucun moteur lancé en direct.
- Environnement Python dédié `engines/clip/.venv` (hors git) : librosa, numpy, soundfile, Pillow, pytest. ffmpeg et ffprobe du système.
- Données d'un clip : `outputs/clips/<nom>/` (hors git). Aucun média, prompt de projet utilisateur ni nom personnel versionné.
- Interface future : module du portail qui lit et écrit le même `projet.json` et appelle les mêmes fonctions. Chaque étape sépare donc « proposer », « choisir » et « produire ».

### 3.1 État
`projet.json` : version du schéma, réglages (titre, thème, durée, format, graine), choix, et pour chaque étape : état (`a_faire`, `fait`, `perime`), empreinte des entrées, fichiers produits. Une entrée modifiée rend l'étape et ses suivantes `perime`. Écriture atomique, un seul processus par projet (verrou).

Les générations sont reprenables : l'identifiant de demande du portail est enregistré avant l'attente ; au redémarrage l'outil interroge la demande au lieu d'en créer une autre. Les fichiers livrés sont copiés dans le dossier du clip.

## 4. Étapes
| # | Étape | Entrée | Sortie | Moteur |
|---|---|---|---|---|
| 1 | Brief | idée, durée | `projet.json` | — |
| 2 | Script | brief | `script.md` ; propositions d'aide | `chat.generer` ou rédaction par Claude |
| 3 | Style | script | `styles.json`, une planche par style, choix | `image.generer`, Pillow |
| 4 | Musique | style, script | propositions, morceaux des propositions retenues, retouches, choix | `musique.generer` |
| 5 | Analyse | morceau choisi | `analyse.json` : tempo, temps, attaques, énergie, sections, montées et chutes | librosa |
| 6 | Plans | analyse, script | `plans.json` : bornes, description, nombre d'images, transition, effets | calcul + rédaction |
| 7 | Prompts | plans, style | prompt image et prompt mouvement par plan | rédaction |
| 8 | Images | prompts | une image de départ par plan, planche de contrôle | `image.generer` |
| 9 | Vidéos | images | une vidéo i2v par plan | `video.generer` |
| 10 | Montage | vidéos, plans | piste image calée sur la musique | ffmpeg, Python |
| 11 | Effets | montage, analyse | effets thématiques réactifs au son | Python (numpy, Pillow) |
| 12 | Titrage et crédits | brief, modèles utilisés | titre et crédits incrustés | Pillow |
| 13 | Export | tout | MP4, `rapport_controle.json`, planche de contrôle | ffmpeg |

Les étapes 10 à 12 sont rendues en une seule passe d'encodage.

## 5. Règles de calage
- La musique est la référence de temps : durée du MP4 = durée du morceau.
- Les coupes tombent sur un temps détecté ; écart maximal d'une image de sortie. Priorité aux débuts de section et aux chutes d'énergie.
- Vidéo source à 16 images/s, 81 images au plus (5,06 s). Un plan dure de 1,5 à 5 s. Le nombre d'images demandé couvre le plan et le recouvrement des transitions, arrondi à la forme 4n+1 : un plan court coûte moins de GPU.
- Aucune vidéo n'est ralentie pour combler un trou.
- Si le tempo n'est pas détectable, repli sur les attaques les plus fortes.

## 6. Transitions
Choix automatique à chaque coupe, modifiable dans `plans.json`. La transition est centrée sur le temps musical.

| Situation à la coupe | Transition |
|---|---|
| Début et fin du clip | fondu depuis et vers le noir |
| Hausse brutale d'énergie | coupe franche et éclair bref |
| Temps fort, énergie stable | coupe franche |
| Énergie en baisse ou passage calme | fondu enchaîné |
| Changement de section | glissement ou zoom |

## 7. Effets
Effets écrits en Python pour la thématique de chaque clip, déterministes (graine), pilotés par l'énergie et les temps : particules, halo, pulsation de zoom, grain, vignettage, balayage de lumière. Registre d'effets avec paramètres ; un clip peut ajouter les siens dans son dossier. Intensité bornée, pas de clignotement au-delà de 3 éclairs par seconde.

## 8. Titrage et crédits
Titre au début, crédits à la fin, dans des zones sûres du format vertical. Police libre (OFL) rangée dans `engines/clip/polices/`. Les crédits listent les modèles réellement utilisés et leurs licences. Qwen-Image 2.1 est sous licence Qwen Research : à lire avant tout usage commercial.

## 9. Export et contrôles
- 480x832 agrandi en 1080x1920 (couverture puis recadrage centré, lanczos). H.264 yuv420p, AAC 192 kbit/s.
- Cadence de sortie 32 images/s ; interpolation de la source comparée à la répétition d'images sur le clip test, la meilleure est retenue.
- Contrôles automatiques : durée, dimensions, cadence, piste audio, niveau sonore, écart coupes/temps, images noires inattendues, un fichier par plan.
- Examen par Claude : planche des images de départ avant les vidéos, planche d'images extraites du MP4 final.

## 10. GPU et durées
Environ 1 h par vidéo de 81 images (mesure du 2026-11-18 : bloc GPU non interruptible). Clip de 30 s : 6 à 9 plans, soit environ 5 à 9 h. Chaque génération passe par le jeton `vertia` ; creation_llm reprend entre deux.

## 11. Risques
| Risque | Réponse |
|---|---|
| Un seul essai vidéo : plans défectueux | Prompts de mouvement sobres ; image de départ contrôlée avant la vidéo ; défaut noté |
| Échec technique d'une génération | Nouvelles tentatives du portail ; au-delà, question à l'utilisateur et poursuite des autres plans |
| Mémoire système saturée avec Qwen | Redémarrage non automatique : question à l'utilisateur |
| Blocage intermittent du portail | Reprise par identifiant de demande |
| Rythme mal détecté | Repli sur les attaques ; contrôle de l'analyse avant le découpage |
| Cohérence visuelle entre plans | Bloc de style commun à tous les prompts, graine fixe, mode `edit` avec images de référence si nécessaire |

Les images de départ ne sont pas des vidéos : leur reprise (3 essais au plus) reste permise.

## 12. Hors périmètre
Synchronisation labiale, montage de vidéos fournies, mise en ligne du clip, interface avant la validation du clip co-créé.
