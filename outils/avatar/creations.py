"""Réservation, suivi et livraison des créations de la galerie."""

from hashlib import file_digest
from pathlib import Path
import re
import secrets
from subprocess import TimeoutExpired
from threading import Lock, Thread
import time

from PIL import Image

from outils.clip.portail import ECHECS, ID_DEMANDE, Portail, preparer_inbox
from outils.clip.projet import ErreurClip, ecrire_json, empreinte
from outils.galerie_serveur.serveur import dossier_sur

from .generation import CAPACITE, sauver_png
from .projet import GENERATION, NOM_AVATAR, REPONSES, generation_vide, verifier_generation
from .questionnaire import verifier_texte


DOSSIER = 'creations'
ETAT = f'{DOSSIER}/etat.json'
DELAI = 3600
LIMITE = 20
FENETRE = 24 * 3600
NEGATIF = 'nudity, sexual or suggestive content, see-through clothes, child, teenager, text, watermark'
MESSAGES = {
    'interrompue': 'La galerie a redémarré avant de recevoir le numéro de la demande.',
    'reference': 'La vue de face a changé avant l’envoi. Actualisez la page puis réessayez.',
    'soumission': 'Le portail n’a pas confirmé l’envoi de la demande.',
    'generation': 'Le portail n’a pas pu générer l’image.',
    'livraison': 'Le portail a terminé, mais la galerie n’a pas pu récupérer l’image.',
    'retour': 'Le portail n’a pas confirmé la réception de l’image.',
    'suivi': 'Le portail tarde à répondre. La galerie continue de vérifier la demande.',
}


class ErreurCreation(Exception):
    def __init__(self, statut, message):
        super().__init__(message)
        self.statut = statut


def composer(consigne):
    if isinstance(consigne, str) and len(consigne) > 300:
        raise ErreurCreation(400, 'Le texte dépasse 300 caractères.')
    try:
        scene = verifier_texte(consigne, limite=300, citer=False)
    except ErreurClip as erreur:
        raise ErreurCreation(400, str(erreur)) from None
    return (
        'Create a photorealistic photograph of the exact same fictional adult woman as in <image1>. '
        'Preserve her face, hair, skin tone and body proportions. '
        f'Requested scene: {scene}. '
        'Use tasteful, non-suggestive presentation and fully clothed, opaque attire '
        'or an opaque swimsuit if the scene calls for swimwear. Exactly one person, no text, no watermark.'
    )


def nom_image(numero):
    return f'creation_{numero:04d}.png'


def verifier_etat(lignes):
    if not isinstance(lignes, list):
        raise ValueError
    for numero, ligne in enumerate(lignes, 1):
        if (not isinstance(ligne, dict) or type(ligne.get('numero')) is not int
                or ligne['numero'] != numero
                or ligne.get('statut') not in ('en_cours', 'livree', 'echec')
                or type(ligne.get('date')) not in (int, float)
                or not 0 <= ligne['date'] <= 253402300799
                or (ligne.get('id') is not None
                    and (not isinstance(ligne['id'], str) or not re.fullmatch(ID_DEMANDE, ligne['id'])))
                or ligne.get('fichier') not in (None, nom_image(numero))
                or ligne.get('erreur') not in (None, *MESSAGES)):
            raise ValueError
    return lignes


class Suivi:
    """Adapte les métadonnées de soumission de Portail à l’état des créations."""

    def __init__(self, dossier, lignes, ligne):
        self.dossier = dossier
        self.lignes = lignes
        self.ligne = ligne
        self.demandes = {ligne['numero']: {'id': ligne.get('id'),
                                          'empreinte': ligne.get('empreinte')}}

    def sauver(self):
        if demande := self.demandes.get(self.ligne['numero']):
            self.ligne.update(id=demande['id'], empreinte=demande['empreinte'])
        if not dossier_sur(self.dossier / DOSSIER):
            raise OSError
        ecrire_json(self.dossier / ETAT, self.lignes)

    def terminer(self, statut, *, erreur=None, fichier=None):
        self.ligne.update(statut=statut, erreur=erreur, fichier=fichier)
        self.sauver()


class Creations:
    def __init__(self, avatars, *, portail=None):
        self.avatars = avatars
        self.portail = portail if portail is not None else Portail(delai=DELAI)
        self.verrou = Lock()
        self.fil = None

    def lire(self, dossier):
        try:
            if not dossier_sur(dossier / DOSSIER):
                raise ValueError
        except FileNotFoundError:
            return []
        return self.avatars.lire(dossier, ETAT, verifier_etat, list)

    def reference(self, dossier):
        try:
            vues = self.avatars.lire(dossier, GENERATION, verifier_generation, generation_vide)['vues']
            face = vues['face']
            if not re.fullmatch(r'vues/[a-zA-Z0-9_-]+\.png', face['fichier']):
                raise ValueError
            media = self.avatars.relever(dossier, dossier / face['fichier'])
            if media is None:
                raise ValueError
            with media.ouvrir() as fichier:
                digest = file_digest(fichier, 'sha256').hexdigest()
            if digest != face['sha256']:
                raise ValueError
        except (OSError, ValueError, KeyError, ErreurClip):
            raise ErreurCreation(409, 'La vue de face est absente ou a été modifiée.') from None
        return media, digest

    def demarrer(self, suivi, prompt=None, reference=None):
        self.fil = Thread(target=self.executer, args=(suivi, prompt, reference), daemon=True)
        self.fil.start()

    def historique(self):
        return {dossier: self.lire(dossier) for dossier in self.avatars.dossiers()}

    def reprendre_en_cours(self, historique):
        actif = None
        for dossier, lignes in historique.items():
            for ligne in lignes:
                if ligne['statut'] != 'en_cours':
                    continue
                suivi = Suivi(dossier, lignes, ligne)
                if ligne.get('id'):
                    if actif is None:
                        actif = suivi
                else:
                    suivi.terminer('echec', erreur='interrompue')
        if actif is None:
            return False
        self.demarrer(actif)
        return True

    def reprendre(self):
        with self.verrou:
            try:
                self.reprendre_en_cours(self.historique())
            except (OSError, ValueError, ErreurClip):
                pass

    def demander(self, nom, consigne):
        prompt = composer(consigne)
        with self.verrou:
            if self.avatars.racine is None or not NOM_AVATAR.fullmatch(nom):
                raise ErreurCreation(404, 'Cet avatar est introuvable.')
            dossier = self.avatars.racine / nom
            try:
                existe = dossier_sur(dossier) and self.avatars.relever(dossier, dossier / REPONSES)
            except FileNotFoundError:
                existe = False
            if not existe:
                raise ErreurCreation(404, 'Cet avatar est introuvable.')
            if self.fil is not None and self.fil.is_alive():
                raise ErreurCreation(409, 'Une création est déjà en cours.')
            historique = self.historique()
            if dossier not in historique:
                raise ErreurCreation(404, 'Cet avatar est introuvable.')
            if self.reprendre_en_cours(historique):
                raise ErreurCreation(409, 'Une création est déjà en cours.')
            maintenant = time.time()
            if sum(ligne['date'] > maintenant - FENETRE
                   for lignes in historique.values() for ligne in lignes) >= LIMITE:
                raise ErreurCreation(429, 'La limite de 20 demandes sur 24 heures est atteinte.')
            reference = self.reference(dossier)
            (dossier / DOSSIER).mkdir(exist_ok=True)
            lignes = historique[dossier]
            ligne = dict(numero=len(lignes) + 1, statut='en_cours', date=maintenant,
                         id=None, fichier=None, erreur=None)
            lignes.append(ligne)
            suivi = Suivi(dossier, lignes, ligne)
            suivi.sauver()
            try:
                self.demarrer(suivi, prompt, reference)
            except RuntimeError:
                suivi.terminer('echec', erreur='soumission')
                raise ErreurCreation(503, MESSAGES['soumission']) from None
        return {'numero': ligne['numero'], 'statut': 'en_cours'}

    def soumettre(self, suivi, prompt, reference):
        media, digest = reference
        try:
            with media.ouvrir():
                nom = preparer_inbox(media.chemin)
                media.verifier()
            if nom != f'clip_{digest[:12]}.png':
                raise ValueError
        except (OSError, ValueError, ErreurClip):
            suivi.terminer('echec', erreur='reference')
            return
        params = dict(mode='edit', references=[nom], prompt=prompt, negatif=NEGATIF,
                      seed=secrets.randbelow(2**53))
        numero = suivi.ligne['numero']
        try:
            self.portail.soumettre(suivi, numero, empreinte([CAPACITE, params]), CAPACITE,
                                  params, nom_image(numero), 1, DELAI)
        except (ErreurClip, OSError):
            if suivi.ligne.get('id') is None:
                suivi.terminer('echec', erreur='soumission')

    def attendre(self, suivi, identifiant):
        limite = time.monotonic() + DELAI
        while True:
            if (restant := limite - time.monotonic()) <= 0:
                # Le délai ne garantit pas que le portail ait arrêté le travail.
                if suivi.ligne.get('erreur') != 'suivi':
                    suivi.ligne['erreur'] = 'suivi'
                    try:
                        suivi.sauver()
                    except OSError:
                        suivi.ligne['erreur'] = None
                limite = time.monotonic() + DELAI
                continue
            pause = self.portail.intervalle
            try:
                resultat = self.portail.appeler(['etat', identifiant], min(30, restant))
            except (ErreurClip, TimeoutExpired):
                pause *= 15
            else:
                code = resultat.returncode
                if code == 0:
                    return [Path(ligne) for ligne in resultat.stdout.splitlines() if ligne.strip()]
                if code == 1:
                    if ('Demande annulée.' in resultat.stderr or
                            'Demande introuvable.' in resultat.stderr):
                        raise ErreurClip(MESSAGES['generation'], code)
                elif code in ECHECS or code in (8, 10):
                    raise ErreurClip(MESSAGES['generation'], code)
                if code != 2:
                    pause *= 15
            time.sleep(min(pause, max(0, limite - time.monotonic())))

    def confirmer(self, identifiant):
        try:
            resultat = self.portail.appeler(['retour', identifiant, 'valide', '--timeout', '30'], 30)
            if resultat.returncode == 0:
                return True
        except (ErreurClip, TimeoutExpired):
            pass
        try:
            etat = self.portail.appeler(['etat', identifiant], 30)
        except (ErreurClip, TimeoutExpired):
            return False
        return etat.returncode == 0 and 'valide' in etat.stderr.splitlines()

    def livrer(self, suivi, sources, identifiant):
        source = next((chemin for chemin in sources if chemin.suffix.lower() == '.png'), None)
        if source is None or not source.is_absolute() or not source.is_file():
            raise ValueError
        nom = nom_image(suivi.ligne['numero'])
        dossier = suivi.dossier / DOSSIER
        if not dossier_sur(dossier):
            raise OSError
        try:
            with Image.open(source, formats=['PNG']) as image:
                image.load()
                transparence = image.info.get('transparency')
                image.info.clear()
                if transparence is not None:
                    image.info['transparency'] = transparence
                sauver_png(image, dossier / nom)
        except (SyntaxError, Image.DecompressionBombError):
            raise ValueError from None
        if self.confirmer(identifiant):
            suivi.terminer('livree', fichier=nom)
        else:
            suivi.terminer('echec', erreur='retour')

    def executer(self, suivi, prompt, reference):
        erreur = 'soumission'
        try:
            if prompt is not None:
                self.soumettre(suivi, prompt, reference)
            if identifiant := suivi.ligne.get('id'):
                erreur = 'generation'
                sources = self.attendre(suivi, identifiant)
                erreur = 'livraison'
                self.livrer(suivi, sources, identifiant)
        except (OSError, ValueError, ErreurClip, TimeoutExpired):
            try:
                suivi.terminer('echec', erreur=erreur)
            except OSError:
                pass
