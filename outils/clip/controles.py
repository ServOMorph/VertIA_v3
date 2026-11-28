"""Mesures du fichier encodé et planche de contrôle."""

import json
import math
import re
import subprocess
from collections import deque
from fractions import Fraction

import numpy as np
from PIL import Image, ImageDraw

from .etapes import police
from .plans import CADENCE
from .projet import ErreurClip


def executer_media(commande):
    try:
        return subprocess.run(commande, stdin=subprocess.DEVNULL, capture_output=True, check=True)
    except FileNotFoundError:
        raise ErreurClip(f'Exécutable introuvable « {commande[0]} ».') from None
    except subprocess.CalledProcessError as exc:
        erreur = exc.stderr.decode('utf-8', 'replace').strip()
        raise ErreurClip(f'Échec de {commande[0]} : {erreur}', 1) from None


def sonder(chemin):
    resultat = executer_media(['ffprobe', '-v', 'error', '-show_streams', '-show_format',
                               '-of', 'json', str(chemin)])
    return json.loads(resultat.stdout)


def niveau_sonore(chemin):
    analyse = executer_media(['ffmpeg', '-hide_banner', '-nostdin', '-i', str(chemin), '-vn',
                              '-af', 'ebur128=peak=true', '-f', 'null', '-'])
    resume = analyse.stderr.decode('utf-8', 'replace').rsplit('Summary:', 1)[-1]

    def mesure(motif):
        match = re.search(motif, resume)
        nombre = float(match[1]) if match else None
        return nombre if nombre is not None and math.isfinite(nombre) else None

    return dict(lufs=mesure(r'\bI:\s+(-?\d+(?:\.\d+)?)\s+LUFS'),
                pic_dbtp=mesure(r'\bPeak:\s+(-?\d+(?:\.\d+)?|-inf)\s+dBFS'))


def controle_eclairs(coupes):
    fenetre = deque()
    retenus, exces = [], []
    for coupe in coupes:
        if coupe['type'] != 'eclair':
            continue
        i = coupe['image']
        while fenetre and i - fenetre[0] >= CADENCE:
            fenetre.popleft()
        if len(fenetre) < 3:
            fenetre.append(i)
            retenus.append(i)
        else:
            exces.append(i)
    return retenus, exces


VIGNETTE = (90, 160)
COLONNES = 8


def lire_controle(flux, positions, total, entree, sortie, duree, *, repli):
    pas = round(1.5 * CADENCE)
    positions = set(range(0, total, pas)) | set(positions)
    police_planche = police('Inter', 12, repli=repli)
    colonnes = min(COLONNES, len(positions))
    largeur, hauteur = VIGNETTE
    cellule = (largeur + 10, hauteur + 28)
    planche = Image.new('RGB', (colonnes * cellule[0], math.ceil(len(positions) / colonnes) * cellule[1]),
                        '#17181d')
    dessin = ImageDraw.Draw(planche)
    noires = []
    taille = largeur * hauteur * 3
    i = j = 0
    while donnees := flux.read(taille):
        if len(donnees) != taille:
            raise ErreurClip('Image incomplète lors du contrôle du MP4.', 1)
        t = i / CADENCE
        if entree <= t <= duree - sortie:
            rgb = np.frombuffer(donnees, np.uint8).reshape(-1, 3)
            if np.count_nonzero(rgb.max(axis=1) <= 16) >= 0.99 * len(rgb):
                noires.append(i)
        if i in positions:
            colonne, ligne = j % colonnes, j // colonnes
            x, y = colonne * cellule[0] + 5, ligne * cellule[1] + 5
            image = Image.frombytes('RGB', VIGNETTE, donnees)
            planche.paste(image, (x, y))
            mm, ss = divmod(t, 60)
            dessin.text((x + largeur / 2, y + hauteur + 4), f'{int(mm):02d}:{ss:06.3f}',
                        font=police_planche, fill='white', anchor='mt')
            j += 1
        i += 1
    return planche, i, noires


def verifier(chemin, taille, total, duree, nombre, noires, coupes, eclairs, exces, manquants, figes):
    meta = sonder(chemin)
    video = next((f for f in meta['streams'] if f['codec_type'] == 'video'), {})
    audio = next((f for f in meta['streams'] if f['codec_type'] == 'audio'), {})
    dimensions = [video.get('width'), video.get('height')]
    cadence = float(Fraction(video.get('avg_frame_rate', '0/1')))
    duree_mp4 = float(meta['format']['duration'])
    erreurs = []
    for valide, message in (
        (dimensions == list(taille), 'Dimensions inattendues.'),
        (cadence == CADENCE, 'Cadence inattendue.'),
        (nombre == total, 'Nombre d’images inattendu.'),
        (abs(duree_mp4 - duree) <= 1 / CADENCE, 'Durée hors tolérance.'),
        (bool(audio), 'Piste audio absente.'),
        (not noires, 'Images noires hors fondus.'),
        (all(c['ecart_grille_ms'] is not None and abs(c['ecart_grille_ms']) <= 1000 / CADENCE
             for c in coupes), 'Coupe hors grille.'),
        (not exces, 'Plus de trois éclairs sur une seconde.'),
        (not manquants, 'Plans sans vidéo.'),
        (not any(f['retard_source'] > 3 for f in figes.values()), 'Source trop courte pour un plan.'),
    ):
        if not valide:
            erreurs.append(message)
    return dict(dimensions=dimensions, cadence=cadence, images=nombre, images_attendues=total,
                duree_s=duree_mp4, duree_morceau_s=duree, audio=bool(audio),
                niveau_sonore=niveau_sonore(chemin) if audio else None, coupes=coupes,
                images_noires=noires, eclairs=eclairs, eclairs_excedentaires=exces,
                plans_sans_video=manquants, images_figees=figes,
                erreurs=erreurs, valide=not erreurs)
