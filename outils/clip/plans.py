"""Découpage musical et validation des plans."""

import json
import math
import re
import sys

from .analyse import ANALYSE
from .etapes import lire_texte, texte_non_vide
from .projet import ErreurClip, ecrire_json


PLANS = '06_plans/plans.json'
PROPOSITION = '06_plans/proposition.json'
CADENCE = 32
CADENCE_SOURCE = 16
MINIMUM, MAXIMUM = 1.5, 5.0
TOLERANCE = 1 / CADENCE
EPSILON = 1e-9
TRANSITIONS_COURTES = ('coupe', 'eclair')
TRANSITIONS_LONGUES = ('fondu', 'glissement', 'zoom')


def lire_json(chemin):
    try:
        return json.loads(lire_texte(chemin))
    except ValueError:
        raise ErreurClip('Le document contient un JSON invalide.') from None


def reel(valeur):
    return type(valeur) in (int, float) and abs(valeur) <= sys.float_info.max


def duree_analyse(analyse):
    duree = analyse.get('duree_s') if isinstance(analyse, dict) else None
    if not reel(duree) or duree < MINIMUM:
        raise ErreurClip('Le morceau est trop court ou sa durée est invalide.')
    return duree


def debuts_sections(analyse):
    return [section['debut'] for section in analyse.get('sections', []) if section['debut'] > 0]


def reperes(analyse):
    sections = debuts_sections(analyse)
    evenements = [e['t'] for e in analyse.get('evenements', []) if e['type'] in ('montee', 'chute')]
    temps = analyse.get('temps') or [
        *analyse.get('attaques', []), *(dict(t=t, force=0) for t in sections),
    ]
    forces = {}
    for repere in temps:
        t = repere['t']
        tick = round(t * CADENCE)
        bonus_section = max((max(0, 1 - abs(t - debut) / 0.3) for debut in sections), default=0)
        bonus_evenement = max((max(0, 1 - abs(t - evt) / 0.3) for evt in evenements), default=0)
        score = repere.get('force', 0) + 2 * bonus_section + bonus_evenement
        forces[tick] = max(forces.get(tick, 0), score)
    return forces


def calculer_coupes(duree, nombre, forces):
    import numpy as np

    if nombre == 1:
        return []
    mini, maxi = round(MINIMUM * CADENCE), round(MAXIMUM * CADENCE)
    cible = duree * CADENCE / nombre
    fin = duree * CADENCE
    # Une coupe hors temps coûte davantage que l'ensemble des pénalités musicales.
    penalite = (1 + ((maxi - mini) / mini) ** 2 + max(forces.values(), default=0)) * nombre
    couts = np.full(math.ceil(fin), penalite)
    for tick, score in forces.items():
        if 0 < tick < len(couts):
            couts[tick] = -score

    debut_precedent = 0
    precedent = np.array([0.0])
    chemins = []
    for indice in range(1, nombre):
        restants = nombre - indice
        debut = max(indice * mini, math.ceil(fin - restants * maxi))
        dernier = min(indice * maxi, math.floor(fin - restants * mini))
        courant = np.full(dernier - debut + 1, np.inf)
        parents = np.full(len(courant), -1, dtype=np.int32)
        for longueur in range(maxi, mini - 1, -1):
            gauche = max(debut, debut_precedent + longueur)
            droite = min(dernier + 1, debut_precedent + longueur + len(precedent))
            if gauche >= droite:
                continue
            origine = gauche - longueur - debut_precedent
            plage = slice(gauche - debut, droite - debut)
            candidats = precedent[origine:origine + droite - gauche] + ((longueur - cible) / cible) ** 2
            meilleurs = candidats < courant[plage]
            courant[plage][meilleurs] = candidats[meilleurs]
            parents[plage][meilleurs] = np.arange(gauche - longueur, droite - longueur)[meilleurs]
        chemins.append((debut, parents))
        precedent = courant + couts[debut:dernier + 1]
        debut_precedent = debut

    ticks = np.arange(debut_precedent, debut_precedent + len(precedent))
    couts_fin = precedent + ((fin - ticks - cible) / cible) ** 2
    if not len(ticks) or not np.isfinite(couts_fin).any():
        raise ErreurClip('La durée ne permet pas ce nombre de plans sur la grille.')
    tick = int(ticks[couts_fin.argmin()])
    coupes = []
    for debut, parents in reversed(chemins):
        coupes.append(tick)
        tick = int(parents[tick - debut])
    return coupes[::-1]


def transition_automatique(analyse, t, alternance):
    if any(abs(t - debut) <= TOLERANCE + EPSILON for debut in debuts_sections(analyse)):
        return dict(type=('glissement', 'zoom')[alternance % 2], duree_s=0.5)
    if any(e['type'] == 'montee' and e['force'] >= 0.2 and abs(t - e['t']) <= 0.3 + EPSILON
           for e in analyse.get('evenements', [])):
        return dict(type='eclair', duree_s=0)
    energie = analyse.get('energie', {})
    pas = energie.get('pas_s', 0.1)
    valeurs = energie.get('valeurs', [])
    avant = valeurs[max(0, math.ceil((t - 1) / pas)):math.ceil(t / pas)]
    apres = valeurs[math.ceil(t / pas):math.ceil((t + 1) / pas)]
    if avant and apres:
        a, b = sum(avant) / len(avant), sum(apres) / len(apres)
        if a - b >= 0.15 or max(a, b) <= 0.25:
            return dict(type='fondu', duree_s=0.6)
    return dict(type='coupe', duree_s=0)


def ajuster_images(document):
    plans = document['plans']
    transitions = [document['entree'], *(p['transition'] for p in plans[:-1]), document['sortie']]
    for plan, entree, sortie in zip(plans, transitions, transitions[1:]):
        longueur = plan['fin'] - plan['debut']
        # Les fondus au noir se font dans le plan : ils ne demandent aucune image en plus.
        voisines = [tr for tr in (entree, sortie) if tr['type'] != 'fondu_noir']
        excedent = sum(tr['duree_s'] for tr in voisines) - 2 * (MAXIMUM - longueur)
        for transition in sorted(voisines, key=lambda tr: -tr['duree_s']):
            if excedent <= EPSILON:
                break
            ancienne = transition['duree_s']
            nouvelle = max(0, ancienne - excedent)
            if transition['type'] in TRANSITIONS_LONGUES and nouvelle < 0.25 - EPSILON:
                transition['type'] = 'coupe'
                nouvelle = 0
            elif transition['type'] in TRANSITIONS_LONGUES:
                nouvelle = max(0.25, nouvelle)
            transition['duree_s'] = nouvelle
            excedent -= ancienne - nouvelle

    for plan, entree, sortie in zip(plans, transitions, transitions[1:]):
        duree = plan['fin'] - plan['debut'] + sum(
            tr['duree_s'] for tr in (entree, sortie) if tr['type'] != 'fondu_noir') / 2
        plan['images'] = max(17, 4 * math.ceil((duree - EPSILON) * CADENCE_SOURCE / 4) + 1)
    return document


def proposer_decoupage(analyse, nombre=None):
    duree = duree_analyse(analyse)
    minimum = math.ceil(duree / MAXIMUM)
    # Toutes les longueurs sauf la dernière sont sur la grille de sortie.
    maximum = math.floor(duree / MINIMUM)
    if nombre is None:
        nombre = max(minimum, min(maximum, round(duree / 4.3)))
    if type(nombre) is not int or not minimum <= nombre <= maximum:
        raise ErreurClip('Ce nombre de plans est incompatible avec la durée du morceau.')
    forces = reperes(analyse)
    coupes = calculer_coupes(duree, nombre, forces)
    bornes = [0.0, *(tick / CADENCE for tick in coupes), duree]
    plans = []
    alternance = 0
    for n, (debut, fin) in enumerate(zip(bornes, bornes[1:]), 1):
        plan = dict(n=n, debut=debut, fin=fin, hors_temps=n < nombre and coupes[n - 1] not in forces,
                    description=f'Plan {n} à décrire.', effets=[])
        if n < nombre:
            transition = transition_automatique(analyse, fin, alternance)
            alternance += transition['type'] in ('glissement', 'zoom')
            plan['transition'] = transition
        plans.append(plan)
    return ajuster_images(dict(version=1, duree_s=duree, entree=dict(type='fondu_noir', duree_s=0.5),
                               sortie=dict(type='fondu_noir', duree_s=0.5), plans=plans))


def valider_transition(transition, maximum, *, noir=False):
    if not isinstance(transition, dict) or not reel(duree := transition.get('duree_s')):
        raise ErreurClip('Une transition est invalide.')
    type_ = transition.get('type')
    if noir:
        valide = type_ == 'fondu_noir' and 0 <= duree <= maximum
    else:
        valide = ((type_ in TRANSITIONS_COURTES and duree == 0)
                  or (type_ in TRANSITIONS_LONGUES and 0.25 <= duree <= min(1.0, maximum)))
    if not valide:
        raise ErreurClip('Le type ou la durée d’une transition est invalide.')
    return dict(type=type_, duree_s=duree)


def valider_effets(effets):
    if not isinstance(effets, list):
        raise ErreurClip('Les effets d’un plan doivent former une liste.')
    resultat = []
    for effet in effets:
        if (not isinstance(effet, dict) or not isinstance(nom := effet.get('nom'), str)
                or not re.fullmatch(r'[a-z_]{1,40}', nom)
                or not reel(intensite := effet.get('intensite')) or not 0 <= intensite <= 1):
            raise ErreurClip('Le nom ou l’intensité d’un effet est invalide.')
        resultat.append(dict(nom=nom, intensite=intensite))
    return resultat


def valider_decoupage(document, analyse):
    duree = duree_analyse(analyse)
    if (not isinstance(document, dict) or type(document.get('version')) is not int or document['version'] != 1
            or not reel(d := document.get('duree_s')) or abs(d - duree) > TOLERANCE + EPSILON
            or not isinstance(bruts := document.get('plans'), list) or not bruts):
        raise ErreurClip('Le document des plans est invalide ou sa durée ne correspond pas au morceau.')
    plans = []
    attendu = 0.0
    reperes_ = [*debuts_sections(analyse), *(r['t'] for cle in ('temps', 'attaques') for r in analyse.get(cle, []))]
    for n, brut in enumerate(bruts, 1):
        dernier = n == len(bruts)
        if (not isinstance(brut, dict) or type(brut.get('n')) is not int or brut['n'] != n
                or not reel(debut := brut.get('debut')) or not reel(fin := brut.get('fin'))
                or abs(debut - attendu) > TOLERANCE + EPSILON
                or (dernier and abs(fin - duree) > TOLERANCE + EPSILON)):
            raise ErreurClip('Les plans doivent être numérotés et contigus sur toute la durée du morceau.')
        fin = duree if dernier else fin
        longueur = fin - attendu
        if not MINIMUM - EPSILON <= longueur <= MAXIMUM + EPSILON:
            raise ErreurClip('Chaque plan doit durer de 1,5 à 5 secondes.')
        if not texte_non_vide(description := brut.get('description')):
            raise ErreurClip('Chaque plan doit avoir une description.')
        if type(brut.get('hors_temps', False)) is not bool:
            raise ErreurClip('Le marqueur hors temps doit être booléen.')
        hors_temps = not dernier and all(abs(fin - t) > TOLERANCE + EPSILON for t in reperes_)
        plans.append(dict(n=n, debut=attendu, fin=fin, hors_temps=hors_temps,
                          description=description.strip(), effets=valider_effets(brut.get('effets'))))
        attendu = fin
    if 'transition' in bruts[-1]:
        raise ErreurClip('Le dernier plan ne doit pas avoir de transition vers un autre plan.')
    longueurs = [p['fin'] - p['debut'] for p in plans]
    for i, plan in enumerate(plans[:-1]):
        plan['transition'] = valider_transition(bruts[i].get('transition'), min(longueurs[i:i + 2]))
    return ajuster_images(dict(version=1, duree_s=duree, plans=plans,
                               entree=valider_transition(document.get('entree'), longueurs[0], noir=True),
                               sortie=valider_transition(document.get('sortie'), longueurs[-1], noir=True)))


def proposer_plans(projet, nombre=None):
    projet.exiger_parents('plans')
    destination = projet.chemin(PROPOSITION)
    ecrire_json(destination, proposer_decoupage(lire_json(projet.chemin(ANALYSE)), nombre))
    return destination


def choisir_plans(projet, source):
    projet.exiger_parents('plans')
    document = valider_decoupage(lire_json(source), lire_json(projet.chemin(ANALYSE)))
    destination = projet.chemin(PLANS)
    ecrire_json(destination, document)
    projet.terminer('plans', [PLANS])
    for plan in document['plans']:
        if plan['hors_temps']:
            print(f'Coupe après le plan {plan["n"]} à {plan["fin"]:g} s : hors des repères musicaux.',
                  file=sys.stderr)
    return destination
