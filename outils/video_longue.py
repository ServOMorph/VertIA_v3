"""Prolonge une vidéo MP4 via VertIA et assemble un MP4 H.264 yuv420p sans son."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from fractions import Fraction
from hashlib import file_digest, sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time

ROOT = Path(__file__).resolve().parents[1]
PROMPT_I2V = 'natural, subtle motion consistent with the image, stable camera'
ID_DEMANDE = r'[a-f0-9]{32}'
ERREUR_REPRISE = 'La source ou les réglages ont changé depuis le début de cette exécution.'

# Le client reste le même, avec son démarrage automatique désactivé.
CLIENT_PORTAIL = '''
from vertia_gen import main

def serveur_indisponible():
    raise OSError

raise SystemExit(main(lanceur=serveur_indisponible))
'''


class ErreurVideo(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ErreurVideo('Arguments invalides. Consulter --help.', 10)


def arguments(argv):
    parser = Parser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--segments', required=True, type=int)
    parser.add_argument('--nom', required=True)
    parser.add_argument('--prompt-fichier', type=Path)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--images', type=int, default=81)
    parser.add_argument('--intervalle', type=float, default=30)
    args = parser.parse_args(argv)
    if (
        args.source.suffix.lower() != '.mp4'
        or not 1 <= args.segments <= 20
        or not re.fullmatch(r'[A-Za-z0-9_-]+', args.nom)
        or re.fullmatch(r'CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]', args.nom, re.IGNORECASE)
        or not 0 <= args.seed <= 2**31 - args.segments
        or not 17 <= args.images <= 81 or args.images % 4 != 1
        or not math.isfinite(args.intervalle) or args.intervalle <= 0
    ):
        parser.error('')
    return args


def chemins_portail():
    if str(ROOT / 'src') not in sys.path:
        sys.path.insert(0, str(ROOT / 'src'))
    from dotenv import load_dotenv
    from vertia.chemins import resoudre_chemins

    load_dotenv(ROOT / '.env')
    chemins = resoudre_chemins(ROOT)
    return chemins.data_dir, chemins.inbox_dir, chemins.outbox_dir


def executable(nom):
    chemin = shutil.which(nom)
    if not chemin:
        raise ErreurVideo(f'{nom} est introuvable dans le PATH.', 127)
    return chemin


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
            raise ErreurVideo('Une exécution utilise déjà ce nom.') from None
        yield


@contextmanager
def differer_interruption():
    interrompu = False

    def noter_interruption(*_):
        nonlocal interrompu
        interrompu = True

    ancien = signal.signal(signal.SIGINT, noter_interruption)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, ancien)
    if interrompu:
        raise KeyboardInterrupt


def sauver_etat(chemin, etat):
    temporaire = chemin.with_suffix('.tmp')
    with temporaire.open('w', encoding='utf-8') as fichier:
        json.dump(etat, fichier)
        fichier.flush()
        os.fsync(fichier.fileno())
    temporaire.replace(chemin)


def empreinte_source(source):
    with source.open('rb') as fichier:
        info = os.fstat(fichier.fileno())
        empreinte = file_digest(fichier, 'sha256').hexdigest()
        fin = os.fstat(fichier.fileno())
        if (info.st_size, info.st_mtime_ns) != (fin.st_size, fin.st_mtime_ns):
            raise ErreurVideo(ERREUR_REPRISE, 10)
    return {'taille': info.st_size, 'sha256': empreinte}


def copier_atomiquement(source, destination):
    temporaire = None
    try:
        with source.open('rb') as fichier, NamedTemporaryFile(
            dir=destination.parent, suffix='.tmp', delete=False,
        ) as copie:
            temporaire = Path(copie.name)
            shutil.copyfileobj(fichier, copie)
            copie.flush()
            os.fsync(copie.fileno())
        temporaire.replace(destination)
    finally:
        if temporaire is not None:
            with suppress(OSError):
                temporaire.unlink(missing_ok=True)


def charger_etat(chemin, source, reglages):
    try:
        etat = json.loads(chemin.read_text(encoding='utf-8'))
    except FileNotFoundError:
        etat = dict(source=str(source), videos=[], demande=None)
    if Path(etat['source']) != source:
        raise ErreurVideo(ERREUR_REPRISE, 10)
    empreintes = {'empreinte_source': empreinte_source(source), 'reglages': reglages}
    if any(cle in etat and etat[cle] != valeur for cle, valeur in empreintes.items()):
        raise ErreurVideo(ERREUR_REPRISE, 10)
    if empreintes.keys() - etat.keys():
        videos = []
        for numero, video in enumerate(etat['videos'], start=1):
            destination = chemin.parent / f'segment_{numero:02d}.mp4'
            if not destination.is_file():
                copier_atomiquement(Path(video), destination)
            videos.append(str(destination))
        etat.update(empreintes, videos=videos)
        sauver_etat(chemin, etat)
    return etat


@dataclass(frozen=True)
class FormatVideo:
    largeur: int
    hauteur: int
    cadence: Fraction


class Media:
    def __init__(self):
        self.ffmpeg = executable('ffmpeg')
        self.ffprobe = executable('ffprobe')

    def sonder(self, video, champs, *options):
        resultat = subprocess.run(
            [self.ffprobe, '-v', 'error', '-select_streams', 'V:0', *options,
             '-show_entries', champs, '-of', 'json', str(video)],
            capture_output=True, stdin=subprocess.DEVNULL,
        )
        if resultat.returncode or resultat.stderr:
            raise ErreurVideo('Échec de ffprobe.', resultat.returncode or 1)
        try:
            return json.loads(resultat.stdout)['streams'][0]
        except (ValueError, KeyError, IndexError):
            raise ErreurVideo('Flux vidéo introuvable.', 1) from None

    def format(self, video):
        flux = self.sonder(video, 'stream=width,height,avg_frame_rate,r_frame_rate:stream_side_data=rotation')
        try:
            largeur, hauteur = flux['width'], flux['height']
            for donnees in flux.get('side_data_list', []):
                if donnees.get('rotation', 0) % 180 == 90:
                    largeur, hauteur = hauteur, largeur
                    break
            for cle in ('avg_frame_rate', 'r_frame_rate'):
                valeur = flux.get(cle, '0/0')
                if valeur != '0/0' and (cadence := Fraction(valeur)) > 0:
                    return FormatVideo(largeur, hauteur, cadence)
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            pass
        raise ErreurVideo('Format vidéo illisible.')

    def convertir(self, *arguments):
        resultat = subprocess.run(
            [self.ffmpeg, '-v', 'error', '-nostdin', '-y', '-xerror', *map(str, arguments)],
            stdin=subprocess.DEVNULL, capture_output=True,
        )
        if resultat.returncode:
            raise ErreurVideo('Échec de ffmpeg.', resultat.returncode)

    def derniere_image(self, video, image):
        flux = self.sonder(video, 'stream=nb_read_frames', '-count_frames')
        try:
            nombre = int(flux.get('nb_read_frames', 0))
        except (TypeError, ValueError):
            nombre = 0
        if nombre < 1:
            raise ErreurVideo('Aucune image décodée.')
        temporaire = image.with_suffix('.tmp.png')
        try:
            self.convertir(
                '-i', video, '-map', '0:V:0', '-vf', f"select=eq(n\\,{nombre - 1})",
                '-frames:v', 1, '-fps_mode', 'passthrough', '-f', 'image2', '-update', 1, temporaire,
            )
            if not temporaire.is_file():
                raise ErreurVideo('Dernière image introuvable.')
            temporaire.replace(image)
        finally:
            temporaire.unlink(missing_ok=True)

    def assembler(self, videos, format_source, sortie):
        largeur = format_source.largeur + format_source.largeur % 2
        hauteur = format_source.hauteur + format_source.hauteur % 2
        cadence = format_source.cadence
        taille = (
            f'scale={largeur}:{hauteur}:force_original_aspect_ratio=decrease:'
            f'force_divisible_by=2:reset_sar=1,pad={largeur}:{hauteur}:(ow-iw)/2:(oh-ih)/2'
        )
        entrees, filtres, pistes = [], [], []
        for indice, video in enumerate(videos):
            entrees.extend(('-threads', 2, '-i', video))
            piste = f'[v{indice}]'
            couper = 'trim=start_frame=1,' if indice else ''
            filtres.append(
                f'[{indice}:V:0]{couper}setpts=PTS-STARTPTS,fps={cadence},{taille},'
                f'format=yuv420p{piste}'
            )
            pistes.append(piste)
        filtres.append(
            ''.join(pistes) + f'concat=n={len(pistes)}:v=1:a=0,setpts=N/(({cadence})*TB)[video]'
        )
        temporaire = sortie.with_suffix('.tmp.mp4')
        try:
            self.convertir(
                *entrees, '-filter_complex_threads', 2, '-filter_complex', ';'.join(filtres),
                '-map', '[video]', '-r', cadence, '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                '-movflags', '+faststart', temporaire,
            )
            temporaire.replace(sortie)
        finally:
            temporaire.unlink(missing_ok=True)


def id_reponse(ligne):
    correspondance = re.fullmatch(f'id=({ID_DEMANDE})', ligne.rstrip('\r\n'))
    return correspondance[1] if correspondance else None


class Portail:
    def appeler(self, arguments, recevoir_id=None):
        options = (
            {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == 'nt' else {'start_new_session': True}
        )
        with subprocess.Popen(
            [sys.executable, '-u', '-X', 'utf8', '-c', CLIENT_PORTAIL, *arguments],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            bufsize=0, **options,
        ) as processus:
            if recevoir_id is None:
                stdout, stderr = processus.communicate()
            else:
                premiere_ligne = processus.stderr.readline()
                if demande := id_reponse(premiere_ligne.decode('utf-8', errors='replace')):
                    recevoir_id(demande)
                stdout, stderr = processus.communicate()
                stderr = premiere_ligne + stderr
        return (
            processus.returncode,
            stdout.decode('utf-8', errors='replace'),
            stderr.decode('utf-8', errors='replace'),
        )


def prompt_fichier(chemin):
    if chemin is None:
        return PROMPT_I2V
    try:
        prompt = chemin.read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        raise ErreurVideo('Fichier de prompt illisible.', 10) from None
    if len(prompt) > 4000 or '\0' in prompt:
        raise ErreurVideo('Fichier de prompt invalide.', 10)
    return prompt or PROMPT_I2V


def soumettre(portail, args, numero, image, resolution, prompt, etat, chemin_etat):
    def enregistrer(demande):
        etat['demande'] = demande
        sauver_etat(chemin_etat, etat)

    with differer_interruption():
        enregistrer('')
        code, _, _ = portail.appeler(
            ['video.generer', '--session', 'vertia', '--sans-attente', '--timeout', '5',
             '--prompt=' + prompt, '--param', 'mode=i2v', f'image={image}',
             f'seed={args.seed + numero - 1}', f'images={args.images}', f'resolution={resolution}'],
            recevoir_id=enregistrer,
        )
        if not etat['demande']:
            if code in {8, 9, 10}:
                enregistrer(None)
            raise ErreurVideo(f'Segment {numero} — soumission sans identifiant.', code or 1)


def suivre(portail, numero, etat, chemin_etat, intervalle):
    demande = etat['demande']
    if not re.fullmatch(ID_DEMANDE, demande):
        raise ErreurVideo('Identifiant de demande invalide.')
    destination = chemin_etat.parent / f'segment_{numero:02d}_{demande}.mp4'
    while not destination.is_file():
        code, stdout, stderr = portail.appeler(['etat', demande])
        lignes = stderr.splitlines()
        if code == 0:
            for ligne in stdout.splitlines():
                chemin = Path(ligne)
                if chemin.is_absolute() and chemin.suffix.lower() == '.mp4' and chemin.is_file():
                    copier_atomiquement(chemin, destination)
                    break
            else:
                raise ErreurVideo(f'Segment {numero} — id={demande} — MP4 livré introuvable.')
            break
        if code != 2:
            if len(lignes) >= 2 and id_reponse(lignes[0]) == demande and lignes[1] in {
                'echec', 'annule', 'plafond',
            }:
                etat['demande'] = None
                sauver_etat(chemin_etat, etat)
            raise ErreurVideo(f'Segment {numero} — id={demande} — suivi arrêté.', code)
        print(f'Segment {numero} — id={demande} — en cours (code 2)', flush=True)
        time.sleep(intervalle)
    etat['videos'].append(str(destination))
    etat['demande'] = None
    sauver_etat(chemin_etat, etat)
    print(f'Segment {numero} — id={demande} — livré (code 0)', flush=True)


def preparer_image(media, precedente, dossier, inbox, numero):
    identite = sha256(str(dossier.resolve()).encode('utf-8')).hexdigest()
    nom = f'video_longue_{identite}_{numero:02d}.png'
    image = dossier / f'image_{numero:02d}.png'
    media.derniere_image(precedente, image)
    inbox.mkdir(parents=True, exist_ok=True)
    temporaire = inbox / ('.' + nom + '.tmp')
    try:
        shutil.copyfile(image, temporaire)
        temporaire.replace(inbox / nom)
    finally:
        temporaire.unlink(missing_ok=True)
    return nom


def executer(args, media, portail, data_dir, inbox, outbox):
    source = args.source.resolve()
    if not source.is_file():
        raise ErreurVideo('Source vidéo introuvable.', 10)
    dossier = data_dir / 'video_longue' / args.nom
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / 'video_longue.mp4'
    if source == sortie.resolve():
        raise ErreurVideo('La source et le résultat doivent être deux fichiers distincts.', 10)
    with verrouiller(dossier):
        chemin_etat = dossier / 'etat.json'
        prompt = prompt_fichier(args.prompt_fichier)
        reglages = dict(images=args.images, seed=args.seed, prompt_sha256=sha256(prompt.encode('utf-8')).hexdigest())
        etat = charger_etat(chemin_etat, source, reglages)
        format_source = media.format(source)
        resolution = '480x832' if format_source.hauteur > format_source.largeur else '832x480'
        while len(etat['videos']) < args.segments:
            numero = len(etat['videos']) + 1
            if etat['demande'] == '':
                raise ErreurVideo(f'Segment {numero} — soumission incertaine, identifiant manquant.')
            if etat['demande'] is None:
                precedente = Path(etat['videos'][-1]) if etat['videos'] else source
                nom_image = preparer_image(media, precedente, dossier, inbox, numero)
                soumettre(portail, args, numero, nom_image, resolution, prompt, etat, chemin_etat)
            suivre(portail, numero, etat, chemin_etat, args.intervalle)
        media.assembler([source, *map(Path, etat['videos'][:args.segments])], format_source, sortie)
        print(sortie.resolve(), flush=True)
        try:
            publication = (outbox / 'video_longue' / f'{args.nom}.mp4').absolute()
            publication.parent.mkdir(parents=True, exist_ok=True)
            copier_atomiquement(sortie, publication)
        except OSError:
            raise ErreurVideo('Échec de copie dans la galerie.') from None
    return publication


def main(argv=None, *, portail=None, chemins=None):
    try:
        args = arguments(argv)
        media = Media()
        dossiers = chemins if chemins is not None else chemins_portail()
        publication = executer(args, media, portail if portail is not None else Portail(), *dossiers)
        print(publication, flush=True)
        return 0
    except ErreurVideo as exc:
        print(f'{exc} Code {exc.code}.', file=sys.stderr)
        return exc.code
    except KeyboardInterrupt:
        print('Exécution interrompue. Code 130.', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, IndexError):
        print('Échec de lecture, de configuration ou d’écriture. Code 1.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
