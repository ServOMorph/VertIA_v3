"""Serveur HTTP local de la galerie."""
from __future__ import annotations

import errno
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BufferedReader, BytesIO, RawIOBase
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageDraw, ImageOps


RESSOURCES = Path(__file__).resolve().parent
FORMATS_IMAGES = {
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.webp': 'image/webp', '.gif': 'image/gif', '.bmp': 'image/bmp', '.avif': 'image/avif',
}
DECODEURS_IMAGES = ['PNG', 'JPEG', 'WEBP', 'GIF', 'BMP', 'AVIF']
FORMATS_VIDEOS = {
    '.mp4': ('video/mp4', 'mov'), '.webm': ('video/webm', 'matroska'),
    '.mov': ('video/quicktime', 'mov'), '.m4v': ('video/mp4', 'mov'),
}
STATIQUES_PUBLIQUES = {
    '/connexion.js': ('connexion.js', 'text/javascript; charset=utf-8'),
    '/page.css': ('page.css', 'text/css; charset=utf-8'),
    '/logo.webp': ('logo.webp', 'image/webp'),
    '/fonts/inter-latin.woff2': ('fonts/inter-latin.woff2', 'font/woff2'),
    '/fonts/space-grotesk-latin.woff2': ('fonts/space-grotesk-latin.woff2', 'font/woff2'),
}
STATIQUES = {
    **STATIQUES_PUBLIQUES,
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/page.js': ('page.js', 'text/javascript; charset=utf-8'),
    '/clips': ('clips.html', 'text/html; charset=utf-8'),
    '/clips.css': ('clips.css', 'text/css; charset=utf-8'),
    '/clips.js': ('clips.js', 'text/javascript; charset=utf-8'),
    '/avatar': ('avatar.html', 'text/html; charset=utf-8'),
    '/avatar.css': ('avatar.css', 'text/css; charset=utf-8'),
    '/avatar.js': ('avatar.js', 'text/javascript; charset=utf-8'),
}
COOKIE = 'galerie_session'
DUREE_SESSION = 7 * 24 * 60 * 60
FORMAT_SESSION = re.compile(r'([1-9][0-9]{0,11})\.[0-9a-f]{32}\.[0-9a-f]{64}')
ROUTES_TRI = {'/api/garder': 'garde', '/api/supprimer': 'confirmation'}
DELAI_PROTECTION_TRAVAIL = 15 * 60
CSP = ("default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
       "object-src 'none'; form-action 'self'")
CONNEXION = '''<!doctype html>
<html lang="fr">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Accès à la Galerie VertIA</title>
    <link rel="stylesheet" href="/page.css">
    <script type="module" src="/connexion.js"></script>
</head>
<body>
    <main class="ecran">
        <section class="connexion" aria-labelledby="titre-connexion">
            <img class="connexion-logo" src="/logo.webp" alt="" width="64" height="64">
            <h1 id="titre-connexion">Accès à la galerie</h1>
            <form action="/" method="post">
                <label for="cle">Clé d’accès</label>
                <input id="cle" name="cle" type="password" required maxlength="128" autocomplete="current-password">
                <button class="bouton-principal" type="submit">Ouvrir la galerie</button>
            </form>
        </section>
    </main>
</body>
</html>
'''.encode('utf-8')


def signer_session(cle: bytes, contenu: str) -> str:
    return hmac.digest(cle, b'galerie:session:v1\0' + contenu.encode('ascii'), 'sha256').hex()


def creer_session(cle: bytes) -> str:
    contenu = f'{int(time.time()) + DUREE_SESSION}.{secrets.token_hex(16)}'
    return f'{contenu}.{signer_session(cle, contenu)}'


def session_valide(cle: bytes, jeton: str) -> bool:
    format_valide = FORMAT_SESSION.fullmatch(jeton)
    if not format_valide or int(format_valide[1]) <= time.time():
        return False
    contenu, signature = jeton.rsplit('.', 1)
    return hmac.compare_digest(signature, signer_session(cle, contenu))


def est_lien(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def dossier_sur(chemin: Path) -> bool:
    for parent in reversed((chemin, *chemin.parents)):
        info = parent.lstat()
        if est_lien(info) or not stat.S_ISDIR(info.st_mode):
            return False
    return True


def ecrire_json_atomique(destination: Path, contenu) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    provisoire = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent, delete=False) as fichier:
            provisoire = Path(fichier.name)
            json.dump(contenu, fichier)
            fichier.flush()
            os.fsync(fichier.fileno())
        provisoire.replace(destination)
    finally:
        if provisoire is not None:
            with suppress(OSError):
                provisoire.unlink(missing_ok=True)


@dataclass(frozen=True)
class Media:
    identifiant: str
    racine: Path
    chemin: Path
    mime: str
    demuxeur: str | None
    info: os.stat_result

    @property
    def signature(self) -> list[int]:
        info = self.info
        return [info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_dev, info.st_ino]

    @property
    def identifiant_garde(self) -> str:
        return hashlib.sha256(os.fsencode(self.chemin)).hexdigest()

    @property
    def dossier(self) -> str:
        lecteur = self.racine.drive.rsplit('\\', 1)[-1].rstrip(':')
        prefixe = self.racine.name or lecteur or 'racine'
        return (Path(prefixe) / self.chemin.parent.relative_to(self.racine)).as_posix()

    def description(self) -> dict:
        return {
            'id': self.identifiant, 'nom': self.chemin.name, 'dossier': self.dossier,
            'type': 'video' if self.demuxeur else 'image', 'taille': self.info.st_size,
            'date': datetime.fromtimestamp(self.info.st_mtime, timezone.utc).isoformat(),
        }

    def dans_dossier_a_point(self) -> bool:
        return any(partie.startswith('.') for partie in self.chemin.parent.relative_to(self.racine).parts)

    def verifier(self, *, suppression: bool = False) -> None:
        if not dossier_sur(self.chemin.parent):
            raise FileNotFoundError
        info = self.chemin.lstat()
        if est_lien(info) or not stat.S_ISREG(info.st_mode):
            raise FileNotFoundError
        if not self.chemin.resolve(strict=True).is_relative_to(self.racine):
            raise FileNotFoundError
        if not self.meme_version(info) or self.info.st_ctime_ns != info.st_ctime_ns:
            raise MediaModifie
        if (suppression and self.dans_dossier_a_point()
                and time.time() - info.st_mtime < DELAI_PROTECTION_TRAVAIL):
            raise MediaTravailRecent

    def meme_version(self, info: os.stat_result) -> bool:
        return (os.path.samestat(self.info, info) and stat.S_ISREG(info.st_mode)
                and self.info.st_mtime_ns == info.st_mtime_ns and self.info.st_size == info.st_size)

    @contextmanager
    def ouvrir(self, *, suppression: bool = False, sans_ecriture: bool = False):
        self.verifier(suppression=suppression)
        with os.fdopen(self.ouvrir_descripteur(sans_ecriture), 'rb') as fichier:
            if not self.meme_version(os.fstat(fichier.fileno())):
                raise MediaModifie
            self.verifier(suppression=suppression)
            yield fichier

    def ouvrir_descripteur(self, sans_ecriture: bool) -> int:
        if sans_ecriture and os.name == 'nt':
            import _winapi
            import msvcrt

            partage_lecture = 0x00000001  # FILE_SHARE_READ
            ouvrir_lien = 0x00200000  # FILE_FLAG_OPEN_REPARSE_POINT
            handle = _winapi.CreateFile(str(self.chemin), _winapi.GENERIC_READ, partage_lecture,
                                       0, _winapi.OPEN_EXISTING, ouvrir_lien, 0)
            try:
                return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            except OSError:
                _winapi.CloseHandle(handle)
                raise
        options = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        options |= getattr(os, 'O_NONBLOCK', 0)
        return os.open(self.chemin, options)


class Inventaire:
    def __init__(self, dossiers, cle: bytes, corbeille: Path):
        self.racines = tuple(dict.fromkeys(Path(os.path.abspath(dossier)) for dossier in dossiers))
        self.cle = cle
        self.corbeille = Path(os.path.abspath(corbeille))
        self.verrou = threading.Lock()
        self.expiration = 0.0
        self.medias: dict[str, Media] = {}

    def balayer(self, racine: Path):
        dossiers = [racine]
        while dossiers:
            dossier = dossiers.pop()
            if dossier.is_relative_to(self.corbeille):
                continue
            try:
                if not dossier_sur(dossier) or not dossier.resolve(strict=True).is_relative_to(racine):
                    continue
                with os.scandir(dossier) as entrees:
                    for entree in entrees:
                        chemin = Path(entree.path)
                        try:
                            info = chemin.lstat()
                        except OSError:
                            continue
                        if est_lien(info):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            dossiers.append(chemin)
                        elif stat.S_ISREG(info.st_mode):
                            extension = chemin.suffix.lower()
                            mime, demuxeur = FORMATS_VIDEOS.get(extension, (FORMATS_IMAGES.get(extension), None))
                            if mime:
                                identifiant = hmac.digest(self.cle, b'media\0' + os.fsencode(chemin), 'sha256').hex()
                                yield Media(identifiant, racine, chemin, mime, demuxeur, info)
            except OSError:
                continue

    def obtenir(self, *, actualiser: bool = False) -> dict[str, Media]:
        with self.verrou:
            if actualiser or time.monotonic() >= self.expiration:
                medias = (media for racine in self.racines for media in self.balayer(racine))
                tries = sorted(medias, key=lambda media: (-media.info.st_mtime_ns, media.chemin))
                self.medias = {}
                for media in tries:
                    self.medias.setdefault(media.identifiant, media)
                self.expiration = time.monotonic() + 3
            return self.medias

    def invalider(self) -> None:
        with self.verrou:
            self.expiration = 0


class MediaGarde(Exception):
    pass


class MediaTravailRecent(Exception):
    pass


class MediaModifie(FileNotFoundError):
    pass


class JournalFinalIncomplet(OSError):
    pass


class SuppressionInterrompue(Exception):
    def __init__(self, deplaces: int):
        self.deplaces = deplaces


class Empreintes:
    def __init__(self, chemin: Path):
        self.chemin = chemin
        self.cache: dict | None = None

    def lire(self) -> dict:
        try:
            cache = json.loads(self.chemin.read_text(encoding='utf-8'))
        except (OSError, ValueError, RecursionError):
            return {}
        return cache if isinstance(cache, dict) else {}

    @staticmethod
    def calculer(media: Media) -> str:
        empreinte = hashlib.sha256()
        taille = 0
        with media.ouvrir(sans_ecriture=True) as fichier:
            while bloc := fichier.read(1024 * 1024):
                taille += len(bloc)
                if taille > media.info.st_size:
                    raise MediaModifie
                empreinte.update(bloc)
            if taille != media.info.st_size or not media.meme_version(os.fstat(fichier.fileno())):
                raise MediaModifie
            media.verifier()
        return empreinte.hexdigest()

    def grouper(self, medias: dict[str, Media]) -> list[list[Media]]:
        tailles: dict[int, list[Media]] = {}
        for media in medias.values():
            tailles.setdefault(media.info.st_size, []).append(media)

        if self.cache is None:
            self.cache = self.lire()
        nouveau_cache = {}
        groupes = []
        for candidats in tailles.values():
            if len(candidats) == 1:
                groupes.append(candidats)
                continue
            contenus: dict[str, list[Media]] = {}
            for media in candidats:
                chemin = str(media.chemin)
                entree = self.cache.get(chemin)
                signature = media.signature
                try:
                    if (isinstance(entree, list) and len(entree) == 2 and entree[0] == signature
                            and isinstance(entree[1], str) and re.fullmatch(r'[0-9a-f]{64}', entree[1])):
                        with media.ouvrir(sans_ecriture=True):
                            empreinte = entree[1]
                    else:
                        empreinte = self.calculer(media)
                except OSError:
                    groupes.append([media])
                    continue
                nouveau_cache[chemin] = [signature, empreinte]
                contenus.setdefault(empreinte, []).append(media)
            groupes.extend(contenus.values())
        if nouveau_cache != self.cache:
            with suppress(OSError):
                ecrire_json_atomique(self.chemin, nouveau_cache)
        self.cache = nouveau_cache
        return groupes


def version_groupe(groupe: list[Media]) -> str:
    signatures = sorted((media.identifiant, media.signature) for media in groupe)
    return hashlib.sha256(json.dumps(signatures).encode('ascii')).hexdigest()


class Tri:
    def __init__(self, dossier: Path):
        self.dossier = dossier
        self.corbeille = dossier / 'corbeille'
        self.etat = dossier / 'gardes.json'
        self.empreintes = Empreintes(dossier / 'empreintes.json')
        self.verrou = threading.Lock()

    def lire_gardes(self) -> set[str]:
        try:
            texte = self.etat.read_text(encoding='utf-8')
        except FileNotFoundError:
            return set()
        valeurs = json.loads(texte)
        if not isinstance(valeurs, list) or any(not isinstance(v, str) for v in valeurs):
            raise ValueError('État du tri invalide')
        return set(valeurs)

    def enregistrer_gardes(self, gardes: set[str]) -> None:
        ecrire_json_atomique(self.etat, sorted(gardes))

    def deplacer(self, media: Media) -> None:
        media.verifier(suppression=True)
        self.corbeille.mkdir(parents=True, exist_ok=True)
        if not dossier_sur(self.corbeille):
            raise PermissionError
        date = datetime.now(timezone.utc)
        horodatage = date.strftime('%Y%m%dT%H%M%S.%fZ')
        lot = Path(mkdtemp(prefix=f'{horodatage}-', dir=self.corbeille))
        nom_racine = media.racine.name or media.racine.drive.rstrip(':').split('\\')[-1] or 'racine'
        destination = lot / nom_racine / media.chemin.relative_to(media.racine)
        destination.parent.mkdir(parents=True)
        evenement = {'date': date.isoformat(), 'origine': str(media.chemin),
                     'destination': str(destination)}
        with (self.dossier / 'journal.jsonl').open('a', encoding='utf-8') as journal:
            self.journaliser(journal, evenement, 'prevu')
            try:
                media.verifier(suppression=True)
                try:
                    media.chemin.rename(destination)
                except OSError as erreur:
                    if erreur.errno != errno.EXDEV and getattr(erreur, 'winerror', None) != 17:
                        raise
                    self.copier_et_retirer(media, destination)
            except (OSError, MediaTravailRecent):
                self.journaliser(journal, evenement, 'annule')
                raise
            try:
                self.journaliser(journal, evenement, 'fait')
            except OSError as erreur:
                raise JournalFinalIncomplet from erreur

    @staticmethod
    def journaliser(journal, evenement: dict, etat: str) -> None:
        journal.write(json.dumps(dict(evenement, etat=etat)) + '\n')
        journal.flush()
        os.fsync(journal.fileno())

    def copier_et_retirer(self, media: Media, destination: Path) -> None:
        provisoire = None
        try:
            with media.ouvrir(suppression=True) as source, NamedTemporaryFile(
                dir=destination.parent, delete=False
            ) as copie:
                provisoire = Path(copie.name)
                shutil.copyfileobj(source, copie)
                copie.flush()
                os.fsync(copie.fileno())
                if os.fstat(copie.fileno()).st_size != media.info.st_size:
                    raise OSError('Copie incomplète')
            media.verifier(suppression=True)
            provisoire.replace(destination)
            try:
                media.verifier(suppression=True)
                media.chemin.unlink()
            except (OSError, MediaTravailRecent):
                with suppress(OSError):
                    destination.unlink()
                raise
        finally:
            if provisoire is not None:
                with suppress(OSError):
                    provisoire.unlink(missing_ok=True)

    def gardes_pour(self, medias: dict[str, Media]) -> set[str]:
        gardes = self.lire_gardes()
        anciens = gardes.intersection(medias)
        if anciens:
            gardes.difference_update(anciens)
            gardes.update(medias[identifiant].identifiant_garde for identifiant in anciens)
            self.enregistrer_gardes(gardes)
        return gardes

    def lister(self, inventaire: Inventaire) -> list[dict]:
        with self.verrou:
            medias = inventaire.obtenir(actualiser=True)
            gardes = self.gardes_pour(medias)
            groupes = []
            for groupe in self.empreintes.grouper(medias):
                media = min(groupe, key=lambda m: (m.dans_dossier_a_point(), -m.info.st_mtime_ns, m.chemin))
                vedette = any(copie.demuxeur is not None and copie.chemin.parent.name == 'video_longue'
                              and copie.chemin.parent.parent in inventaire.racines for copie in groupe)
                groupes.append((media, groupe, vedette))
            groupes.sort(key=lambda entree: (not entree[2], -entree[0].info.st_mtime_ns, entree[0].chemin))
            return [dict(media.description(), chemin=str(media.chemin), copies=len(groupe),
                         dossiers=sorted({copie.dossier for copie in groupe}),
                         garde=any(copie.identifiant_garde in gardes for copie in groupe),
                         version=version_groupe(groupe), vedette=vedette)
                    for media, groupe, vedette in groupes]

    def modifier(self, inventaire: Inventaire, identifiant: str, champ: str, valeur: bool,
                 version: str | None = None) -> None:
        with self.verrou:
            medias = inventaire.obtenir(actualiser=True)
            if identifiant not in medias:
                raise FileNotFoundError
            groupe = next(groupe for groupe in self.empreintes.grouper(medias)
                          if any(media.identifiant == identifiant for media in groupe))
            gardes = self.gardes_pour(medias)
            marques = {media.identifiant_garde for media in groupe}
            if champ == 'garde':
                for media in groupe:
                    media.verifier()
                if valeur:
                    gardes.update(marques)
                else:
                    gardes.difference_update(marques)
                self.enregistrer_gardes(gardes)
                return
            if version != version_groupe(groupe):
                raise MediaModifie
            if marques & gardes:
                raise MediaGarde
            for media in groupe:
                media.verifier(suppression=True)
            deplaces = 0
            try:
                for media in groupe:
                    self.deplacer(media)
                    deplaces += 1
            except JournalFinalIncomplet as erreur:
                raise SuppressionInterrompue(deplaces + 1) from erreur
            except (OSError, MediaTravailRecent) as erreur:
                raise SuppressionInterrompue(deplaces) from erreur
            finally:
                inventaire.invalider()


def jpeg(image: Image.Image) -> bytes:
    sortie = BytesIO()
    image.convert('RGB').save(sortie, format='JPEG', quality=82)
    return sortie.getvalue()


def vignette_de_repli() -> bytes:
    image = Image.new('RGB', (400, 250), '#272b33')
    dessin = ImageDraw.Draw(image)
    dessin.rectangle((152, 92, 248, 158), outline='#acb5c4', width=3)
    dessin.line((152, 145, 179, 118, 202, 140, 221, 121, 248, 147), fill='#acb5c4', width=3)
    return jpeg(image)


def produire_vignette(media: Media, fichier) -> bytes:
    if media.demuxeur:
        commande = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin',
                    '-protocol_whitelist', 'fd', '-f', media.demuxeur, '-threads', '1',
                    '-max_pixels', '40000000']
        commande += ['-i', 'fd:', '-map', '0:v:0', '-frames:v', '1', '-filter_threads', '1',
                     '-vf', 'scale=400:400:force_original_aspect_ratio=decrease',
                     '-c:v', 'mjpeg', '-threads', '1', '-f', 'image2pipe', 'pipe:1']
        sortie = subprocess.run(commande, stdin=fichier, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, check=True, timeout=12).stdout
        if not sortie:
            raise ValueError('Vignette vidéo vide')
        return sortie
    with Image.open(fichier, formats=DECODEURS_IMAGES) as image:
        if image.width * image.height > 40_000_000:
            raise ValueError('Image trop grande pour une vignette')
        image = ImageOps.exif_transpose(image)
        image.thumbnail((400, 400))
        return jpeg(image)


class Vignettes:
    def __init__(self, cache: Path):
        self.cache = cache
        self.places = threading.BoundedSemaphore(2)
        self.repli = vignette_de_repli()

    def obtenir(self, media: Media) -> bytes:
        with media.ouvrir() as fichier:
            identite = f'{media.info.st_size}:{media.info.st_mtime_ns}'.encode('ascii')
            cache_id = hashlib.sha256(os.fsencode(media.chemin) + b'\0' + identite).hexdigest()
            destination = self.cache / f'{cache_id}.jpg'
            try:
                return destination.read_bytes()
            except OSError:
                pass
            with self.places:
                try:
                    contenu = destination.read_bytes()
                except OSError:
                    try:
                        contenu = produire_vignette(media, fichier)
                    except (OSError, ValueError, SyntaxError, OverflowError, Image.DecompressionBombError,
                            subprocess.SubprocessError):
                        return self.repli
                    self.enregistrer(destination, contenu)
                return contenu

    def enregistrer(self, destination: Path, contenu: bytes) -> None:
        provisoire = None
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.cache, delete=False) as fichier:
                provisoire = Path(fichier.name)
                fichier.write(contenu)
            provisoire.replace(destination)
        except OSError:
            pass
        finally:
            if provisoire is not None:
                with suppress(OSError):
                    provisoire.unlink(missing_ok=True)


def intervalle(entete: str, taille: int) -> tuple[int, int]:
    correspondance = re.fullmatch(r'bytes=([0-9]{0,20})-([0-9]{0,20})', entete.strip(), re.IGNORECASE)
    if not correspondance or taille == 0:
        raise ValueError
    debut, fin = correspondance.groups()
    if not debut:
        if not fin or int(fin) == 0:
            raise ValueError
        return max(0, taille - int(fin)), taille - 1
    premier = int(debut)
    dernier = min(int(fin), taille - 1) if fin else taille - 1
    if premier > dernier:
        raise ValueError
    return premier, dernier


def route_clip(chemin):
    return (chemin in ('/clips', '/clips.css', '/clips.js', '/api/clips')
            or chemin.startswith(('/api/clips/', '/clip-fichier/')))


def route_avatar(chemin):
    return (chemin in ('/avatar', '/avatar.css', '/avatar.js', '/api/avatars')
            or chemin.startswith(('/api/avatars/', '/avatar-fichier/')))


ROUTE_CREATION = re.compile(r'/api/avatars/([^/]+)/creations')


class ServeurGalerie(ThreadingHTTPServer):
    def __init__(self, dossiers, cle: str, cache: Path, port: int, dossier_clips=None,
                 dossier_avatars=None):
        from .avatar import InventaireAvatars
        from .clips import InventaireClips

        self.cle = cle.encode('utf-8')
        if not self.cle:
            raise ValueError('La clé d’accès est vide.')
        self.tri = Tri(cache.parent)
        self.inventaire = Inventaire(dossiers, self.cle, self.tri.corbeille)
        self.clips = InventaireClips(dossier_clips, self.cle)
        self.avatars = InventaireAvatars(dossier_avatars, self.cle)
        self.vignettes = Vignettes(cache)
        self.places = threading.BoundedSemaphore(64)
        self.attentes_cle = threading.BoundedSemaphore(4)
        super().__init__(('127.0.0.1', port), RequeteGalerie)
        self.avatars.creations.reprendre()

    def process_request(self, request, client_address):
        if not self.places.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.places.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()

    def handle_error(self, request, client_address):
        pass


class LectureRequete(RawIOBase):
    def __init__(self, flux, connexion, delai):
        self.flux = flux
        self.connexion = connexion
        self.echeance = time.monotonic() + delai

    def readable(self):
        return True

    def readinto(self, tampon):
        if self.echeance is not None:
            restant = self.echeance - time.monotonic()
            if restant <= 0:
                raise TimeoutError
            self.connexion.settimeout(restant)
        return self.flux.readinto(tampon)

    def close(self):
        self.flux.close()
        super().close()


class RequeteGalerie(BaseHTTPRequestHandler):
    server: ServeurGalerie
    timeout = 10
    delai_anonyme = 2
    server_version = 'Galerie'
    sys_version = ''

    def setup(self):
        super().setup()
        self.lecture = LectureRequete(self.rfile.detach(), self.connection, self.delai_anonyme)
        self.rfile = BufferedReader(self.lecture)

    def parse_request(self):
        if not super().parse_request():
            return False
        if self.authentifie():
            self.lecture.echeance = None
            self.connection.settimeout(self.timeout)
        return True

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Robots-Tag', 'noindex')
        self.send_header('Cache-Control', 'private, no-store')
        self.send_header('Content-Security-Policy', CSP)
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        if code == 501 and hasattr(self, 'headers'):
            self.methode_refusee()
            return
        self.repondre(code)

    def repondre(self, code, contenu=b'', mime=None, entetes=()):
        self.send_response(code)
        self.send_header('Content-Length', str(len(contenu)))
        if mime:
            self.send_header('Content-Type', mime)
        for nom, valeur in entetes:
            self.send_header(nom, valeur)
        self.end_headers()
        if self.command != 'HEAD' and contenu:
            self.wfile.write(contenu)

    @staticmethod
    def lire_formulaire(formulaire: str) -> dict:
        try:
            return parse_qs(formulaire, max_num_fields=8, keep_blank_values=True)
        except ValueError:
            return {}

    def connecter(self, cles: list[str]) -> bool:
        if len(cles) != 1 or not hmac.compare_digest(cles[0].encode('utf-8'), self.server.cle):
            return False
        jeton = creer_session(self.server.cle)
        cookie = f'{COOKIE}={jeton}; Path=/; Max-Age={DUREE_SESSION}; HttpOnly; SameSite=Lax'
        if self.headers.get('X-Forwarded-Proto', '').strip().lower() == 'https':
            cookie += '; Secure'
        self.repondre(303, entetes=[('Set-Cookie', cookie), ('Location', '/')])
        return True

    def authentifie(self) -> bool:
        try:
            session = SimpleCookie(self.headers.get('Cookie', '')).get(COOKIE)
        except CookieError:
            return False
        return session is not None and session_valide(self.server.cle, session.value)

    def refuser(self, cle_presentee=False):
        if cle_presentee and self.server.attentes_cle.acquire(blocking=False):
            try:
                time.sleep(1)
            finally:
                self.server.attentes_cle.release()
        self.repondre(401, CONNEXION, 'text/html; charset=utf-8')

    def methode_refusee(self):
        if self.authentifie():
            chemin = self.path.partition('?')[0]
            lecture_seule = route_clip(chemin) or route_avatar(chemin)
            autorisees = 'GET, HEAD' if lecture_seule else 'GET, HEAD, POST'
            if ROUTE_CREATION.fullmatch(chemin):
                autorisees = 'POST'
            self.repondre(405, entetes=[('Allow', autorisees)])
        else:
            self.refuser()

    def do_POST(self):
        if self.path in ROUTES_TRI:
            self.trier(ROUTES_TRI[self.path])
            return
        if route := ROUTE_CREATION.fullmatch(self.path.partition('?')[0]):
            self.creer_avatar(route[1])
            return
        longueurs = self.headers.get_all('Content-Length', [])
        if (self.path == '/' and self.headers.get_content_type() == 'application/x-www-form-urlencoded'
                and self.headers.get('Transfer-Encoding') is None and len(longueurs) == 1
                and re.fullmatch(r'[0-9]{1,4}', longueurs[0]) and int(longueurs[0]) <= 1024):
            taille = int(longueurs[0])
            corps = self.rfile.read(taille)
            if len(corps) == taille:
                formulaire = self.lire_formulaire(corps.decode('ascii', errors='replace'))
                if 'cle' in formulaire:
                    if not self.connecter(formulaire['cle']):
                        self.refuser(cle_presentee=True)
                    return
        if self.path != '/':
            self.methode_refusee()
            return
        self.refuser()

    def repondre_json(self, code, contenu):
        self.repondre(code, json.dumps(contenu).encode('utf-8'), 'application/json')

    def erreur_tri(self, code, message):
        self.repondre_json(code, {'erreur': message})

    def origine_autorisee(self) -> bool:
        origines = self.headers.get_all('Origin', [])
        if not origines:
            return True
        if len(origines) != 1 or any(caractere.isspace() for caractere in origines[0]):
            return False
        try:
            origine = urlsplit(origines[0])
            if (origine.scheme not in ('http', 'https') or not origine.hostname
                    or '@' in origine.netloc or origine.path or origine.query or origine.fragment):
                return False
            if origines[0].lower() != f'{origine.scheme}://{origine.netloc.lower()}':
                return False
            for nom in ('Host', 'X-Forwarded-Host'):
                hotes = self.headers.get_all(nom, [])
                if len(hotes) == 1 and origine.netloc.lower() == hotes[0].strip().lower():
                    return True
        except ValueError:
            return False
        return False

    def lire_action(self, limite, message_invalide):
        if self.headers.get_all('X-Galerie') != ['1'] or not self.origine_autorisee():
            self.erreur_tri(403, 'Action refusée.')
            return
        if (len(self.headers.get_all('Content-Type', [])) != 1
                or self.headers.get_content_type() != 'application/json'):
            self.erreur_tri(415, 'Le corps doit être au format JSON.')
            return
        longueurs = self.headers.get_all('Content-Length', [])
        if (self.headers.get_all('Transfer-Encoding') or len(longueurs) != 1
                or not re.fullmatch(r'[0-9]+', longueurs[0])):
            self.erreur_tri(400, 'Longueur de requête invalide.')
            return
        longueur = longueurs[0].lstrip('0') or '0'
        if len(longueur) > 4 or int(longueur) > limite:
            self.erreur_tri(413, f'La requête dépasse {limite // 1024} Kio.')
            return
        try:
            taille = int(longueur)
            corps = self.rfile.read(taille)
            if len(corps) != taille:
                raise ValueError
            donnees = json.loads(corps.decode('utf-8'))
            if not isinstance(donnees, dict):
                raise ValueError
        except (ValueError, RecursionError, TimeoutError):
            self.erreur_tri(400, message_invalide)
            return
        return donnees

    def creer_avatar(self, nom):
        from outils.avatar.creations import ErreurCreation
        from outils.avatar.questionnaire import ErreurAvatar

        if not self.authentifie():
            self.erreur_tri(401, 'La session a expiré. Reconnectez-vous à la galerie.')
            return
        donnees = self.lire_action(2048, 'La consigne doit être envoyée au format JSON.')
        if donnees is None:
            return
        if donnees.keys() != {'consigne'}:
            self.erreur_tri(400, 'Envoyez uniquement une consigne.')
            return
        try:
            resultat = self.server.avatars.creations.demander(nom, donnees['consigne'])
        except ErreurCreation as erreur:
            self.erreur_tri(erreur.statut, str(erreur))
        except (OSError, ValueError, ErreurAvatar):
            self.erreur_tri(503, 'Les créations sont momentanément indisponibles.')
        else:
            self.repondre_json(202, resultat)

    def trier(self, champ):
        if not self.authentifie():
            self.refuser()
            return
        message = 'Action invalide, confirmation ou version manquante.'
        donnees = self.lire_action(1024, message)
        if donnees is None:
            return
        suppression = champ == 'confirmation'
        champs = {'id', champ, 'version'} if suppression else {'id', champ}
        if (donnees.keys() != champs or not isinstance(donnees['id'], str)
                or type(donnees[champ]) is not bool
                or (suppression and (not donnees[champ] or not isinstance(donnees['version'], str)
                                     or not re.fullmatch(r'[0-9a-f]{64}', donnees['version'])))):
            self.erreur_tri(400, message)
            return
        try:
            self.server.tri.modifier(self.server.inventaire, donnees['id'], champ, donnees[champ],
                                     donnees.get('version'))
        except SuppressionInterrompue as erreur:
            cause = erreur.__cause__
            if isinstance(cause, MediaModifie):
                raison = 'Ce média a changé.'
            elif isinstance(cause, MediaTravailRecent):
                raison = 'Fichier de travail récent.'
            elif isinstance(cause, JournalFinalIncomplet):
                raison = 'Le journal de la corbeille est incomplet.'
            else:
                raison = 'Le média est peut-être verrouillé ou la corbeille inaccessible.'
            nombre = erreur.deplaces
            bilan = ('Aucun exemplaire déplacé.' if nombre == 0 else '1 exemplaire déplacé.' if nombre == 1
                     else f'{nombre} exemplaires déplacés.')
            self.erreur_tri(409, f'{bilan} {raison} Actualisez la galerie.')
        except MediaGarde:
            self.erreur_tri(409, 'Ce média est gardé. Retirez la marque avant de le supprimer.')
        except MediaTravailRecent:
            self.erreur_tri(409, 'Fichier de travail récent : réessayez dans quelques minutes.')
        except MediaModifie:
            self.erreur_tri(409, 'Ce média a changé. Actualisez la galerie avant de confirmer sa suppression.')
        except FileNotFoundError:
            self.erreur_tri(404, 'Ce média est introuvable. Actualisez la galerie.')
        except OSError:
            self.erreur_tri(409, 'Action impossible. Le média est peut-être verrouillé ou la corbeille inaccessible.')
        except ValueError:
            self.erreur_tri(500, 'Impossible de lire les médias gardés.')
        else:
            self.repondre(204)

    def do_GET(self):
        chemin = self.path.partition('?')[0]
        if chemin not in STATIQUES_PUBLIQUES and not self.authentifie():
            self.refuser()
            return
        if chemin in STATIQUES:
            nom, mime = STATIQUES[chemin]
            self.repondre(200, (RESSOURCES / nom).read_bytes(), mime)
        elif chemin == '/api/medias':
            try:
                medias = self.server.tri.lister(self.server.inventaire)
            except (OSError, ValueError):
                self.erreur_tri(500, 'Impossible de lire les médias gardés.')
            else:
                self.repondre_json(200, medias)
        elif chemin in ROUTES_TRI or ROUTE_CREATION.fullmatch(chemin):
            self.repondre(405, entetes=[('Allow', 'POST')])
        elif route_clip(chemin):
            self.servir_clip(chemin)
        elif route_avatar(chemin):
            from .avatar import servir

            servir(self, chemin)
        else:
            self.servir_media(chemin)

    do_HEAD = do_GET

    def servir_clip(self, chemin):
        from .clips import LectureClip

        clips = self.server.clips
        if chemin == '/api/clips':
            self.repondre_json(200, clips.lister())
            return
        if chemin.startswith('/api/clips/'):
            projet = clips.detail(chemin.removeprefix('/api/clips/'))
            if projet is None:
                self.repondre(404)
            else:
                self.repondre_json(200, projet)
            return
        identifiant = re.fullmatch(r'/clip-fichier/([0-9a-f]{64})', chemin)
        media = clips.fichier(identifiant[1]) if identifiant else None
        if media is None:
            self.repondre(404)
            return
        try:
            with media.ouvrir():
                pass
        except OSError:
            self.repondre(404)
            return
        self.diffuser(media, LectureClip(media))

    def servir_media(self, chemin):
        route = re.fullmatch(r'/(media|vignette)/([0-9a-f]{64})', chemin)
        media = self.server.inventaire.obtenir().get(route[2]) if route else None
        if media is None:
            self.repondre(404)
            return
        if route[1] == 'vignette':
            try:
                contenu = self.server.vignettes.obtenir(media)
            except OSError:
                self.repondre(404)
                return
            self.repondre(200, contenu, 'image/jpeg')
            return
        with ExitStack() as pile:
            try:
                fichier = pile.enter_context(media.ouvrir())
            except OSError:
                self.repondre(404)
                return
            self.diffuser(media, fichier)

    def diffuser(self, media, fichier):
        taille = media.info.st_size
        plages = self.headers.get_all('Range', [])
        code, debut, fin = 200, 0, taille - 1
        if plages:
            try:
                if len(plages) != 1:
                    raise ValueError
                debut, fin = intervalle(plages[0], taille)
                code = 206
            except ValueError:
                self.repondre(416, entetes=[('Accept-Ranges', 'bytes'), ('Content-Range', f'bytes */{taille}')])
                return
        restant = fin - debut + 1
        self.send_response(code)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Type', media.mime)
        self.send_header('Content-Length', str(restant))
        if code == 206:
            self.send_header('Content-Range', f'bytes {debut}-{fin}/{taille}')
        self.end_headers()
        if self.command == 'HEAD':
            return
        fichier.seek(debut)
        while restant:
            bloc = fichier.read(min(restant, 128 * 1024))
            if not bloc:
                break
            self.wfile.write(bloc)
            restant -= len(bloc)


def creer_serveur(dossiers, cle: str, cache: Path, port: int = 5000, *, dossier_clips=None,
                  dossier_avatars=None) -> ServeurGalerie:
    return ServeurGalerie(dossiers, cle, Path(cache), port, dossier_clips, dossier_avatars)
