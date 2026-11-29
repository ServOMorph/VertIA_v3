"""Rendu CPU en flux du montage, puis contrôle du MP4 avant publication."""

from contextlib import ExitStack, contextmanager
from fractions import Fraction
from math import ceil
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter

import soundfile as sf
from PIL import Image, ImageChops, ImageEnhance, ImageOps

from .analyse import ANALYSE
from .controles import VIGNETTE, controle_eclairs, lire_controle, sonder, verifier
from .effets import EFFETS, Effets, douceur, preparer_effets, zoomer
from .etapes import STYLE, sauver_png
from .montage import MONTAGE, preparer_montage, recouvrement
from .musique import MUSIQUE
from .plans import CADENCE, CADENCE_SOURCE, EPSILON, lire_json
from .projet import ErreurClip, ecrire_json
from .titrage import TITRAGE, Titrage, preparer_titrage
from .visuels import ouvrir_png


INTERPOLATIONS = ('repetition', 'mouvement')
TAILLE = (1080, 1920)
PALETTE = ('#e5a15c', '#fce1a3', '#9fb9e0')


@contextmanager
def processus(arguments, dossier, *, entree=False):
    commande = ['ffmpeg', '-v', 'error', '-nostdin', '-xerror', '-filter_threads', '2', *arguments]
    with TemporaryFile(dir=dossier) as erreurs:
        try:
            proc = subprocess.Popen(commande, stderr=erreurs,
                                    stdin=subprocess.PIPE if entree else subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL if entree else subprocess.PIPE)
        except FileNotFoundError:
            raise ErreurClip('Exécutable ffmpeg introuvable.') from None
        try:
            yield proc, erreurs
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            try:
                (proc.stdin if entree else proc.stdout).close()
            except BrokenPipeError:
                pass


def verifier_processus(proc, erreurs, operation):
    if proc.wait():
        erreurs.seek(0)
        diagnostic = erreurs.read(4096).decode('utf-8', 'replace').strip()
        raise ErreurClip(f'Échec FFmpeg pendant {operation}. {diagnostic}', 1)


class SourceVideo:
    def __init__(self, proc, erreurs, taille, cadence, n):
        self.proc, self.erreurs = proc, erreurs
        self.taille, self.cadence, self.n = taille, cadence, n
        self.octets = taille[0] * taille[1] * 3
        self.index = -1
        self.derniere = None
        self.fin = False
        self.figes = 0
        self.retard = 0

    def image(self, t, *, brouillon):
        cible = int(max(0, t) * self.cadence + EPSILON)
        while self.index < cible and not self.fin:
            donnees = self.proc.stdout.read(self.octets)
            if not donnees:
                verifier_processus(self.proc, self.erreurs, f'la lecture du plan {self.n}')
                self.fin = True
                break
            if len(donnees) != self.octets:
                raise ErreurClip(f'Image incomplète dans la vidéo du plan {self.n}.', 1)
            self.derniere = donnees
            self.index += 1
        if self.derniere is None:
            raise ErreurClip(f'La vidéo du plan {self.n} ne contient aucune image.')
        if cible > self.index:
            retard = ceil((cible - self.index) * CADENCE_SOURCE / self.cadence)
            self.figes += 1
            self.retard = max(self.retard, retard)
            if retard > 3 and not brouillon:
                raise ErreurClip(f'Vidéo trop courte pour le plan {self.n} (plus de 3 images source figées).')
        return Image.frombytes('RGB', self.taille, self.derniere)


class SourceImage:
    def __init__(self, image, duree):
        self.fond, self.duree = image, duree

    def image(self, t, *, brouillon):
        return zoomer(self.fond, 1 + 0.075 * douceur(t / self.duree))


@contextmanager
def ouvrir_source(projet, plan, taille, interpolation, dossier):
    chemin = projet.chemin(plan['source'])
    if not plan['video']:
        if not chemin.is_file():
            raise ErreurClip(f'Image de départ manquante pour le plan {plan["n"]}.')
        with ouvrir_png(chemin) as originale:
            image = ImageOps.fit(originale.convert('RGB'), taille, Image.Resampling.LANCZOS)
        duree = plan['fin'] + recouvrement(plan['sortie']) - plan['debut_source']
        yield SourceImage(ImageEnhance.Sharpness(image).enhance(1.12), duree)
        return

    largeur, hauteur = taille
    filtres = []
    cadence = CADENCE_SOURCE
    flux = next((f for f in sonder(chemin)['streams'] if f['codec_type'] == 'video'), {})
    if Fraction(flux.get('avg_frame_rate', '0/1')) != cadence:
        raise ErreurClip(f'La vidéo du plan {plan["n"]} doit être à {cadence} images/s.')
    if interpolation == 'mouvement':
        try:
            images = int(flux['nb_frames'])
        except (ValueError, KeyError):
            raise ErreurClip(f'Nombre d’images illisible dans la vidéo du plan {plan["n"]}.') from None
        if images < 2:
            raise ErreurClip(f'La vidéo du plan {plan["n"]} est trop courte pour l’interpolation.')
        cadence = CADENCE
        # Les deux clones alimentent la fenêtre du filtre. Ils sont exclus de sa sortie.
        filtres += ['tpad=stop_mode=clone:stop=2', f'minterpolate=fps={cadence}',
                    f'trim=end_frame={2 * images - 1}']
    filtres += [f'scale={largeur}:{hauteur}:flags=lanczos:force_original_aspect_ratio=increase:'
                'force_divisible_by=2', f'crop={largeur}:{hauteur}', 'unsharp=5:5:0.22']
    arguments = ['-threads', '2', '-i', str(chemin), '-map', '0:v:0', '-an',
                 '-vf', ','.join(filtres), '-fps_mode', 'passthrough',
                 '-pix_fmt', 'rgb24', '-threads', '2', '-f', 'rawvideo', '-']
    with processus(arguments, dossier) as (proc, erreurs):
        yield SourceVideo(proc, erreurs, taille, cadence, plan['n'])


def transition(sortante, entrante, type_, p):
    if type_ == 'glissement':
        hauteur = sortante.height
        y = round(hauteur * p)
        image = Image.new('RGB', sortante.size)
        image.paste(sortante, (0, -y))
        image.paste(entrante, (0, hauteur - y))
        return image
    if type_ == 'zoom':
        sortante = zoomer(sortante, 1 + 0.18 * p)
        # Un zoom initial sur l'entrant s'ouvre vers son cadrage définitif.
        entrante = zoomer(entrante, 1 + 0.12 * (1 - p))
    return Image.blend(sortante, entrante, p)


class Composition:
    def __init__(self, projet, montage, taille, interpolation, brouillon, dossier):
        self.projet = projet
        self.plans = montage['plans']
        self.coupes = montage['coupes']
        self.taille, self.interpolation, self.brouillon, self.dossier = taille, interpolation, brouillon, dossier
        self.sources = {}
        self.j = 0
        self.images_coupes = {}
        self.figes = {}

    def fermer(self, j):
        pile, source = self.sources.pop(j)
        if isinstance(source, SourceVideo) and source.figes:
            self.figes[str(source.n)] = dict(images=source.figes, retard_source=source.retard)
        pile.close()

    def lire(self, j, t):
        plan = self.plans[j]
        if j not in self.sources:
            with ExitStack() as pile:
                source = pile.enter_context(ouvrir_source(self.projet, plan, self.taille,
                                                          self.interpolation, self.dossier))
                self.sources[j] = pile.pop_all(), source
        return self.sources[j][1].image(t - plan['debut_source'], brouillon=self.brouillon)

    def image(self, i, t, effets):
        while self.j < len(self.coupes):
            coupe = self.coupes[self.j]
            plan = self.plans[self.j]
            demi = recouvrement(plan['sortie'])
            if i >= coupe['image']:
                self.images_coupes.setdefault(plan['n'], i)
            if (demi and t < coupe['t'] + demi) or i < coupe['image']:
                break
            if self.j in self.sources:
                self.fermer(self.j)
            self.j += 1
        j = self.j
        plan = self.plans[j]
        image = self.lire(j, t)
        if effets:
            image = effets.recadrer(image, plan['n'])
        demi = recouvrement(plan['sortie'])
        if demi and t >= plan['fin'] - demi:
            p = douceur((t - plan['fin'] + demi) / (2 * demi))
            entrante = self.lire(j + 1, t)
            if effets:
                entrante = effets.recadrer(entrante, self.plans[j + 1]['n'])
            image = transition(image, entrante, plan['sortie']['type'], p)
        if effets:
            a, b, p = self.melange_effets(j, t)
            image = effets.appliquer(image, i, t, a, b, p)
        return image

    def melange_effets(self, j, t):
        for k in (j - 1, j):
            if 0 <= k < len(self.coupes):
                plan = self.plans[k]
                t_coupe = plan['fin']
                rayon = recouvrement(plan['sortie']) or 0.08
                if abs(t - t_coupe) <= rayon:
                    return plan['n'], self.plans[k + 1]['n'], douceur((t - t_coupe + rayon) / (2 * rayon))
        return self.plans[j]['n'], None, 0

    def fermer_sources(self):
        for j in tuple(self.sources):
            self.fermer(j)


def eclairer(image, force):
    """Éclair chaud : amplifie les lumières sans voiler les ombres de gris."""
    vive = ImageEnhance.Brightness(image).enhance(1 + 1.3 * force)
    voile = tuple(round(teinte * 0.24 * force) for teinte in (255, 214, 160))
    return ImageChops.add(vive, Image.new('RGB', image.size, voile))


def encoder(chemin, musique, taille, total, duree, montage, effets, titrage, composition, eclairs):
    noir = Image.new('RGB', taille)
    entree, sortie = (montage[cle]['duree_s'] for cle in ('entree', 'sortie'))
    largeur, hauteur = taille
    arguments = ['-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size', f'{largeur}x{hauteur}',
                 '-framerate', str(CADENCE), '-i', '-', '-i', str(musique),
                 '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'libx264', '-threads', '4',
                 '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
                 '-c:a', 'aac', '-b:a', '192k', str(chemin)]
    prochain = iter(eclairs)
    flash, dernier = next(prochain, total), -CADENCE
    with processus(arguments, chemin.parent, entree=True) as (proc, erreurs):
        try:
            for i in range(total):
                t = i / CADENCE
                image = composition.image(i, t, effets)
                if i == flash:
                    dernier, flash = flash, next(prochain, total)
                ecart = (i - dernier) / CADENCE
                if ecart < 0.25:
                    image = eclairer(image, douceur(1 - ecart / 0.25))
                image = titrage.appliquer(image, t)
                opacite = min(douceur(t / entree) if entree else 1,
                              douceur((duree - t) / sortie) if sortie else 1)
                if opacite < 1:
                    image = Image.blend(noir, image, opacite)
                proc.stdin.write(image.tobytes())
            proc.stdin.close()
        except BrokenPipeError:
            verifier_processus(proc, erreurs, 'l’encodage')
            raise ErreurClip('Le tube de l’encodeur FFmpeg s’est fermé.', 1) from None
        verifier_processus(proc, erreurs, 'l’encodage')


def rapport_coupes(composition, total):
    resultat = []
    for coupe in composition.coupes:
        i = composition.images_coupes.get(coupe['plan'])
        if i is not None and i >= total:
            i = None
        t = None if i is None else i / CADENCE
        repere = coupe['repere']
        resultat.append(dict(coupe, image_rendue=i, t_rendu=t,
                             ecart_grille_ms=None if t is None else round((t - coupe['t']) * 1000, 6),
                             ecart_musical_rendu_ms=None if t is None or repere is None
                             else round((t - repere['t']) * 1000, 6)))
    return resultat


def exporter(projet, *, brouillon=False, interpolation='repetition', sans_effets=False,
             taille=TAILLE, repli_polices=False):
    if interpolation not in INTERPOLATIONS:
        raise ErreurClip('Mode d’interpolation invalide.')
    if len(taille) != 2 or any(type(d) is not int or d < 32 or d % 2 for d in taille):
        raise ErreurClip('Les dimensions d’export doivent être paires et mesurer au moins 32 pixels.')
    if not brouillon:
        projet.exiger_parents('export')

    musique = projet.chemin(MUSIQUE)
    try:
        info = sf.info(musique)
        duree = info.frames / info.samplerate
    except (sf.SoundFileError, OSError, ZeroDivisionError):
        raise ErreurClip('Le morceau choisi est introuvable ou illisible.') from None
    total = round(duree * CADENCE)
    analyse = lire_json(projet.chemin(ANALYSE))
    if abs(analyse['duree_s'] - duree) > 1 / CADENCE:
        raise ErreurClip('La durée de l’analyse diffère de celle du morceau.')
    if brouillon:
        montage = preparer_montage(projet, analyse, brouillon=True)
        effet = preparer_effets(montage['plans'])
        document_titre = preparer_titrage(projet.reglages, duree, modele_images=projet.modele_images)
    else:
        montage = lire_json(projet.chemin(MONTAGE))
        effet = lire_json(projet.chemin(EFFETS))
        document_titre = preparer_titrage(projet.reglages, duree, lire_json(projet.chemin(TITRAGE)))
    style = projet.chemin(STYLE)
    palette = lire_json(style)['palette'] if style.is_file() else PALETTE
    effets = None if sans_effets else Effets(effet, analyse, palette, taille, projet.reglages['graine'])
    titrage = Titrage(document_titre, taille, duree, repli=repli_polices)
    eclairs, exces = controle_eclairs(montage['coupes'])

    nom = projet.donnees['nom']
    dossier = '13_export/brouillon' if brouillon and nom == 'brouillon' else '13_export'
    video = f'{dossier}/{"brouillon" if brouillon else nom}.mp4'
    suffixe = '_brouillon' if brouillon else ''
    rapport = f'{dossier}/rapport_controle{suffixe}.json'
    planche = f'{dossier}/planche_controle{suffixe}.png'
    destination = projet.chemin(video)
    destination.parent.mkdir(parents=True, exist_ok=True)

    debut = perf_counter()
    with TemporaryDirectory(dir=destination.parent) as temporaire:
        temp = Path(temporaire) / 'rendu.mp4'
        composition = Composition(projet, montage, taille, interpolation, brouillon, temp.parent)
        try:
            encoder(temp, musique, taille, total, duree, montage, effets, titrage, composition, eclairs)
        finally:
            composition.fermer_sources()
        decalages = rapport_coupes(composition, total)
        arguments = ['-threads', '2', '-i', str(temp), '-map', '0:v:0', '-an',
                     '-vf', f'scale={VIGNETTE[0]}:{VIGNETTE[1]}:flags=area', '-pix_fmt', 'rgb24',
                     '-threads', '2', '-f', 'rawvideo', '-']
        with processus(arguments, temp.parent) as (proc, erreurs):
            apercu, nombre, noires = lire_controle(
                proc.stdout, [c['image_rendue'] for c in decalages if c['image_rendue'] is not None],
                total, montage['entree']['duree_s'], montage['sortie']['duree_s'], duree,
                repli=repli_polices)
            verifier_processus(proc, erreurs, 'le contrôle du MP4')
        controle = verifier(temp, taille, total, duree, nombre, noires, decalages, eclairs, exces,
                            montage['plans_sans_video'], composition.figes)
        controle['rendu_s'] = round(perf_counter() - debut, 3)
        sauver_png(apercu, projet.chemin(planche))
        ecrire_json(projet.chemin(rapport), controle)
        if not brouillon and not controle['valide']:
            if projet.actualiser():
                projet.sauver()
            raise ErreurClip('Export bloqué. ' + ' '.join(controle['erreurs']))
        temp.replace(destination)

    if not brouillon:
        projet.choix['export'] = dict(interpolation=interpolation, sans_effets=sans_effets, taille=list(taille),
                                     cadence=CADENCE, crf=18, debit_audio_kbit=192, repli_polices=repli_polices)
        projet.terminer('export', [video, rapport, planche])
    return destination
