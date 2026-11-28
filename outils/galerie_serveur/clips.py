"""Inventaire en lecture seule des projets de clips pour la galerie."""
from __future__ import annotations

import hmac
import json
import math
import os
import re
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from outils.clip.projet import DEPENDANCES

from .serveur import Media, dossier_sur, est_lien


NOM_CLIP = re.compile(r'[a-z0-9][a-z0-9_-]{0,59}')
DOSSIER_ETAPE = re.compile(r'(0[2-9]|1[0-3])_[a-z0-9_-]+')
ETAPES = tuple(DEPENDANCES)
LIMITE_TEXTE = 1024 * 1024
FORMATS = {
    '.png': ('image', 'image/png'), '.jpg': ('image', 'image/jpeg'),
    '.jpeg': ('image', 'image/jpeg'), '.webp': ('image', 'image/webp'),
    '.mp4': ('video', 'video/mp4'), '.webm': ('video', 'video/webm'),
    '.wav': ('audio', 'audio/wav'), '.mp3': ('audio', 'audio/mpeg'),
    '.md': ('texte', 'text/plain; charset=utf-8'), '.json': ('json', 'application/json'),
}


def objet(valeur):
    return valeur if isinstance(valeur, dict) else {}


def nombre(valeur):
    return type(valeur) in (int, float) and 0 <= valeur <= 10**15


def reel_json(texte):
    valeur = float(texte)
    if not math.isfinite(valeur):
        raise ValueError
    return valeur


def date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


class FichierClip(Media):
    def ouvrir_descripteur(self, sans_ecriture: bool) -> int:
        if os.name != 'nt':
            return super().ouvrir_descripteur(sans_ecriture)
        import _winapi
        import msvcrt

        partage = 7  # FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE
        ouvrir_lien = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
        handle = _winapi.CreateFile(str(self.chemin), _winapi.GENERIC_READ, partage,
                                   0, _winapi.OPEN_EXISTING, ouvrir_lien, 0)
        try:
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except OSError:
            _winapi.CloseHandle(handle)
            raise

    def meme_version(self, info):
        return info.st_nlink <= 1 and super().meme_version(info)

    def description(self):
        extension = self.chemin.suffix.lower()
        return {
            'id': self.identifiant, 'nom': self.chemin.name,
            'relatif': self.chemin.relative_to(self.racine).as_posix(),
            'type': FORMATS[extension][0], 'taille': self.info.st_size,
            'date': date(self.info.st_mtime),
            'version': f'{self.info.st_mtime_ns:x}-{self.info.st_ino:x}-{self.info.st_size:x}',
        }

    def lire_json(self):
        try:
            with self.ouvrir() as fichier:
                contenu = fichier.read(LIMITE_TEXTE + 1)
            if len(contenu) <= LIMITE_TEXTE:
                return objet(json.loads(contenu.decode('utf-8-sig'), parse_float=reel_json,
                                        parse_constant=reel_json))
        except (OSError, ValueError, RecursionError):
            pass
        return {}


class LectureClip:
    """Libère le descripteur avant d'envoyer le bloc au client."""

    def __init__(self, media):
        self.media = media
        self.position = 0
        self.tampon = b''

    def seek(self, position):
        self.position = position
        self.tampon = b''

    def read(self, taille):
        if not self.tampon:
            try:
                with self.media.ouvrir() as fichier:
                    fichier.seek(self.position)
                    limite = min(1024 * 1024, self.media.info.st_size - self.position)
                    self.tampon = fichier.read(limite)
            except OSError:
                return b''
        bloc, self.tampon = self.tampon[:taille], self.tampon[taille:]
        self.position += len(bloc)
        return bloc


class InventaireClips:
    def __init__(self, racine, cle: bytes):
        self.racine = Path(os.path.abspath(racine)) if racine is not None else None
        self.cle = cle
        self.verrou = threading.Lock()
        self.expiration = 0.0
        self.fichiers = {}

    def projets(self):
        try:
            if self.racine is not None and dossier_sur(self.racine):
                for dossier in self.racine.iterdir():
                    if NOM_CLIP.fullmatch(dossier.name):
                        try:
                            if dossier_sur(dossier):
                                yield dossier
                        except OSError:
                            continue
        except OSError:
            return

    def relever(self, dossier, chemin):
        mime = FORMATS.get(chemin.suffix.lower())
        if mime is None:
            return None
        try:
            info = chemin.lstat()
        except OSError:
            return None
        if (est_lien(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1
                or (mime[0] in ('texte', 'json') and info.st_size > LIMITE_TEXTE)):
            return None
        identifiant = hmac.digest(self.cle, b'clip\0' + os.fsencode(chemin), 'sha256').hex()
        return FichierClip(identifiant, dossier, chemin, mime[1], None, info)

    def inventaire_projet(self, dossier):
        a_visiter = [dossier]
        while a_visiter:
            courant = a_visiter.pop()
            try:
                if not dossier_sur(courant):
                    continue
                for chemin in courant.iterdir():
                    if courant == dossier and not DOSSIER_ETAPE.fullmatch(chemin.name):
                        continue
                    try:
                        info = chemin.lstat()
                    except OSError:
                        continue
                    if est_lien(info):
                        continue
                    if stat.S_ISDIR(info.st_mode) and not chemin.name.startswith('.'):
                        a_visiter.append(chemin)
                    elif courant != dossier and (media := self.relever(dossier, chemin)):
                        yield media
            except OSError:
                continue

    def fichier(self, identifiant):
        with self.verrou:
            if time.monotonic() >= self.expiration:
                self.fichiers = {media.identifiant: media for dossier in self.projets()
                                 for media in self.inventaire_projet(dossier)}
                self.expiration = time.monotonic() + 2
            media = self.fichiers.get(identifiant)
        try:
            if media and dossier_sur(media.chemin.parent):
                return self.relever(media.racine, media.chemin)
        except OSError:
            pass
        return None

    def etat(self, dossier):
        fichier = self.relever(dossier, dossier / 'projet.json')
        donnees = fichier.lire_json() if fichier else {}
        reglages = objet(donnees.get('reglages'))
        resume = {'nom': dossier.name, 'titre': reglages.get('titre'),
                  'date': date(fichier.info.st_mtime if fichier else dossier.lstat().st_mtime)}
        if not isinstance(resume['titre'], str) or not resume['titre'].strip():
            resume['titre'] = dossier.name
        return resume, donnees

    def lister(self):
        projets = []
        for dossier in self.projets():
            try:
                projets.append(self.etat(dossier)[0])
            except OSError:
                continue
        return sorted(projets, key=lambda projet: (projet['date'], projet['nom']), reverse=True)

    def detail(self, nom):
        if self.racine is None or not NOM_CLIP.fullmatch(nom):
            return None
        dossier = self.racine / nom
        try:
            if not dossier_sur(dossier) or dossier.name not in os.listdir(self.racine):
                return None
            resume, donnees = self.etat(dossier)
        except OSError:
            return None

        etapes = objet(donnees.get('etapes'))
        groupes = {nom: [] for nom in DEPENDANCES}
        fichiers = {}
        for media in sorted(self.inventaire_projet(dossier), key=lambda media: media.chemin):
            description = media.description()
            relatif = description['relatif']
            fichiers[relatif] = media
            etape = ETAPES[int(relatif[:2]) - 1]
            groupes[etape].append(description)
        with self.verrou:
            self.fichiers.update((media.identifiant, media) for media in fichiers.values())

        def lire(relatif):
            return fichiers[relatif].lire_json() if relatif in fichiers else {}

        def selection(champ, cles):
            valeurs = objet(donnees.get(champ))
            return {cle: valeurs[cle] for cle in cles if cle in valeurs
                    and (isinstance(valeurs[cle], str) or nombre(valeurs[cle]))}

        age = max(0, int(time.time() - datetime.fromisoformat(resume['date']).timestamp()))
        demandes = [{'cle': cle, 'identifiant_present': bool(fiche.get('id')), 'age_s': age}
                    for cle, fiche in objet(donnees.get('demandes')).items() if isinstance(fiche, dict)]
        durees = {cle: [valeur for valeur in objet(fiche).values() if nombre(valeur)]
                  for cle, fiche in objet(donnees.get('durees')).items()}
        exports = [f for f in groupes['export'] if f['relatif'].count('/') == 1
                   and f['nom'].lower().endswith('.mp4')]
        return dict(resume, etat_disponible=bool(donnees),
                    reglages=selection('reglages', ('titre', 'theme', 'duree_s', 'format', 'mode', 'graine')),
                    choix=selection('choix', ('style', 'musique')),
                    etapes={cle: {'etat': etat if etat in ('a_faire', 'fait', 'perime') else 'a_faire',
                                   'dependances': parents}
                            for cle, parents in DEPENDANCES.items()
                            for etat in [objet(etapes.get(cle)).get('etat')]},
                    demandes=demandes, durees=durees, fichiers=groupes,
                    style=lire('03_style/style.json'), analyse=lire('05_analyse/analyse.json'),
                    plans=lire('06_plans/plans.json') or lire('06_plans/proposition.json'),
                    prompts=lire('07_prompts/prompts.json'),
                    final=max(exports, key=lambda f: f['date'], default=None))
