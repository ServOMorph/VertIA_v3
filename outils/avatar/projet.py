"""État sur disque d'un avatar : réponses et générations, verrouillées séparément."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re

from outils.clip.projet import ROOT, ecrire_json, verrouiller

from .composition import DECORS, METHODES, VUES
from .questionnaire import ErreurAvatar


NOM_AVATAR = re.compile(r'[a-z0-9][a-z0-9_-]{0,59}')
REPONSES = 'reponses.json'
GENERATION = 'generation.json'


def dossier_avatar(nom):
    if not NOM_AVATAR.fullmatch(nom):
        raise ErreurAvatar('Le nom doit contenir de 1 à 60 caractères parmi a-z, 0-9, _ et -.')
    if os.name == 'nt' and (nom in {'con', 'prn', 'aux', 'nul'} or re.fullmatch(r'(?:com|lpt)[1-9]', nom)):
        raise ErreurAvatar('Ce nom est réservé par Windows.')
    return Path(os.environ.get('VERTIA_AVATARS_DIR', ROOT / 'outputs' / 'avatar')) / nom


def exiger(condition):
    if not condition:
        raise ValueError


def chaine(valeur):
    return isinstance(valeur, str)


def verifier_question(question):
    exiger(all(chaine(question[cle]) for cle in ('id', 'rubrique', 'theme', 'texte', 'libre')))
    exiger(isinstance(question['choix'], list) and not {'si', 'sauf'} & question.keys())
    exiger(all(chaine(c[cle]) for c in question['choix'] for cle in ('id', 'texte', 'prompt')))


def verifier_reponses(donnees):
    exiger(donnees['version'] == 1 and type(donnees['graine']) is int)
    exiger(isinstance(donnees['reponses'], dict))
    for reponse in donnees['reponses'].values():
        exiger(isinstance(reponse, dict))
        exiger(all(chaine(reponse[cle]) for cle in ('choix', 'libre', 'anglais') if cle in reponse))
    exiger(isinstance(donnees['ajouts'], list) and isinstance(donnees['historique'], list))
    for question in donnees['ajouts']:
        verifier_question(question)
    return donnees


def verifier_generation(donnees):
    exiger(donnees['version'] == 1)
    exiger(all(isinstance(donnees[cle], dict) for cle in ('vues', 'demandes', 'tentatives', 'compteurs')))
    exiger(isinstance(donnees['esquisses'], list))
    exiger(all(chaine(e['id']) and chaine(e['base']) for e in donnees['esquisses']))
    exiger(donnees['choix'] is None or chaine(donnees['choix']))
    for vue, fiche in donnees['vues'].items():
        exiger(vue in VUES and fiche['methode'] in METHODES and fiche['decor'] in DECORS)
        exiger(all(chaine(fiche[cle]) for cle in ('fichier', 'sha256', 'base')))
    return donnees


def generation_vide():
    return dict(version=1, esquisses=[], choix=None, vues={}, planche=None, demandes={},
                tentatives={}, compteurs={})


def decoder(texte, verification):
    try:
        return verification(json.loads(texte))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ErreurAvatar('État de l’avatar illisible ou invalide.') from None


def lire(dossier, nom, verification, defaut=None):
    try:
        texte = (dossier / nom).read_text(encoding='utf-8-sig')
    except FileNotFoundError:
        if defaut is not None:
            return defaut()
        raise ErreurAvatar('Avatar introuvable : créez-le avec « creer ».') from None
    except (OSError, UnicodeError):
        raise ErreurAvatar('État de l’avatar illisible ou invalide.') from None
    return decoder(texte, verification)


@contextmanager
def verrou(dossier, nom):
    chemin = dossier / f'.verrou_{nom}'
    chemin.mkdir(exist_ok=True)
    with verrouiller(chemin):
        yield


def lire_reponses(nom):
    return lire(dossier_avatar(nom), REPONSES, verifier_reponses)


def lire_generation(nom):
    return lire(dossier_avatar(nom), GENERATION, verifier_generation, generation_vide)


def creer(nom, graine=0):
    if type(graine) is not int or not 0 <= graine <= 2**31 - 1:
        raise ErreurAvatar('La graine doit être un entier entre 0 et 2147483647.')
    dossier = dossier_avatar(nom)
    dossier.mkdir(parents=True, exist_ok=True)
    with verrou(dossier, 'reponses'):
        if (dossier / REPONSES).exists():
            raise ErreurAvatar('Cet avatar existe déjà.')
        ecrire_json(dossier / REPONSES, dict(version=1, nom=nom, graine=graine, reponses={},
                                             ajouts=[], historique=[]))


@contextmanager
def modifier_reponses(nom):
    """Enregistre les réponses seulement si le bloc se termine sans erreur."""
    dossier = dossier_avatar(nom)
    lire_reponses(nom)
    with verrou(dossier, 'reponses'):
        donnees = lire_reponses(nom)
        yield donnees
        ecrire_json(dossier / REPONSES, donnees)


class Generation:
    """État des images, compatible avec le client reprenable du portail."""

    def __init__(self, dossier, donnees):
        self.dossier = dossier
        self.donnees = donnees
        self.demandes = donnees['demandes']

    @classmethod
    @contextmanager
    def ouvrir(cls, nom):
        dossier = dossier_avatar(nom)
        lire_reponses(nom)
        with verrou(dossier, 'generation'):
            yield cls(dossier, lire_generation(nom))

    def sauver(self):
        ecrire_json(self.dossier / GENERATION, self.donnees)

    def chemin(self, relatif):
        chemin = self.dossier / relatif
        if Path(relatif).is_absolute() or not chemin.resolve().is_relative_to(self.dossier.resolve()):
            raise ErreurAvatar('Un fichier produit doit rester dans le dossier de l’avatar.')
        return chemin
