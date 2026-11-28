"""Propositions, choix et planches pour les étapes script et style."""

import json
import os
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .projet import (ErreurClip, ROOT, copier_atomiquement, ecriture_atomique, ecrire_json,
                     empreinte, empreinte_fichier)


SCRIPT = '02_script/script.md'
STYLES = '03_style/styles.json'
STYLE = '03_style/style.json'


def police(nom, taille, *, repli=False):
    dossier = Path(os.environ.get('VERTIA_CLIP_POLICES', ROOT / 'engines' / 'clip' / 'polices'))
    try:
        return ImageFont.truetype(str(dossier / f'{nom}.ttf'), taille)
    except OSError:
        if repli:
            return ImageFont.load_default(size=taille)
        raise ErreurClip(f'Police « {nom} » absente ou illisible dans {dossier}.') from None


def lire_texte(chemin):
    try:
        texte = Path(chemin).read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError):
        raise ErreurClip('Le fichier texte est introuvable ou illisible.') from None
    if not texte.strip() or '\0' in texte:
        raise ErreurClip('Le fichier texte est vide ou invalide.')
    return texte


def proposer_script(projet, portail, consigne=''):
    projet.exiger_parents('script')
    cle = 'script.proposer'
    demande = projet.demandes.get(cle)
    if demande:
        relatif = demande['destination']
    else:
        dossier = projet.chemin('02_script')
        numeros = (int(m[1]) for chemin in dossier.glob('proposition_*.md')
                   if (m := re.fullmatch(r'proposition_(\d+)\.md', chemin.name)))
        relatif = f'02_script/proposition_{max(numeros, default=0) + 1}.md'
    reglages = projet.reglages
    prompt = (f'Titre : {reglages["titre"]}\nThème : {reglages["theme"]}\n'
              f'Durée : {reglages["duree_s"]} secondes\nFormat : {reglages["format"]}')
    if consigne:
        prompt += f'\nConsigne : {consigne}'
    if len(prompt) > 32000:
        raise ErreurClip('Le brief et la consigne dépassent la longueur acceptée par le portail.')
    params = dict(prompt=prompt, seed=reglages['graine'],
                  systeme='Écris en français un script de clip musical en Markdown, avec une progression visuelle.')
    return portail.produire(projet, cle, 'chat.generer', params, relatif)


def choisir_script(projet, source):
    projet.exiger_parents('script')
    lire_texte(source)
    destination = projet.chemin(SCRIPT)
    copier_atomiquement(Path(source), destination)
    projet.terminer('script', [SCRIPT])
    return destination


def liste_bornee(valeur, minimum, maximum):
    return isinstance(valeur, list) and minimum <= len(valeur) <= maximum


def texte_non_vide(valeur):
    return isinstance(valeur, str) and bool(valeur.strip()) and '\0' not in valeur


def valider_styles(donnees):
    if not isinstance(donnees, dict):
        raise ErreurClip('Le document des styles doit être un objet JSON.')
    scenes, styles = donnees.get('scenes'), donnees.get('styles')
    if not liste_bornee(scenes, 1, 4) or not all(texte_non_vide(scene) for scene in scenes):
        raise ErreurClip('Le document doit contenir de 1 à 4 descriptions de scènes.')
    if not liste_bornee(styles, 2, 6):
        raise ErreurClip('Le document doit contenir de 2 à 6 styles.')
    normalises = []
    identifiants = set()
    for style in styles:
        if not isinstance(style, dict):
            raise ErreurClip('Chaque style doit être un objet JSON.')
        identifiant = style.get('id')
        if not isinstance(identifiant, str) or not re.fullmatch(r'[a-z0-9-]{1,40}', identifiant):
            raise ErreurClip('Un identifiant de style est invalide.')
        if identifiant in identifiants:
            raise ErreurClip('Les identifiants des styles doivent être uniques.')
        identifiants.add(identifiant)
        nom, description, bloc = (style.get(cle) for cle in ('nom', 'description', 'bloc_prompt'))
        if not all(map(texte_non_vide, (nom, description, bloc))) or len(bloc) > 1500:
            raise ErreurClip('Le nom, la description ou le bloc de prompt d’un style est invalide.')
        negatif, palette = style.get('negatif'), style.get('palette')
        if not isinstance(negatif, str) or len(negatif) > 1000 or '\0' in negatif:
            raise ErreurClip('Le prompt négatif d’un style est invalide.')
        if not liste_bornee(palette, 2, 6) or not all(
                isinstance(couleur, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', couleur)
                for couleur in palette):
            raise ErreurClip('La palette d’un style doit contenir de 2 à 6 couleurs hexadécimales.')
        normalises.append(dict(id=identifiant, nom=nom, description=description,
                               bloc_prompt=bloc, negatif=negatif, palette=palette))
    return {'scenes': scenes, 'styles': normalises}


def extraire_styles(texte):
    try:
        donnees = json.loads(texte)
    except ValueError:
        for bloc in re.findall(r'```(?:json)?[ \t]*\r?\n([\s\S]*?)```', texte, flags=re.IGNORECASE):
            try:
                donnees = json.loads(bloc)
            except ValueError:
                continue
            if isinstance(donnees, dict) and 'scenes' in donnees and 'styles' in donnees:
                return valider_styles(donnees)
        decodeur = json.JSONDecoder()
        for debut in re.finditer(r'\{', texte):
            try:
                donnees, _ = decodeur.raw_decode(texte, debut.start())
            except ValueError:
                continue
            if isinstance(donnees, dict) and 'scenes' in donnees and 'styles' in donnees:
                return valider_styles(donnees)
        raise ErreurClip('Aucun bloc JSON de styles valide dans la réponse.')
    return valider_styles(donnees)


def charger_styles(chemin):
    try:
        donnees = json.loads(lire_texte(chemin))
    except ValueError:
        raise ErreurClip('Le document des styles contient un JSON invalide.') from None
    return valider_styles(donnees)


def proposer_styles(projet, portail, source=None):
    projet.exiger_parents('style')
    if source is not None:
        donnees = charger_styles(source)
    else:
        script = lire_texte(projet.chemin(SCRIPT))
        if len(script) > 32000:
            raise ErreurClip('Le script dépasse la longueur acceptée par le portail.')
        params = dict(
            prompt=script, seed=projet.reglages['graine'],
            systeme=('À partir du script, propose exactement quatre styles graphiques. '
                     'Réponds par un objet JSON avec scenes (1 à 4 descriptions en anglais) '
                     'et styles (objets contenant id unique en a-z, 0-9 ou tiret, nom, '
                     'description en français, bloc_prompt en anglais de 1 à 1500 caractères, '
                     'negatif de 0 à 1000 caractères, palette de 2 à 6 couleurs #rrggbb).'),
        )
        reponse = portail.produire(projet, 'style.proposer', 'chat.generer', params,
                                   '03_style/reponse_styles.md')
        donnees = extraire_styles(lire_texte(reponse))
    destination = projet.chemin(STYLES)
    ecrire_json(destination, donnees)
    return destination


def choisir_style(projet, identifiant):
    projet.exiger_parents('style')
    styles = charger_styles(projet.chemin(STYLES))['styles']
    style = next((style for style in styles if style['id'] == identifiant), None)
    if style is None:
        raise ErreurClip('Style inconnu.')
    destination = projet.chemin(STYLE)
    ecrire_json(destination, style)
    projet.choix['style'] = identifiant
    projet.terminer('style', [STYLE])
    return destination


def creer_planche(nom, images):
    largeur, hauteur, marge = 160, 277, 12
    fonte = police('Inter', 20, repli=True)
    etiquette = ' '.join(nom.split())
    largeur_planche = len(images) * (largeur + marge) + marge
    while fonte.getlength(etiquette) > largeur_planche - 2 * marge:
        etiquette = etiquette[:-2].rstrip('…') + '…'
    planche = Image.new('RGB', (largeur_planche, hauteur + 56), '#17181d')
    ImageDraw.Draw(planche).text((marge, 10), etiquette, font=fonte, fill='white')
    for index, chemin in enumerate(images):
        with Image.open(chemin) as image:
            vignette = ImageOps.contain(image.convert('RGB'), (largeur, hauteur),
                                       method=Image.Resampling.LANCZOS)
        x = marge + index * (largeur + marge) + (largeur - vignette.width) // 2
        planche.paste(vignette, (x, 42 + (hauteur - vignette.height) // 2))
    return planche


def sauver_png(image, destination):
    with ecriture_atomique(destination) as fichier:
        image.save(fichier, format='PNG')


def produire_image(projet, portail, style, scene, numero):
    identifiant = style['id']
    relatif = f'03_style/{identifiant}_{numero}.png'
    cle = f'style.planche.{identifiant}.{numero}'
    prompt = f'{scene}\n{style["bloc_prompt"]}'
    if len(prompt) > 4000:
        raise ErreurClip('Une scène et son bloc de style dépassent la longueur acceptée par le portail.')
    params = dict(prompt=prompt, negatif=style['negatif'], largeur=480, hauteur=832,
                  seed=projet.reglages['graine'])
    if projet.modele_images:
        params['modele'] = projet.modele_images
    signature = empreinte(['image.generer', params])
    fiche = projet.apercus.get(cle, {})
    if fiche.get('empreinte') == signature and projet.fichier_intact(relatif, fiche.get('sha256')):
        return projet.chemin(relatif)

    def enregistrer(chemin):
        try:
            with Image.open(chemin, formats=['PNG']) as image:
                image.load()
        except (OSError, ValueError, Image.DecompressionBombError):
            raise ErreurClip('Le portail n’a pas livré une image PNG lisible.', 1) from None
        projet.apercus[cle] = {'empreinte': signature, 'sha256': empreinte_fichier(chemin)}

    return portail.produire(projet, cle, 'image.generer', params, relatif, essais=3, apres_copie=enregistrer)


def produire_planches(projet, portail, ids=None):
    projet.exiger_parents('style')
    donnees = charger_styles(projet.chemin(STYLES))
    styles = {style['id']: style for style in donnees['styles']}
    if ids is not None and (not ids or any(identifiant not in styles for identifiant in ids)):
        raise ErreurClip('La liste contient un identifiant de style inconnu ou vide.')
    planches = []
    for identifiant in dict.fromkeys(styles if ids is None else ids):
        style = styles[identifiant]
        images = [produire_image(projet, portail, style, scene, numero)
                  for numero, scene in enumerate(donnees['scenes'], 1)]
        planche = creer_planche(style['nom'], images)
        sauver_png(planche, projet.chemin(f'03_style/planche_{identifiant}.png'))
        planches.append(planche)
    globale = Image.new('RGB', (max(p.width for p in planches), sum(p.height for p in planches)), '#17181d')
    y = 0
    for planche in planches:
        globale.paste(planche, (0, y))
        y += planche.height
    destination = projet.chemin('03_style/moodboard.png')
    sauver_png(globale, destination)
    return destination
