"""État, verrou et empreintes d'un projet de clip."""

from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import NamedTemporaryFile
from time import sleep


ROOT = Path(__file__).resolve().parents[2]
DEPENDANCES = {
    'brief': (),
    'script': ('brief',),
    'style': ('script',),
    'musique': ('script',),
    'analyse': ('musique',),
    'plans': ('analyse', 'script'),
    'prompts': ('plans', 'style'),
    'images': ('prompts',),
    'videos': ('images',),
    'montage': ('videos', 'plans'),
    'effets': ('montage', 'analyse'),
    'titrage': ('brief',),
    'export': ('effets', 'titrage', 'montage'),
}


class ErreurClip(Exception):
    def __init__(self, message, code=10):
        super().__init__(message)
        self.code = code


def dossier_clip(nom):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,59}', nom):
        raise ErreurClip('Le nom du clip doit contenir de 1 à 60 caractères parmi a-z, 0-9, _ et -.')
    if os.name == 'nt' and (nom in {'con', 'prn', 'aux', 'nul'} or re.fullmatch(r'(?:com|lpt)[1-9]', nom)):
        raise ErreurClip('Ce nom de clip est réservé par Windows.')
    return Path(os.environ.get('VERTIA_CLIPS_DIR', ROOT / 'outputs' / 'clips')) / nom


def regler(titre, theme, duree_s, mode, graine, format='9:16'):
    if not all(isinstance(texte, str) and texte.strip() for texte in (titre, theme)):
        raise ErreurClip('Le titre et le thème doivent être renseignés.')
    if type(duree_s) is not int or not 10 <= duree_s <= 600:
        raise ErreurClip('La durée doit être un entier entre 10 et 600 secondes.')
    if mode not in ('auto', 'accompagne') or format != '9:16':
        raise ErreurClip('Le mode ou le format du clip est invalide.')
    if type(graine) is not int or not 0 <= graine <= 2**31 - 1:
        raise ErreurClip('La graine doit être un entier entre 0 et 2147483647.')
    return dict(titre=titre, theme=theme, duree_s=duree_s, format=format, mode=mode, graine=graine)


def empreinte(valeur):
    contenu = json.dumps(valeur, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False)
    return sha256(contenu.encode('ascii')).hexdigest()


def empreinte_fichier(chemin):
    with chemin.open('rb') as fichier:
        return file_digest(fichier, 'sha256').hexdigest()


@contextmanager
def ecriture_atomique(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporaire = None
    try:
        with NamedTemporaryFile(dir=destination.parent, suffix='.tmp', delete=False) as fichier:
            temporaire = Path(fichier.name)
            yield fichier
            fichier.flush()
            os.fsync(fichier.fileno())
        for tentative in range(5):
            try:
                temporaire.replace(destination)
                break
            except PermissionError:
                if tentative == 4:
                    raise
                sleep(0.025 * (tentative + 1))
    finally:
        if temporaire is not None:
            temporaire.unlink(missing_ok=True)


def ecrire_json(destination, donnees):
    with ecriture_atomique(destination) as fichier:
        fichier.write((json.dumps(donnees, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def copier_atomiquement(source, destination):
    with source.open('rb') as fichier, ecriture_atomique(destination) as copie:
        shutil.copyfileobj(fichier, copie)


@contextmanager
def verrouiller(dossier):
    with (dossier / 'execution.lock').open('a+b') as fichier:
        try:
            if os.name == 'nt':
                import msvcrt
                fichier.seek(0)
                msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ErreurClip('Une exécution utilise déjà ce projet.') from None
        yield


MODELES_IMAGES = ('qwen', 'z_image')


class Projet:
    def __init__(self, dossier, donnees):
        self.dossier = dossier
        self.donnees = donnees
        self.reglages = donnees['reglages']
        self.choix = donnees['choix']
        self.etapes = donnees['etapes']
        self.demandes = donnees.setdefault('demandes', {})
        self.apercus = donnees.setdefault('apercus', {})

    @property
    def modele_images(self):
        """Modèle d'images hors défaut, ou None pour Qwen."""
        return self.donnees.get('modele_images')

    def choisir_modele_images(self, modele):
        if modele not in MODELES_IMAGES:
            raise ErreurClip('Modèle d’images inconnu : qwen ou z_image.')
        if modele == 'qwen':
            self.donnees.pop('modele_images', None)
        else:
            self.donnees['modele_images'] = modele
        self.actualiser()
        self.sauver()

    @classmethod
    @contextmanager
    def ouvrir(cls, nom, *, reglages=None, actualiser=True):
        dossier = dossier_clip(nom)
        if reglages is not None:
            dossier.mkdir(parents=True, exist_ok=True)
        if not dossier.is_dir():
            raise ErreurClip('Projet introuvable.')
        with verrouiller(dossier):
            chemin = dossier / 'projet.json'
            if reglages is not None:
                if chemin.exists():
                    raise ErreurClip('Ce projet existe déjà.')
                projet = cls(dossier, dict(version=1, nom=nom, reglages=reglages, choix={}, etapes={
                    etape: {'etat': 'a_faire'} for etape in DEPENDANCES
                }))
                projet.terminer('brief')
            else:
                projet = cls.charger(chemin, nom)
                if actualiser and projet.actualiser():
                    projet.sauver()
            yield projet

    @classmethod
    def charger(cls, chemin, nom):
        try:
            donnees = json.loads(chemin.read_text(encoding='utf-8-sig'))
            if donnees['version'] != 1 or donnees['nom'] != nom:
                raise ValueError
            regler(**donnees['reglages'])
            if donnees.get('modele_images', 'z_image') != 'z_image':
                raise ValueError
            for cle in ('choix', 'etapes', 'demandes', 'apercus'):
                if not isinstance(donnees.get(cle, {}), dict):
                    raise ValueError
            for etape in DEPENDANCES:
                fiche = donnees['etapes'][etape]
                if fiche['etat'] not in ('a_faire', 'fait', 'perime'):
                    raise ValueError
                if fiche['etat'] != 'a_faire':
                    if not isinstance(fiche['entrees'], str) or not isinstance(fiche['fichiers'], dict):
                        raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            raise ErreurClip('État du projet illisible ou invalide.') from None
        return cls(chemin.parent, donnees)

    def sauver(self):
        ecrire_json(self.dossier / 'projet.json', self.donnees)

    def chemin(self, relatif):
        chemin = self.dossier / relatif
        if Path(relatif).is_absolute() or not chemin.resolve().is_relative_to(self.dossier.resolve()):
            raise ErreurClip('Un fichier produit doit rester dans le dossier du clip.')
        return chemin

    def empreinte_entrees(self, etape):
        if etape == 'brief':
            return empreinte(self.reglages)
        parents = {
            parent: {cle: self.etapes[parent].get(cle) for cle in ('entrees', 'fichiers')}
            for parent in DEPENDANCES[etape]
        }
        if etape in ('style', 'musique', 'export'):
            parents['choix'] = self.choix.get(etape)
        # Absent pour Qwen : les empreintes des projets existants restent identiques.
        if etape in ('style', 'images', 'titrage') and self.modele_images:
            parents['modele_images'] = self.modele_images
        return empreinte(parents)

    def fichier_intact(self, relatif, attendu):
        try:
            return empreinte_fichier(self.chemin(relatif)) == attendu
        except (OSError, ErreurClip, ValueError):
            return False

    def actualiser(self):
        change = False
        for etape, parents in DEPENDANCES.items():
            fiche = self.etapes[etape]
            if fiche['etat'] != 'fait':
                continue
            if (any(self.etapes[parent]['etat'] != 'fait' for parent in parents)
                    or fiche['entrees'] != self.empreinte_entrees(etape)
                    or not all(self.fichier_intact(relatif, digest)
                               for relatif, digest in fiche['fichiers'].items())):
                fiche['etat'] = 'perime'
                change = True
        return change

    def exiger_parents(self, etape):
        for parent in DEPENDANCES[etape]:
            if self.etapes[parent]['etat'] != 'fait':
                raise ErreurClip(f'L’étape {parent} doit être terminée avant l’étape {etape}.')

    def terminer(self, etape, fichiers=()):
        self.exiger_parents(etape)
        self.etapes[etape] = {
            'etat': 'fait',
            'entrees': self.empreinte_entrees(etape),
            'fichiers': {relatif: empreinte_fichier(self.chemin(relatif)) for relatif in fichiers},
        }
        self.actualiser()
        self.sauver()
