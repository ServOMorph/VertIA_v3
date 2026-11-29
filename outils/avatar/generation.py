"""Esquisses, quatre vues, retouches et planches, par le portail."""

import re
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

from outils.clip.portail import ID_DEMANDE, preparer_inbox
from outils.clip.projet import ecriture_atomique, empreinte, empreinte_fichier

from . import composition
from .composition import NOMS_VUES, VUES
from .questionnaire import ErreurAvatar, verifier_texte


CAPACITE = 'image.generer'
TAILLE_ESQUISSE = (832, 1216)
TAILLE_VUE = (768, 1344)
NOMBRE_ESQUISSES = 4
# Ces codes touchent tout le lot : portail indisponible, en pause, trop long ou mal appelé.
BLOQUANTS = {5, 7, 8, 9, 10}


def sauver_png(image, destination):
    with ecriture_atomique(destination) as fichier:
        image.save(fichier, format='PNG')


def intact(generation, relatif, digest):
    try:
        return empreinte_fichier(generation.chemin(relatif)) == digest
    except (OSError, ValueError, ErreurAvatar):
        return False


def source_intacte(generation, fiche, nom):
    if not intact(generation, fiche['fichier'], fiche['sha256']):
        raise ErreurAvatar(f'{nom} : fichier introuvable ou modifié.')
    return generation.chemin(fiche['fichier'])


def verifier_image(chemin):
    try:
        with Image.open(chemin, formats=['PNG']) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ErreurAvatar('Le portail n’a pas livré un PNG lisible.', 1) from None


def produire(generation, portail, cle, params, relatif, enregistrer, *, essais, delai):
    def apres_copie(chemin):
        try:
            verifier_image(chemin)
        except ErreurAvatar:
            generation.demandes.pop(cle, None)
            generation.sauver()
            raise
        enregistrer(empreinte_fichier(chemin))
        generation.sauver()

    portail.produire(generation, cle, CAPACITE, params, relatif, essais=essais,
                     apres_copie=apres_copie, delai=delai)


def planche(cases, destination, colonnes, taille):
    largeur, hauteur = taille
    lignes = (len(cases) + colonnes - 1) // colonnes
    image = Image.new('RGB', (colonnes * largeur, lignes * (hauteur + 40)), '#f4eee8')
    dessin = ImageDraw.Draw(image)
    police = ImageFont.load_default(size=22)
    for index, (legende, chemin) in enumerate(cases):
        x, y = index % colonnes * largeur, index // colonnes * (hauteur + 40)
        if chemin is not None:
            with Image.open(chemin, formats=['PNG']) as source:
                vignette = ImageOps.contain(source.convert('RGB'), (largeur - 12, hauteur - 12),
                                            method=Image.Resampling.LANCZOS)
            image.paste(vignette, (x + (largeur - vignette.width) // 2,
                                   y + (hauteur - vignette.height) // 2))
        dessin.text((x + largeur // 2, y + hauteur + 18), legende, font=police, fill='#3b2b33',
                    anchor='mm')
    sauver_png(image, destination)


def planche_esquisses(generation):
    cases = [(e['id'], generation.chemin(e['fichier'])) for e in generation.donnees['esquisses']
             if e.get('sha256') and intact(generation, e['fichier'], e['sha256'])]
    if not cases:
        return None
    destination = generation.chemin('esquisses/planche.png')
    cases = cases[-12:]
    planche(cases, destination, min(len(cases), 4), (416, 608))
    return destination


def planche_vues(generation):
    ordre = ('face', 'profil_gauche', 'dos', 'profil_droit')
    fiches = generation.donnees['vues']
    presentes = {vue: fiches[vue] for vue in ordre
                 if vue in fiches and intact(generation, fiches[vue]['fichier'], fiches[vue]['sha256'])}
    if not presentes:
        return None
    destination = generation.chemin('vues/planche.png')
    cases = [(NOMS_VUES[vue], generation.chemin(presentes[vue]['fichier']) if vue in presentes else None)
             for vue in ordre]
    planche(cases, destination, 4, (432, 756))
    generation.donnees['planche'] = dict(
        fichier='vues/planche.png', sources={vue: fiche['sha256'] for vue, fiche in presentes.items()})
    generation.sauver()
    return destination


def esquisses(generation, portail, reponses, *, nombre=NOMBRE_ESQUISSES, graine=None, essais=3,
              delai=None):
    if not 1 <= nombre <= 8:
        raise ErreurAvatar('Produisez de 1 à 8 esquisses à la fois.')
    if graine is not None and not 0 <= graine < 2**31:
        raise ErreurAvatar('La graine doit être un entier entre 0 et 2147483647.')
    prompt = composition.prompt_esquisse(reponses)
    base = empreinte(prompt)
    fiches = generation.donnees['esquisses']
    # Une esquisse prévue mais jamais soumise ne doit pas ressusciter un ancien portrait-robot.
    fiches[:] = [e for e in fiches if e.get('sha256') or f'esquisse.{e["id"]}' in generation.demandes
                 or (e['base'] == base and graine is None)]
    prevues = [e for e in fiches if not e.get('sha256')]
    if prevues:
        print(f'Reprise de {len(prevues)} esquisse(s) déjà prévue(s).', file=sys.stderr)
    else:
        compteur = generation.donnees['compteurs'].get('esquisses', 0)
        depart = graine if graine is not None else reponses['graine'] + compteur
        for rang in range(nombre):
            seed = (depart + rang) % 2**31
            largeur, hauteur = TAILLE_ESQUISSE
            prevues.append(dict(
                id=f'e{compteur + rang + 1:02d}', graine=seed, base=base,
                params=dict(prompt=prompt, largeur=largeur, hauteur=hauteur, seed=seed)))
        generation.donnees['compteurs']['esquisses'] = compteur + nombre
        fiches.extend(prevues)
    generation.sauver()

    livrees, echecs = [], []
    for fiche in prevues:
        relatif = f'esquisses/{fiche["id"]}.png'

        def enregistrer(digest):
            fiche.pop('params')
            fiche.update(fichier=relatif, sha256=digest)

        try:
            produire(generation, portail, f'esquisse.{fiche["id"]}', fiche['params'], relatif,
                     enregistrer, essais=essais, delai=delai)
            livrees.append(generation.chemin(relatif))
        except ErreurAvatar as exc:
            if exc.code in BLOQUANTS:
                planche_esquisses(generation)
                raise ErreurAvatar(f'Esquisse {fiche["id"]} : {exc}', exc.code) from None
            print(f'Esquisse {fiche["id"]} : {exc}', file=sys.stderr)
            echecs.append(exc.code)
    feuille = planche_esquisses(generation)
    if echecs:
        raise ErreurAvatar(f'{len(echecs)} esquisse(s) en échec. Relancez la commande.', echecs[0])
    return [*livrees, feuille]


def adopter(generation, demande, graine):
    """Rattache comme esquisse une demande d'image déjà déposée au portail."""
    if not re.fullmatch(ID_DEMANDE, demande):
        raise ErreurAvatar('Identifiant de demande invalide.')
    if not 0 <= graine < 2**31:
        raise ErreurAvatar('La graine doit être un entier entre 0 et 2147483647.')
    if any(fiche.get('id') == demande for fiche in generation.demandes.values()) or any(
            e.get('demande') == demande for e in generation.donnees['esquisses']):
        raise ErreurAvatar('Cette demande est déjà rattachée.')
    compteur = generation.donnees['compteurs'].get('esquisses', 0) + 1
    identifiant = f'e{compteur:02d}'
    params = dict(demande=demande, seed=graine)
    generation.donnees['compteurs']['esquisses'] = compteur
    generation.donnees['esquisses'].append(dict(
        id=identifiant, graine=graine, base=composition.EXTERNE, demande=demande, params=params))
    generation.demandes[f'esquisse.{identifiant}'] = dict(
        empreinte=empreinte([CAPACITE, params]), id=demande,
        destination=f'esquisses/{identifiant}.png')
    generation.sauver()
    return identifiant


def choisir(generation, identifiant):
    fiche = next((e for e in generation.donnees['esquisses']
                  if e['id'] == identifiant and e.get('sha256')), None)
    if fiche is None:
        raise ErreurAvatar('Esquisse inconnue ou pas encore livrée.')
    chemin = source_intacte(generation, fiche, f'Esquisse {identifiant}')
    generation.donnees['choix'] = identifiant
    generation.sauver()
    return chemin


def toile(generation, methode, portrait):
    largeur, hauteur = TAILLE_VUE
    image = Image.new('RGB', TAILLE_VUE, '#d9d9d7')
    dessin = ImageDraw.Draw(image)
    sol = hauteur * 5 // 6
    dessin.rectangle((0, sol, largeur, hauteur), fill='#cfcfcc')
    if methode == 'toile':
        with Image.open(portrait, formats=['PNG']) as source:
            reduite = ImageOps.contain(source.convert('RGB'), (largeur * 2 // 5, hauteur * 2 // 5),
                                       method=Image.Resampling.LANCZOS)
        image.paste(reduite, ((largeur - reduite.width) // 2, hauteur // 20))
    destination = generation.chemin(f'.travail/{methode}.png')
    sauver_png(image, destination)
    return preparer_inbox(destination)


def graine_vue(reponses, vue, numero, graine):
    if graine is not None:
        if not 0 <= graine < 2**31:
            raise ErreurAvatar('La graine doit être un entier entre 0 et 2147483647.')
        return graine
    return (reponses['graine'] + 1000 * numero + VUES.index(vue)) % 2**31


def lancer(generation, portail, vue, tentative=None, *, essais, delai):
    """Soumet la tentative donnée, ou reprend celle qui est enregistrée pour cette vue."""
    cle = f'vue.{vue}'
    donnees = generation.donnees
    if tentative is None:
        tentative = donnees['tentatives'].get(cle)
        if tentative is None:
            raise ErreurAvatar(f'Demande sans trace pour la vue {vue}. Utilisez « oublier ».', 1)
    else:
        donnees['tentatives'][cle] = tentative
        donnees['compteurs'][cle] = tentative['numero']
        generation.sauver()
    relatif = f'vues/{vue}_{tentative["numero"]:03d}.png'

    def enregistrer(digest):
        fiche = {nom: tentative[nom] for nom in ('base', 'graine', 'methode', 'decor', 'numero', 'retouche')}
        donnees['vues'][vue] = dict(fiche, fichier=relatif, sha256=digest)
        del donnees['tentatives'][cle]

    produire(generation, portail, cle, tentative['params'], relatif, enregistrer, essais=essais,
             delai=delai)
    return generation.chemin(relatif)


def preparer_vue(generation, reponses, vue, *, refaire, graine, methode, decor):
    donnees = generation.donnees
    esquisse = composition.esquisse_choisie(donnees)
    if esquisse is None:
        raise ErreurAvatar('Choisissez d’abord une esquisse avec « choisir ».')
    portrait = source_intacte(generation, esquisse, 'Esquisse choisie')
    fiche = donnees['vues'].get(vue)
    ancienne = fiche or {}
    if vue == 'face':
        methode = methode or ancienne.get('methode', 'fond')
        decor = decor or ancienne.get('decor', 'studio')
    else:
        face = donnees['vues'].get('face')
        if face is None or composition.etat_vue(reponses, donnees, 'face') != 'prete':
            raise ErreurAvatar('Produisez d’abord une vue de face à jour (--vue face).')
        source_face = source_intacte(generation, face, 'Vue de face')
        methode, decor = 'fond', face['decor']
    if (fiche and not refaire and graine is None and methode == fiche['methode']
            and decor == fiche['decor'] and composition.etat_vue(reponses, donnees, vue) == 'prete'
            and intact(generation, fiche['fichier'], fiche['sha256'])):
        return None
    if vue == 'face':
        references = [toile(generation, methode, portrait)]
        if methode == 'fond':
            references.append(preparer_inbox(portrait))
    else:
        references = [preparer_inbox(source_face)]
        if vue != 'dos':
            references.append(preparer_inbox(portrait))
    numero = donnees['compteurs'].get(f'vue.{vue}', 0) + 1
    seed = graine_vue(reponses, vue, numero, graine)
    prompt = composition.prompt_vue(reponses, vue, methode=methode, decor=decor)
    return dict(
        numero=numero, graine=seed, methode=methode, decor=decor, retouche=None,
        base=composition.base_vue(reponses, donnees, vue, methode=methode, decor=decor),
        params=dict(prompt=prompt, mode='edit', references=references, seed=seed))


def vues(generation, portail, reponses, selection=None, *, refaire=False, graine=None, methode=None,
         decor=None, essais=3, delai=None):
    selection = [vue for vue in VUES if vue in (selection or VUES)]
    chemins = []
    try:
        for vue in selection:
            if f'vue.{vue}' in generation.demandes:
                print(f'Vue {vue} : reprise de la demande en cours avec ses réglages d’origine.',
                      file=sys.stderr)
                chemins.append(lancer(generation, portail, vue, essais=essais, delai=delai))
                continue
            tentative = preparer_vue(generation, reponses, vue, refaire=refaire, graine=graine,
                                     methode=methode, decor=decor)
            if tentative is None:
                print(f'Vue {vue} : déjà à jour (--refaire pour une autre).', file=sys.stderr)
                chemins.append(generation.chemin(generation.donnees['vues'][vue]['fichier']))
            else:
                chemins.append(lancer(generation, portail, vue, tentative, essais=essais, delai=delai))
    finally:
        feuille = planche_vues(generation)
    return [*chemins, feuille]


def retoucher(generation, portail, reponses, vue, consigne, *, anglais=None, graine=None, essais=3,
              delai=None):
    consigne = verifier_texte(consigne)
    if anglais is not None:
        anglais = verifier_texte(anglais)
    cle = f'vue.{vue}'
    donnees = generation.donnees
    if cle in generation.demandes:
        if donnees['tentatives'].get(cle, {}).get('retouche') != consigne:
            raise ErreurAvatar('Une autre demande est en cours pour cette vue : reprenez-la avec '
                               '« vues » avant de retoucher.')
        tentative = None
    else:
        fiche = donnees['vues'].get(vue)
        if fiche is None:
            raise ErreurAvatar('Cette vue n’a pas encore été produite.')
        source = source_intacte(generation, fiche, f'Vue {vue}')
        numero = donnees['compteurs'].get(cle, 0) + 1
        seed = graine_vue(reponses, vue, numero, graine)
        # La base est conservée : une vue périmée reste périmée après sa retouche.
        tentative = dict(
            numero=numero, graine=seed, methode=fiche['methode'], decor=fiche['decor'],
            retouche=consigne, base=fiche['base'],
            params=dict(prompt=composition.prompt_retouche(reponses, anglais or consigne),
                        mode='edit', references=[preparer_inbox(source)], seed=seed))
    chemin = lancer(generation, portail, vue, tentative, essais=essais, delai=delai)
    return [chemin, planche_vues(generation)]


def oublier(generation, cle=None):
    donnees = generation.donnees
    prevues = {f'esquisse.{e["id"]}' for e in donnees['esquisses'] if not e.get('sha256')}
    connues = sorted(prevues | generation.demandes.keys() | donnees['tentatives'].keys())
    if cle is not None and cle not in connues:
        raise ErreurAvatar('Demande inconnue : ' + (', '.join(connues) or 'aucune en cours') + '.')
    retirees = [cle] if cle else connues
    for nom in retirees:
        generation.demandes.pop(nom, None)
        donnees['tentatives'].pop(nom, None)
    donnees['esquisses'][:] = [e for e in donnees['esquisses']
                               if e.get('sha256') or f'esquisse.{e["id"]}' not in retirees]
    generation.sauver()
    return retirees
