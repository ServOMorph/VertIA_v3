"""Préparation et composition des effets réactifs à la musique."""

import bisect
import math

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter

from .plans import lire_json, valider_effets
from .projet import ErreurClip, ecrire_json


EFFETS = '11_effets/effets.json'
REGISTRE = ('particules', 'halo', 'pulsation', 'balayage', 'grain', 'vignettage')
DEFAUTS = {'grain': 0.18, 'vignettage': 0.28}
# Zoom fixe propre à un plan (jusqu'à 25 %), pour écarter un défaut de bord d'une vidéo.
RECADRAGE = 'recadrage'


def liste_effets(valeurs):
    effets = valider_effets(valeurs)
    noms = set()
    for effet in effets:
        nom = effet['nom']
        if nom != RECADRAGE and nom not in REGISTRE:
            raise ErreurClip(f'Effet inconnu « {nom} ».')
        if nom in noms:
            raise ErreurClip(f'Effet « {nom} » répété dans la même liste.')
        noms.add(nom)
    return effets


def preparer_effets(plans, document=None):
    numeros = {str(plan['n']) for plan in plans}
    if document is None:
        document = {'plans': {str(plan['n']): plan['effets'] for plan in plans}}
    if not isinstance(document, dict) or document.keys() - {'plans', 'global'}:
        raise ErreurClip('Le document d’effets attend les champs « plans » et « global ».')
    choix = document.get('plans', {})
    if not isinstance(choix, dict) or choix.keys() - numeros:
        raise ErreurClip('Le document d’effets référence un plan inconnu.')
    globaux = DEFAUTS | intensites(liste_effets(document.get('global', [])))
    return {'global': [dict(nom=nom, intensite=valeur) for nom, valeur in globaux.items()],
            'plans': {n: liste_effets(choix.get(n, [])) for n in sorted(numeros, key=int)}}


def regler_effets(projet, source=None):
    from .plans import PLANS

    projet.exiger_parents('effets')
    plans = lire_json(projet.chemin(PLANS))['plans']
    document = preparer_effets(plans, None if source is None else lire_json(source))
    destination = projet.chemin(EFFETS)
    ecrire_json(destination, document)
    projet.terminer('effets', [EFFETS])
    return destination


def intensites(effets):
    return {e['nom']: e['intensite'] for e in effets}


def douceur(x):
    x = min(1, max(0, x))
    return x * x * (3 - 2 * x)


def zoomer(image, facteur):
    largeur, hauteur = image.size
    dx = largeur * (1 - 1 / facteur) / 2
    dy = hauteur * (1 - 1 / facteur) / 2
    return image.transform(image.size, Image.Transform.EXTENT,
                           (dx, dy, largeur - dx, hauteur - dy), Image.Resampling.BICUBIC)


def impulsion(reperes, t, duree):
    i = bisect.bisect_right(reperes, t)
    return douceur(1 - (t - reperes[i - 1]) / duree) if i else 0


class Effets:
    def __init__(self, document, analyse, palette, taille, graine):
        globaux = intensites(document['global'])
        self.plans = {int(n): globaux | intensites(effets) for n, effets in document['plans'].items()}
        self.analyse = analyse.get('energie', {})
        valeurs = np.asarray(self.analyse.get('valeurs', []))
        self.integrale = np.r_[0, np.cumsum((valeurs[:-1] + valeurs[1:]) * 0.5
                                          * self.analyse.get('pas_s', 0.1))]
        self.temps = sorted(r['t'] for cle in ('temps', 'attaques') for r in analyse.get(cle, []))
        self.montees = sorted(r['t'] for r in analyse.get('evenements', []) if r['type'] == 'montee')
        generateur = np.random.default_rng(graine)
        self.particules = generateur.random((46, 5))
        self.palette = [ImageColor.getrgb(couleur) for couleur in palette]
        self.grains = [Image.fromarray(np.clip(generateur.normal(128, 18, taille[::-1]), 0, 255)
                                       .astype(np.uint8)).convert('RGB') for _ in range(4)]
        self.reduit = tuple(max(1, round(dim / 6)) for dim in taille)
        largeur, hauteur = self.reduit
        y, x = np.ogrid[-1:1:complex(0, hauteur), -1:1:complex(0, largeur)]
        self.vignette = np.clip((x*x + y*y - 0.15) / 1.85, 0, 1) ** 1.5
        self.oblique = x + 0.55 * y
        self.lueur = Image.new('RGB', self.reduit, (255, 218, 167))

    def recadrer(self, image, plan):
        intensite = self.plans[plan].get(RECADRAGE, 0)
        return zoomer(image, 1 + 0.25 * intensite) if intensite else image

    def energie(self, t):
        valeurs = self.analyse.get('valeurs')
        if not valeurs:
            return 0, 0
        position = min(t / self.analyse['pas_s'], len(valeurs) - 1)
        i = int(position)
        fraction = position - i
        energie = valeurs[i] * (1 - fraction) + valeurs[min(i + 1, len(valeurs) - 1)] * fraction
        return energie, t * 0.65 + self.integrale[i] + fraction * energie * self.analyse['pas_s']

    def appliquer(self, image, i, t, plan, suivant=None, proportion=0):
        a, b = self.plans[plan], self.plans[suivant or plan]
        valeurs = {nom: a.get(nom, 0) * (1 - proportion) + b.get(nom, 0) * proportion
                   for nom in REGISTRE}
        energie, mouvement = self.energie(t)
        temps = impulsion(self.temps, t, 0.18)
        intensite = valeurs['pulsation'] * temps
        if intensite:
            image = zoomer(image, 1 + 0.04 * intensite)
        if valeurs['halo']:
            lueurs = image.resize(self.reduit, Image.Resampling.BOX)
            niveau = lueurs.convert('L').point(lambda p: max(0, (p - 125) * 255 / 130))
            lueurs = Image.composite(lueurs, Image.new('RGB', self.reduit), niveau)
            image = self.ecran(image, lueurs.filter(ImageFilter.GaussianBlur(2)), 0.65 * valeurs['halo'])
        if valeurs['particules']:
            gerbe = impulsion(self.montees, t, 0.38)
            lueurs = self.dessiner_particules(mouvement, energie, gerbe, t)
            image = self.ecran(image, lueurs, valeurs['particules'])
        if valeurs['balayage']:
            centre = (t % 2.8) / 2.8 * 3.9 - 1.95
            masque = np.exp(-((self.oblique - centre) / 0.14) ** 2) * (36 + 60 * energie)
            lueurs = Image.composite(self.lueur, Image.new('RGB', self.reduit),
                                     Image.fromarray(masque.astype(np.uint8)))
            image = self.ecran(image, lueurs, valeurs['balayage'])
        if valeurs['grain']:
            grain = ImageChops.offset(self.grains[i % len(self.grains)], (i * 43) % image.width, 0)
            image = Image.blend(image, ImageChops.add(image, grain, offset=-128), valeurs['grain'])
        if valeurs['vignettage']:
            masque = Image.fromarray((255 - 130 * valeurs['vignettage'] * self.vignette).astype(np.uint8))
            image = ImageChops.multiply(image, masque.resize(image.size, Image.Resampling.BILINEAR).convert('RGB'))
        return image

    def ecran(self, image, lumiere, intensite):
        lumiere = lumiere.resize(image.size, Image.Resampling.BILINEAR)
        return Image.blend(image, ImageChops.screen(image, lumiere), intensite)

    def dessiner_particules(self, mouvement, energie, gerbe, t):
        couche = Image.new('RGB', self.reduit)
        dessin = ImageDraw.Draw(couche)
        largeur, hauteur = self.reduit
        for n, (x, y, z, phase, angle) in enumerate(self.particules):
            rayon = max(0.6, largeur * (0.004 + z * 0.011))
            px = ((x + 0.023 * math.sin(phase * math.tau + mouvement)) % 1) * largeur
            py = ((y - mouvement * (0.025 + z * 0.10)) % 1) * hauteur
            eclat = (0.24 + 0.44 * energie) * (0.70 + 0.30 * math.sin(t * 2 + phase * math.tau))
            if n < 14 and gerbe:
                distance = (1 - gerbe) * (0.08 + z * 0.38)
                px = largeur * (0.5 + distance * math.cos(math.tau * angle))
                py = hauteur * (0.53 + distance * math.sin(math.tau * angle))
                eclat += 0.32 * gerbe
            teinte = tuple(round(p * eclat) for p in self.palette[n % len(self.palette)])
            dessin.ellipse((px - rayon, py - rayon, px + rayon, py + rayon), fill=teinte)
        return couche.filter(ImageFilter.GaussianBlur(0.75))
