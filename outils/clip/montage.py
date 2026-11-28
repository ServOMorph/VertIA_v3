"""Préparation des sources et des coupes musicales."""

import math

from .analyse import ANALYSE
from .plans import CADENCE, EPSILON, PLANS, debuts_sections, lire_json, valider_decoupage
from .projet import ErreurClip, ecrire_json
from .visuels import relatif_media


MONTAGE = '10_montage/montage.json'


def image_coupe(t):
    return math.ceil(t * CADENCE - EPSILON)


def preparer_montage(projet, analyse, *, brouillon=False):
    document = valider_decoupage(lire_json(projet.chemin(PLANS)), analyse)
    reperes = [(t, 'section') for t in debuts_sections(analyse)]
    reperes += [(r['t'], cle) for cle in ('temps', 'attaques') for r in analyse.get(cle, [])]
    entree = document['entree']
    manquantes = []
    coupes = []
    for plan in document['plans']:
        n = plan['n']
        video = relatif_media('videos', n)
        disponible = projet.chemin(video).is_file()
        if not disponible:
            manquantes.append(n)
        sortie = plan.get('transition', document['sortie'])
        plan.update(source=video if disponible else relatif_media('images', n),
                    video=disponible, image_source=0, entree=entree, sortie=sortie,
                    debut_source=plan['debut'] - recouvrement(entree))
        if 'transition' in plan:
            t = plan['fin']
            t_repere, type_repere = min(reperes, key=lambda r: abs(r[0] - t), default=(None, None))
            coupes.append(dict(plan=n, t=t, image=image_coupe(t), type=sortie['type'],
                               repere=None if t_repere is None else dict(t=t_repere, type=type_repere),
                               ecart_musical_ms=None if t_repere is None else round((t - t_repere) * 1000, 3)))
        entree = sortie
    if manquantes and not brouillon:
        raise ErreurClip('Vidéos manquantes pour les plans ' + ', '.join(map(str, manquantes)) + '.')
    return dict(document, coupes=coupes, plans_sans_video=manquantes)


def recouvrement(transition):
    return 0 if transition['type'] == 'fondu_noir' else transition['duree_s'] / 2


def monter(projet):
    projet.exiger_parents('montage')
    analyse = lire_json(projet.chemin(ANALYSE))
    document = preparer_montage(projet, analyse)
    destination = projet.chemin(MONTAGE)
    ecrire_json(destination, document)
    projet.terminer('montage', [MONTAGE])
    return destination
