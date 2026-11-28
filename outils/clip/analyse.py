"""Analyse rythmique et structurelle du morceau retenu."""

import math

from .etapes import sauver_png
from .musique import MUSIQUE
from .projet import ErreurClip, ecrire_json


ANALYSE = '05_analyse/analyse.json'
GRAPHIQUE = '05_analyse/analyse.png'
PAS = 0.1


def lisser(valeurs, np):
    return np.convolve(np.pad(valeurs, 1, mode='edge'), [0.25, 0.5, 0.25], mode='valid')


def calculer_energie(audio, sr, np):
    nombre = (len(audio) * 10 + sr - 1) // sr
    bornes = (np.arange(nombre, dtype=np.int64) * sr + 9) // 10
    tailles = np.diff(np.r_[bornes, len(audio)])
    non_vides = tailles > 0
    puissance = np.mean(audio ** 2, axis=1)
    rms = np.zeros(nombre)
    rms[non_vides] = np.sqrt(np.add.reduceat(puissance, bornes[non_vides]) / tailles[non_vides])
    energie = lisser(rms, np)
    maximum = energie.max()
    return energie / maximum if maximum > 0 else energie


def analyser_rythme(spectre, sr, saut, taille, duree, librosa, np):
    decibels = librosa.power_to_db(spectre, ref=np.max)
    # Le silence initial rend détectable une attaque dès le premier échantillon.
    avance = math.ceil((taille / 2 + 0.1 * sr) / saut)
    decibels = np.pad(decibels, ((0, 0), (avance, 0)), constant_values=-80)
    flux = librosa.onset.onset_strength(S=decibels, sr=sr, hop_length=saut, n_fft=taille)
    if not flux.size or flux.max() <= 0:
        return 0, 'attaques', [], []
    indices = librosa.onset.onset_detect(onset_envelope=flux, sr=sr, hop_length=saut)
    indices = indices[(indices - avance) * saut / sr < duree]
    forces = flux / flux.max()
    forts = indices[forces[indices] >= 0.25]

    def reperes(trames):
        return [dict(t=round(max(0.0, float((i - avance) * saut / sr)), 3), force=round(float(forces[i]), 3))
                for i in trames]

    def periode_reguliere(trames):
        if len(trames) < 4:
            return None
        intervalles = np.diff(trames)
        periode = np.median(intervalles)
        if (30 <= 60 * sr / (saut * periode) <= 300
                and np.mean(np.abs(intervalles - periode) <= 0.15 * periode) >= 0.8):
            return float(periode)
        return None

    attaques = reperes(indices)
    periode = periode_reguliere(forts)
    if periode is not None:
        return round(60 * sr / (saut * periode), 3), 'temps', reperes(forts), attaques
    if len(forts) >= 4:
        _, grille = librosa.beat.beat_track(onset_envelope=flux, sr=sr, hop_length=saut, trim=False)
        grille = grille[(grille - avance) * saut / sr < duree]
        periode = periode_reguliere(grille)
        if periode is not None:
            distances = np.abs(grille[:, None] - indices)
            proches = distances.argmin(axis=1)
            alignes = distances.min(axis=1) <= min(0.15 * periode, 0.06 * sr / saut)
            if alignes.sum() >= 4 and alignes.mean() >= 0.75:
                temps = np.unique(indices[proches[alignes]])
                return round(60 * sr / (saut * periode), 3), 'temps', reperes(temps), attaques
    return 0, 'attaques', reperes(forts), attaques


def contrastes(valeurs, fenetre, np):
    cumul = np.concatenate((np.zeros_like(valeurs[:1]), valeurs.cumsum(axis=0)))
    avant = cumul[fenetre:-fenetre] - cumul[:-2 * fenetre]
    apres = cumul[2 * fenetre:] - cumul[fenetre:-fenetre]
    return (apres - avant) / fenetre


def calculer_sections(energie, timbre, duree, np):
    minimum = round(3 / PAS)
    bornes = [0, len(energie)]
    if duree >= 6:
        fenetre = 10
        variations = np.abs(contrastes(energie, fenetre, np))
        ruptures = np.linalg.norm(contrastes(timbre, fenetre, np), axis=1)
        score = variations + 0.5 * ruptures
        for index in np.argsort(-score, kind='stable'):
            if score[index] < 0.22 or len(bornes) >= 9:
                break
            borne = int(index) + fenetre
            if duree - borne * PAS >= 3 and all(abs(borne - autre) >= minimum for autre in bornes):
                bornes.append(borne)
        bornes.sort()
    return [dict(debut=round(debut * PAS, 3),
                 fin=duree if fin == len(energie) else round(fin * PAS, 3),
                 energie=round(float(np.mean(energie[debut:fin])), 3))
            for debut, fin in zip(bornes, bornes[1:])]


def calculer_evenements(energie, np):
    fenetre = 3
    variation = contrastes(energie, fenetre, np)
    forces = np.abs(variation)
    evenements = []
    positions = []
    for index in np.argsort(-forces, kind='stable'):
        if forces[index] < 0.2:
            break
        position = int(index) + fenetre
        if all(abs(position - autre) >= round(1 / PAS) for autre in positions):
            positions.append(position)
            evenements.append(dict(t=round(position * PAS, 3),
                                   type='montee' if variation[index] > 0 else 'chute',
                                   force=round(float(forces[index]), 3)))
    return sorted(evenements, key=lambda evenement: evenement['t'])


def analyser_audio(chemin):
    import librosa
    import numpy as np
    import soundfile as sf

    try:
        audio, sr = sf.read(chemin, dtype='float32', always_2d=True)
    except (OSError, ValueError, sf.SoundFileError):
        raise ErreurClip('Le morceau choisi est illisible.') from None
    if not np.isfinite(audio).all():
        raise ErreurClip('Le morceau contient des échantillons audio invalides.')
    duree = len(audio) / sr
    energie = calculer_energie(audio, sr, np) if len(audio) else np.zeros(1)
    tempo, methode, temps, attaques = 0, 'attaques', [], []
    timbre = np.zeros((len(energie), 1))
    if duree >= 0.25 and sr >= 1000 and np.any(energie):
        mono = audio[:, np.argmax(np.einsum('ij,ij->j', audio, audio))]
        cible = min(sr, 22050)
        if cible != sr:
            mono = librosa.resample(mono, orig_sr=sr, target_sr=cible)
        taille = min(1024, 2 ** (len(mono).bit_length() - 1))
        saut = round(cible * 0.01)
        spectre = librosa.feature.melspectrogram(y=mono, sr=cible, n_fft=taille, hop_length=saut,
                                                n_mels=40)
        tempo, methode, temps, attaques = analyser_rythme(spectre, cible, saut, taille, duree, librosa, np)
        # Le spectre normalisé distingue un changement de timbre d’un changement de volume.
        trames = np.minimum(np.arange(spectre.shape[1]) * saut / (cible * PAS), len(energie) - 1)
        bandes = np.zeros((len(energie), spectre.shape[0]))
        np.add.at(bandes, trames.astype(int), spectre.T)
        total = bandes.sum(axis=1, keepdims=True)
        timbre = np.sqrt(bandes / np.maximum(total, np.finfo(float).tiny))
    return dict(version=1, duree_s=duree, tempo_bpm=tempo, methode=methode, temps=temps, attaques=attaques,
                energie=dict(pas_s=PAS, valeurs=energie.round(3).tolist()),
                sections=calculer_sections(energie, timbre, duree, np),
                evenements=calculer_evenements(energie, np))


def graphique(analyse):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new('RGB', (1600, 500), '#151725')
    dessin = ImageDraw.Draw(image)
    police = ImageFont.load_default(size=18)
    gauche, droite, haut, bas = 64, 1568, 75, 431
    duree = analyse['duree_s']

    def x(t):
        return gauche + round((droite - gauche) * min(t, duree) / (duree or 1))

    for index, section in enumerate(analyse['sections']):
        debut, fin = x(section['debut']), x(section['fin'])
        dessin.rectangle((debut, haut, fin, bas), fill=('#252c43', '#323451')[index % 2])
        if fin - debut >= 90:
            dessin.text((debut + 8, haut + 8), f'Section {index + 1}', font=police, fill='white')
    for temps in analyse['temps']:
        position = x(temps['t'])
        dessin.line((position, haut + 36, position, bas), fill='#636985')
    points = [(x(index * PAS), bas - round(valeur * (bas - haut - 48)))
              for index, valeur in enumerate(analyse['energie']['valeurs'])]
    dessin.line([*points, (droite, points[-1][1])], fill='#82dad2', width=3)
    for evenement in analyse['evenements']:
        position = x(evenement['t'])
        couleur = '#f9c36b' if evenement['type'] == 'montee' else '#f28aaa'
        dessin.line((position, haut + 36, position, bas), fill=couleur, width=2)
    pas = max(1, math.ceil(duree / 12))
    for seconde in range(0, math.floor(duree) + 1, pas):
        position = x(seconde)
        dessin.line((position, bas, position, bas + 8), fill='white')
        dessin.text((position, bas + 12), f'{seconde} s', font=police, fill='white', anchor='mt')
    legendes = [('Niveau RMS', '#82dad2'), ('Temps' if analyse['methode'] == 'temps' else 'Attaques', '#a9aec7'),
                ('Hausse', '#f9c36b'), ('Chute', '#f28aaa')]
    for index, (libelle, couleur) in enumerate(legendes):
        dessin.text((gauche + 145 * index, 28), libelle, font=police, fill=couleur)
    if analyse['tempo_bpm']:
        dessin.text((droite, 28), f'{analyse["tempo_bpm"]:.1f} BPM', font=police, fill='white', anchor='rt')
    return image


def analyser_musique(projet):
    projet.exiger_parents('analyse')
    resultats = analyser_audio(projet.chemin(MUSIQUE))
    destination = projet.chemin(ANALYSE)
    sauver_png(graphique(resultats), projet.chemin(GRAPHIQUE))
    ecrire_json(destination, resultats)
    projet.terminer('analyse', [ANALYSE, GRAPHIQUE])
    return destination
