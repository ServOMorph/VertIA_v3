"""Validation du titrage et composition des cartouches dans la zone sûre."""

from PIL import Image, ImageDraw, ImageFilter

from .analyse import ANALYSE
from .effets import douceur
from .etapes import police
from .plans import duree_analyse, lire_json, reel
from .projet import ErreurClip, ecrire_json


TITRAGE = '12_titrage/titrage.json'
CREDITS = (
    'Un clip créé avec VertIA',
    'Images : Qwen-Image 2.1 (licence Qwen Research)',
    'Vidéo : Wan 2.1 14B (Apache 2.0), via WanGP',
    'Musique : ACE-Step (MIT)',
)


CREDITS_IMAGES = {'z_image': 'Images : Z-Image Turbo (Apache 2.0)'}


def preparer_titrage(reglages, duree, document=None, *, modele_images=None):
    credits = list(CREDITS)
    if modele_images in CREDITS_IMAGES:
        credits[1] = CREDITS_IMAGES[modele_images]
    valeurs = dict(titre=reglages['titre'], sous_titre='', titre_debut=min(0.6, duree * 0.2),
                   titre_fin=min(3.6, duree), credits=credits, credits_debut=max(0, duree - 3.4))
    if document is not None:
        if not isinstance(document, dict) or document.keys() - valeurs.keys():
            raise ErreurClip('Le document de titrage contient des champs invalides.')
        valeurs.update(document)
    for champ in ('titre', 'sous_titre'):
        texte = valeurs[champ]
        if not isinstance(texte, str) or '\0' in texte or len(texte) > 500:
            raise ErreurClip(f'Le champ « {champ} » doit contenir au plus 500 caractères.')
        valeurs[champ] = ' '.join(texte.split())
    credits = valeurs['credits']
    if not isinstance(credits, list) or not 1 <= len(credits) <= 12 or not all(
            isinstance(ligne, str) and ligne.strip() and '\0' not in ligne and len(ligne) <= 500
            for ligne in credits):
        raise ErreurClip('Les crédits doivent contenir de 1 à 12 lignes de 500 caractères au plus.')
    valeurs['credits'] = [' '.join(ligne.split()) for ligne in credits]
    debut, fin, derniers = (valeurs[k] for k in ('titre_debut', 'titre_fin', 'credits_debut'))
    if (not all(map(reel, (debut, fin, derniers))) or not 0 <= debut < fin <= duree
            or not 0 <= derniers < duree):
        raise ErreurClip('Les intervalles de titrage doivent rester dans la durée du morceau.')
    return valeurs


def titrer(projet, source=None):
    projet.exiger_parents('titrage')
    analyse = projet.chemin(ANALYSE)
    duree = (duree_analyse(lire_json(analyse)) if analyse.is_file() and projet.etapes['analyse']['etat'] == 'fait'
             else projet.reglages['duree_s'])
    document = preparer_titrage(projet.reglages, duree, None if source is None else lire_json(source),
                                modele_images=projet.modele_images)
    destination = projet.chemin(TITRAGE)
    ecrire_json(destination, document)
    projet.terminer('titrage', [TITRAGE])
    return destination


def retour_ligne(texte, fonte, largeur):
    ligne = ''
    for mot in texte.split():
        proposition = f'{ligne} {mot}' if ligne else mot
        if fonte.getlength(proposition) <= largeur:
            ligne = proposition
            continue
        if ligne:
            yield ligne
        ligne = ''
        for caractere in mot:
            if ligne and fonte.getlength(ligne + caractere) > largeur:
                yield ligne
                ligne = ''
            ligne += caractere
    if ligne:
        yield ligne


def composer_bloc(groupes, largeur, hauteur, repli):
    for proportion in (1, 0.88, 0.76, 0.65, 0.55, 0.45):
        lignes = []
        h = 0
        for textes, famille, taille, couleur in groupes:
            fonte = police(famille, max(6, round(taille * proportion)), repli=repli)
            if famille == 'CormorantGaramond':
                try:
                    fonte.set_variation_by_axes([550])
                except OSError:
                    pass
            pas = sum(fonte.getmetrics()) + max(1, fonte.size // 8)
            for texte in textes:
                for ligne in retour_ligne(texte, fonte, largeur):
                    lignes.append((ligne, fonte, couleur, h))
                    h += pas
        if h <= hauteur:
            break
    else:
        raise ErreurClip('Le texte est trop dense pour la zone sûre du titrage.')
    marge = max(3, largeur // 50)
    taille = (largeur + 2 * marge, h + 2 * marge)
    masque = Image.new('L', taille)
    image = Image.new('RGBA', taille)
    ombre, dessin = ImageDraw.Draw(masque), ImageDraw.Draw(image)
    for ligne, fonte, couleur, y in lignes:
        xy = (taille[0] // 2, y + marge)
        ombre.text(xy, ligne, fill=235, font=fonte, anchor='ma', stroke_width=max(1, fonte.size // 20))
        dessin.text(xy, ligne, fill=couleur, font=fonte, anchor='ma',
                    stroke_width=max(1, fonte.size // 65), stroke_fill=(25, 20, 25, 210))
    fond = Image.new('RGBA', taille)
    fond.putalpha(masque.filter(ImageFilter.GaussianBlur(max(1, largeur / 240))))
    return Image.alpha_composite(fond, image)


class Titrage:
    def __init__(self, document, taille, duree, *, repli=False):
        largeur, hauteur = taille
        echelle = max(1, 540 / largeur)
        composition = largeur * echelle
        zone = round(composition * 0.78)
        titre = [([document['titre']], 'CormorantGaramond', composition * 0.105, '#fff7e9'),
                 ([document['sous_titre']], 'Inter', composition * 0.032, '#f9d8ac')]
        credits = [([document['credits'][0]], 'Inter', composition * 0.037, '#f9d8ac'),
                   (document['credits'][1:], 'Inter', composition * 0.030, '#fff7e9')]
        bloc_titre = composer_bloc(titre, zone, round(hauteur * echelle * 0.28), repli)
        bloc_credits = composer_bloc(credits, zone, round(hauteur * echelle * 0.31), repli)
        if echelle > 1:
            bloc_titre = reduire_bloc(bloc_titre, echelle)
            bloc_credits = reduire_bloc(bloc_credits, echelle)
        self.taille = taille
        self.blocs = [
            (bloc_titre, document['titre_debut'], document['titre_fin'], round(hauteur * 0.31)),
            (bloc_credits, document['credits_debut'], duree, round(hauteur * 0.61)),
        ]

    def appliquer(self, image, t):
        largeur, hauteur = self.taille
        for bloc, debut, fin, centre in self.blocs:
            if debut < t < fin:
                fondu = min(0.48, (fin - debut) / 3)
                alpha = douceur(min(t - debut, fin - t) / fondu)
                x = (largeur - bloc.width) // 2
                y = round(centre - bloc.height / 2 + hauteur * 0.012 * (1 - douceur((t - debut) / fondu)))
                masque = bloc.getchannel('A').point(lambda niveau: round(niveau * alpha))
                image.paste(bloc, (x, y), masque)
        return image


def reduire_bloc(bloc, echelle):
    return bloc.resize(tuple(max(1, round(dim / echelle)) for dim in bloc.size), Image.Resampling.LANCZOS)
