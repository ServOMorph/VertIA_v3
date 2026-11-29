"""Consultation des avatars et présentation de leurs créations."""
from __future__ import annotations

import hmac
import os
import re
import stat
import threading
import time
from pathlib import Path

from outils.avatar import composition, questionnaire
from outils.avatar.creations import DOSSIER, MESSAGES, Creations
from outils.avatar.projet import (GENERATION, NOM_AVATAR, REPONSES, decoder, generation_vide,
                                  verifier_generation, verifier_reponses)

from .clips import FichierClip, LectureClip, date
from .serveur import dossier_sur, est_lien


LIMITE_ETAT = 8 * 1024 * 1024
DOSSIERS_IMAGES = ('esquisses', 'vues')
ERREURS_ETAT = (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
                RecursionError, questionnaire.ErreurAvatar)


class InventaireAvatars:
    def __init__(self, racine, cle: bytes):
        self.racine = Path(os.path.abspath(racine)) if racine is not None else None
        self.cle = cle
        self.verrou = threading.Lock()
        self.expiration = 0.0
        self.fichiers = {}
        self.creations = Creations(self)

    def relever(self, dossier, chemin, mime='image/png'):
        try:
            info = chemin.lstat()
        except OSError:
            return None
        if est_lien(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            return None
        identifiant = hmac.digest(self.cle, b'avatar\0' + os.fsencode(chemin), 'sha256').hex()
        return FichierClip(identifiant, dossier, chemin, mime, None, info)

    def dossiers(self):
        try:
            if self.racine is None or not dossier_sur(self.racine):
                return
            dossiers = list(self.racine.iterdir())
        except OSError:
            return
        for dossier in dossiers:
            try:
                if NOM_AVATAR.fullmatch(dossier.name) and dossier_sur(dossier):
                    yield dossier
            except OSError:
                continue

    def projets(self):
        for dossier in self.dossiers():
            if reponses := self.relever(dossier, dossier / REPONSES):
                yield dossier, reponses

    def lire_creations(self, dossier):
        try:
            return self.creations.lire(dossier)
        except ERREURS_ETAT:
            return []

    def images(self, dossier, creations=None):
        for nom in DOSSIERS_IMAGES:
            try:
                if not dossier_sur(dossier / nom):
                    continue
                chemins = list((dossier / nom).iterdir())
            except OSError:
                continue
            for chemin in chemins:
                if chemin.suffix == '.png' and (media := self.relever(dossier, chemin)):
                    yield media
        if creations is None:
            creations = self.lire_creations(dossier)
        for creation in creations:
            if creation['statut'] == 'livree' and creation.get('fichier'):
                media = self.relever(dossier, dossier / DOSSIER / creation['fichier'])
                if media:
                    yield media

    def fichier(self, identifiant):
        with self.verrou:
            if time.monotonic() >= self.expiration:
                self.fichiers = {media.identifiant: media for dossier, _ in self.projets()
                                 for media in self.images(dossier)}
                self.expiration = time.monotonic() + 2
            media = self.fichiers.get(identifiant)
        try:
            if media and dossier_sur(media.chemin.parent):
                return self.relever(media.racine, media.chemin)
        except OSError:
            pass
        return None

    @staticmethod
    def resume(dossier, reponses):
        dates = [reponses.info.st_mtime]
        try:
            dates.append((dossier / GENERATION).lstat().st_mtime)
        except OSError:
            pass
        return dict(nom=dossier.name, date=date(max(dates)))

    def lister(self):
        projets = []
        for dossier, reponses in self.projets():
            try:
                projets.append(self.resume(dossier, reponses))
            except (OSError, ValueError, OverflowError):
                continue
        return sorted(projets, key=lambda projet: (projet['date'], projet['nom']), reverse=True)

    def lire(self, dossier, nom, verification, defaut=None):
        if defaut is not None and not os.path.lexists(dossier / nom):
            return defaut()
        media = self.relever(dossier, dossier / nom, 'application/json')
        if media is None:
            raise ValueError
        with media.ouvrir() as fichier:
            contenu = fichier.read(LIMITE_ETAT + 1)
        if len(contenu) > LIMITE_ETAT:
            raise ValueError
        return decoder(contenu.decode('utf-8-sig'), verification)

    def detail(self, nom):
        if self.racine is None or not NOM_AVATAR.fullmatch(nom):
            return None
        trouve = next((couple for couple in self.projets() if couple[0].name == nom), None)
        if trouve is None:
            return None
        dossier, fiche_reponses = trouve
        creations = self.lire_creations(dossier)
        medias = {media.chemin.relative_to(dossier).as_posix(): media
                  for media in self.images(dossier, creations)}
        with self.verrou:
            self.fichiers.update((media.identifiant, media) for media in medias.values())
        liste = self.decrire_creations(creations, medias)
        vide = dict(etat_disponible=False, progression=dict(repondues=0, total=0), portrait=[],
                    esquisses=[], vues={}, planche=None, en_cours=0)
        try:
            resume = self.resume(dossier, fiche_reponses)
            reponses = self.lire(dossier, REPONSES, verifier_reponses)
            images = self.lire(dossier, GENERATION, verifier_generation, generation_vide)
            return dict(resume, creations=liste, **self.composer(reponses, images, medias))
        except ERREURS_ETAT:
            return dict(nom=nom, date=None, creations=liste, **vide)

    @staticmethod
    def decrire_creations(creations, medias):
        resultat = []
        for creation in reversed(creations):
            media = medias.get(f"{DOSSIER}/{creation.get('fichier')}")
            statut = creation['statut']
            message = MESSAGES.get(creation.get('erreur'))
            if statut == 'livree' and media is None:
                statut, message = 'echec', 'Le fichier de cette création est introuvable.'
            resultat.append(dict(numero=creation['numero'], date=date(creation['date']),
                                 statut=statut, message=message,
                                 fichier=media.description() if media else None))
        return resultat

    @staticmethod
    def composer(reponses, images, medias):
        def decrire(relatif):
            media = medias.get(relatif) if isinstance(relatif, str) else None
            return media.description() if media else None

        esquisses = []
        for fiche in images['esquisses']:
            fichier = decrire(fiche.get('fichier'))
            if fichier:
                esquisses.append(dict(
                    id=fiche['id'], choisie=fiche['id'] == images['choix'],
                    a_jour=composition.esquisse_a_jour(reponses, fiche), fichier=fichier))
        vues = {}
        for vue in composition.VUES:
            fiche = images['vues'].get(vue)
            fichier = decrire(fiche['fichier']) if fiche else None
            vues[vue] = dict(
                nom=composition.NOMS_VUES[vue], fichier=fichier,
                etat=composition.etat_vue(reponses, images, vue) if fichier else 'absente',
                en_cours=f'vue.{vue}' in images['demandes'],
                retouchee=bool(fichier and fiche.get('retouche')))
        planche = images.get('planche')
        a_jour = (isinstance(planche, dict)
                  and planche.get('sources') == {vue: f['sha256'] for vue, f in images['vues'].items()})
        return dict(
            etat_disponible=True, progression=questionnaire.progression(reponses),
            portrait=questionnaire.portrait(reponses), esquisses=esquisses, vues=vues,
            planche=decrire(planche.get('fichier')) if a_jour else None,
            en_cours=len(images['demandes']))


def servir(requete, chemin):
    avatars = requete.server.avatars
    if chemin == '/api/avatars':
        requete.repondre_json(200, avatars.lister())
        return
    if chemin.startswith('/api/avatars/'):
        avatar = avatars.detail(chemin.removeprefix('/api/avatars/'))
        if avatar is None:
            requete.repondre(404)
        else:
            requete.repondre_json(200, avatar)
        return
    identifiant = re.fullmatch(r'/avatar-fichier/([0-9a-f]{64})', chemin)
    media = avatars.fichier(identifiant[1]) if identifiant else None
    if media is None:
        requete.repondre(404)
        return
    try:
        with media.ouvrir():
            pass
    except OSError:
        requete.repondre(404)
        return
    requete.diffuser(media, LectureClip(media))
