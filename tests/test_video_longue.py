import json
import os
import re
import signal
import subprocess
from hashlib import sha256
from pathlib import Path

from PIL import Image
import pytest

from outils import video_longue


ID_1 = 'a' * 32
ID_2 = 'b' * 32
PROMPT_PRIVE = 'description confidentielle synthétique'
ERREUR_PRIVEE = 'trace confidentielle du portail simulé'


@pytest.fixture
def media():
    return video_longue.Media()


def clip(media, chemin, couleurs, taille='96x64', cadence=8, *, audio=False):
    entrees, filtres, pistes = [], [], []
    for indice, (couleur, images) in enumerate(couleurs):
        entrees.extend(('-f', 'lavfi', '-i', f'color={couleur}:s={taille}:r={cadence}'))
        piste = f'[c{indice}]'
        filtres.append(f'[{indice}:v]trim=end_frame={images}{piste}')
        pistes.append(piste)
    filtres.append(''.join(pistes) + f'concat=n={len(pistes)}:v=1:a=0[v]')
    if audio:
        entrees.extend(('-f', 'lavfi', '-i', 'sine=frequency=440'))
    options_audio = ('-map', f'{len(pistes)}:a', '-shortest') if audio else ('-an',)
    media.convertir(
        *entrees, '-filter_complex', ';'.join(filtres), '-map', '[v]', *options_audio,
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', chemin,
    )
    return chemin


def verifier_pixel(image, canal, point=None):
    with Image.open(image) as fichier:
        pixel = fichier.convert('RGB').getpixel(point or (fichier.width // 2, fichier.height // 2))
    assert pixel[canal] > 200
    assert all(valeur < 30 for indice, valeur in enumerate(pixel) if indice != canal)


class PortailSimule:
    def __init__(self, reponses, *, interruption=False, soumissions=None):
        self.reponses = {demande: iter(etats) for demande, etats in reponses.items()}
        self.interruption = interruption
        self.soumissions = iter(soumissions if soumissions is not None else reponses)
        self.nouvelles = []
        self.suivis = []

    def appeler(self, arguments, recevoir_id=None):
        if arguments[0] == 'video.generer':
            demande = next(self.soumissions)
            self.nouvelles.append(arguments)
            if self.interruption:
                signal.raise_signal(signal.SIGINT)
            recevoir_id(demande)
            return 2, '', f'id={demande}\n'
        assert arguments[0] == 'etat'
        demande = arguments[1]
        self.suivis.append(demande)
        code, etat, chemin = next(self.reponses[demande])
        stdout = f'{chemin.with_suffix(".json")}\n{chemin}\n' if chemin else ''
        return code, stdout, f'id={demande}\n{etat}\n{ERREUR_PRIVEE}\n'


@pytest.fixture
def projet(tmp_path, media):
    source = clip(media, tmp_path / 'source.mp4', [('blue', 3), ('red', 2)], audio=True)
    params = ['--source', str(source), '--segments', '2', '--nom', 'essai_01',
              '--seed', '41', '--images', '17', '--intervalle', '0.001']
    data_dir, inbox = tmp_path / 'portail_data', tmp_path / 'portail_inbox'
    dossier = data_dir / 'video_longue' / 'essai_01'
    return source, params, (data_dir, inbox, tmp_path / 'galerie'), dossier


def test_derniere_image_decodee(tmp_path, media):
    video = clip(media, tmp_path / 'clip.mp4', [('blue', 14), ('red', 1)])
    image = tmp_path / 'derniere.png'
    media.derniere_image(video, image)
    verifier_pixel(image, 0)


def test_deux_segments_et_assemblage_seul(tmp_path, projet, media, capsys):
    source, params, chemins, dossier = projet
    segment_1 = clip(media, tmp_path / 'livre_1.mp4', [('red', 1), ('lime', 3)])
    segment_2 = clip(media, tmp_path / 'livré 2.mp4', [('lime', 1), ('blue', 4)], taille='48x96')
    portail = PortailSimule({
        ID_1: [(2, 'actif', None), (0, 'livre', segment_1)],
        ID_2: [(0, 'livre', segment_2)],
    })
    prompt = tmp_path / 'description.txt'
    prompt.write_text(PROMPT_PRIVE, encoding='utf-8')
    params += ['--prompt-fichier', str(prompt)]
    assert video_longue.main(params, portail=portail, chemins=chemins) == 0
    assert portail.suivis == [ID_1, ID_1, ID_2]
    noms = []
    for numero, arguments in enumerate(portail.nouvelles):
        assert arguments[:4] == ['video.generer', '--session', 'vertia', '--sans-attente']
        assert '--prompt=' + PROMPT_PRIVE in arguments
        assert all(param in arguments for param in (
            'mode=i2v', f'seed={41 + numero}', 'images=17', 'resolution=832x480',
        ))
        nom = next(argument[6:] for argument in arguments if argument.startswith('image='))
        assert re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', nom) and '..' not in nom
        verifier_pixel(chemins[1] / nom, numero)
        noms.append(nom)
    assert len(set(noms)) == 2

    sortie = dossier / 'video_longue.mp4'
    publication = chemins[2] / 'video_longue' / 'essai_01.mp4'
    assert publication.read_bytes() == sortie.read_bytes()
    flux = media.sonder(
        sortie, 'stream=codec_name,width,height,pix_fmt,nb_read_frames,avg_frame_rate,duration',
        '-count_frames',
    )
    assert flux == {
        'codec_name': 'h264', 'width': 96, 'height': 64, 'pix_fmt': 'yuv420p',
        'nb_read_frames': '12', 'avg_frame_rate': '8/1', 'duration': '1.500000',
    }
    pistes = subprocess.run(
        [media.ffprobe, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', str(sortie)],
        check=True, capture_output=True,
    )
    assert json.loads(pistes.stdout)['streams'] == [{'codec_type': 'video'}]
    image = tmp_path / 'sortie.png'
    media.derniere_image(sortie, image)
    verifier_pixel(image, 2)
    with Image.open(image) as fichier:
        assert max(fichier.convert('RGB').getpixel((2, fichier.height // 2))) < 30

    etat = json.loads((dossier / 'etat.json').read_text(encoding='utf-8'))
    assert etat['empreinte_source'] == {'taille': source.stat().st_size, 'sha256': sha256(source.read_bytes()).hexdigest()}
    assert etat['reglages'] == {'seed': 41, 'images': 17, 'prompt_sha256': sha256(PROMPT_PRIVE.encode()).hexdigest()}
    for original, sauvegarde in zip((segment_1, segment_2), map(Path, etat['videos'])):
        assert sauvegarde.parent == dossier and sauvegarde.read_bytes() == original.read_bytes()
    sortie.unlink()
    publication.write_bytes(b'ancienne publication')
    segment_1.unlink()
    segment_2.rename(tmp_path / 'deplace.mp4')
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 0
    assert publication.read_bytes() == sortie.read_bytes() != b'ancienne publication'
    assert list(publication.parent.iterdir()) == [publication]
    capture = capsys.readouterr()
    assert capture.out.splitlines()[-2:] == [str(sortie), str(publication)]
    for prive in (PROMPT_PRIVE, ERREUR_PRIVEE):
        assert prive not in capture.out + capture.err
        assert prive not in (dossier / 'etat.json').read_text(encoding='utf-8')

    autre = clip(media, tmp_path / 'autre.mp4', [('red', 2)])
    params[1] = str(autre)
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 10
    assert capsys.readouterr().err == f'{video_longue.ERREUR_REPRISE} Code 10.\n'


def test_echec_publication_preserve_resultat_et_ancienne_copie(projet, tmp_path, media, monkeypatch, capsys):
    _, params, chemins, dossier = projet
    params[3] = '1'
    segment = clip(media, tmp_path / 'segment.mp4', [('red', 1), ('lime', 2)])
    portail = PortailSimule({ID_1: [(0, 'livre', segment)]})
    publication = chemins[2] / 'video_longue' / 'essai_01.mp4'
    publication.parent.mkdir(parents=True)
    publication.write_bytes(b'ancienne publication')
    sortie = dossier / 'video_longue.mp4'
    remplacer = Path.replace

    def refuser_publication(provisoire, destination):
        if destination == publication:
            assert provisoire.parent == publication.parent and provisoire.suffix == '.tmp'
            assert provisoire.read_bytes() == sortie.read_bytes()
            raise PermissionError(ERREUR_PRIVEE)
        return remplacer(provisoire, destination)

    with monkeypatch.context() as mutations:
        mutations.setattr(Path, 'replace', refuser_publication)
        assert video_longue.main(params, portail=portail, chemins=chemins) == 1
    capture = capsys.readouterr()
    assert capture.out.splitlines()[-1] == str(sortie)
    assert capture.err == 'Échec de copie dans la galerie. Code 1.\n'
    assert sortie.is_file()
    assert publication.read_bytes() == b'ancienne publication'
    assert list(publication.parent.iterdir()) == [publication]

    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 0
    assert publication.read_bytes() == sortie.read_bytes()


def test_chemins_portail_resout_le_dossier_de_publication(tmp_path, monkeypatch):
    monkeypatch.setattr(video_longue, 'ROOT', tmp_path)
    for variable in ('VERTIA_DATA_DIR', 'VERTIA_OUTPUTS_DIR', 'VERTIA_COMFY_DIR', 'VERTIA_ACESTEP_DIR'):
        monkeypatch.delenv(variable, raising=False)
    config = tmp_path / 'config' / 'chemins.toml'
    config.parent.mkdir()
    config.write_text('[dossiers]\ndata = "etat"\ninbox = "entree"\noutbox = "publication"\n', encoding='utf-8')
    assert video_longue.chemins_portail() == (tmp_path / 'etat', tmp_path / 'entree', tmp_path / 'publication')


@pytest.mark.parametrize('champ', ['source', 'taille', 'images', 'seed', 'prompt'])
def test_refuse_reprise_modifiee(projet, tmp_path, capsys, champ):
    source, params, chemins, dossier = projet
    prompt = tmp_path / 'prompt.txt'
    prompt.write_text(PROMPT_PRIVE, encoding='utf-8')
    params += ['--prompt-fichier', str(prompt)]
    portail = PortailSimule({ID_1: [(1, 'injoignable', None)]})
    assert video_longue.main(params, portail=portail, chemins=chemins) == 1
    capsys.readouterr()
    chemin_etat = dossier / 'etat.json'
    avant = chemin_etat.read_bytes()
    if champ == 'source':
        info = source.stat()
        with source.open('r+b') as fichier:
            premier = fichier.read(1)
            fichier.seek(0)
            fichier.write(bytes([premier[0] ^ 1]))
        os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns))
    elif champ == 'taille':
        with source.open('ab') as fichier:
            fichier.write(b'x')
    elif champ == 'prompt':
        prompt.write_text('description modifiée', encoding='utf-8')
    else:
        params[params.index('--' + champ) + 1] = '21' if champ == 'images' else '42'
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 10
    assert capsys.readouterr().err == f'{video_longue.ERREUR_REPRISE} Code 10.\n'
    assert chemin_etat.read_bytes() == avant


def test_migre_ancien_etat_et_reprend_depuis_la_copie(projet, tmp_path, media):
    source, params, chemins, dossier = projet
    segment_1 = clip(media, tmp_path / 'livre_1.mp4', [('red', 1), ('lime', 2)])
    segment_2 = clip(media, tmp_path / 'livre_2.mp4', [('lime', 1), ('blue', 2)])
    dossier.mkdir(parents=True)
    chemin_etat = dossier / 'etat.json'
    chemin_etat.write_text(json.dumps({
        'source': str(source), 'videos': [str(segment_1)], 'demande': None,
    }), encoding='utf-8')
    params[3] = '1'
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 0
    etat = json.loads(chemin_etat.read_text(encoding='utf-8'))
    assert 'empreinte_source' in etat and 'reglages' in etat
    sauvegarde, = map(Path, etat['videos'])
    assert sauvegarde.parent == dossier and sauvegarde.read_bytes() == segment_1.read_bytes()
    segment_1.unlink()

    params[3] = '2'
    portail = PortailSimule({ID_2: [(0, 'livre', segment_2)]})
    assert video_longue.main(params, portail=portail, chemins=chemins) == 0
    assert 'seed=42' in portail.nouvelles[0]
    image = chemins[1] / next(arg[6:] for arg in portail.nouvelles[0] if arg.startswith('image='))
    verifier_pixel(image, 1)


def test_reprise_apres_copie_et_avant_validation(projet, tmp_path, media, monkeypatch):
    _, params, chemins, dossier = projet
    params[3] = '1'
    segment = clip(media, tmp_path / 'livre.mp4', [('red', 1), ('lime', 2)])
    portail = PortailSimule({ID_1: [(0, 'livre', segment)]})
    sauver_etat = video_longue.sauver_etat

    def interruption(chemin, etat):
        if etat['videos']:
            assert Path(etat['videos'][0]).read_bytes() == segment.read_bytes()
            raise KeyboardInterrupt
        sauver_etat(chemin, etat)

    with monkeypatch.context() as mutations:
        mutations.setattr(video_longue, 'sauver_etat', interruption)
        assert video_longue.main(params, portail=portail, chemins=chemins) == 130
    chemin_etat = dossier / 'etat.json'
    assert json.loads(chemin_etat.read_text(encoding='utf-8'))['demande'] == ID_1
    segment.unlink()
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 0
    assert json.loads(chemin_etat.read_text(encoding='utf-8'))['demande'] is None


def test_reprise_apres_interruption(projet, tmp_path, media, capsys):
    _, params, chemins, dossier = projet
    segment_1 = clip(media, tmp_path / 'segment_1.mp4', [('red', 1), ('lime', 2)])
    segment_2 = clip(media, tmp_path / 'segment_2.mp4', [('lime', 1), ('blue', 2)])
    portail = PortailSimule({}, interruption=True, soumissions=[ID_1])
    assert video_longue.main(params, portail=portail, chemins=chemins) == 130
    assert json.loads((dossier / 'etat.json').read_text(encoding='utf-8'))['demande'] == ID_1

    portail = PortailSimule({
        ID_1: [(0, 'livre', segment_1)], ID_2: [(0, 'livre', segment_2)],
    }, soumissions=[ID_2])
    assert video_longue.main(params, portail=portail, chemins=chemins) == 0
    assert portail.suivis == [ID_1, ID_2]
    assert len(portail.nouvelles) == 1
    assert 'seed=42' in portail.nouvelles[0]
    assert 'Code 130' in capsys.readouterr().err


@pytest.mark.parametrize(('etat', 'code'), [('echec', 6), ('annule', 1)])
def test_demande_terminee_relancee(projet, tmp_path, media, capsys, etat, code):
    _, params, chemins, dossier = projet
    params[3] = '1'
    portail = PortailSimule({ID_1: [(code, etat, None)]})
    assert video_longue.main(params, portail=portail, chemins=chemins) == code
    assert not (dossier / 'video_longue.mp4').exists()
    capture = capsys.readouterr()
    assert ERREUR_PRIVEE not in capture.out + capture.err
    assert f'id={ID_1}' in capture.err and f'Code {code}' in capture.err

    segment = clip(media, tmp_path / 'livre.mp4', [('red', 1), ('lime', 2)])
    portail = PortailSimule({ID_2: [(0, 'livre', segment)]})
    assert video_longue.main(params, portail=portail, chemins=chemins) == 0
    assert portail.suivis == [ID_2]


def test_suivi_injoignable_conserve_id(projet, capsys):
    _, params, chemins, dossier = projet
    portail = PortailSimule({ID_1: [(1, ERREUR_PRIVEE, None)]})
    assert video_longue.main(params, portail=portail, chemins=chemins) == 1
    assert json.loads((dossier / 'etat.json').read_text(encoding='utf-8'))['demande'] == ID_1
    assert ERREUR_PRIVEE not in capsys.readouterr().err


def test_soumission_sans_reponse_bloque_doublon(projet, monkeypatch, capfd):
    _, params, chemins, dossier = projet
    script = (
        "import sys\nprint('id=', file=sys.stderr)\n"
        f"print({ERREUR_PRIVEE!r}, file=sys.stderr)\n"
        "assert any(arg.startswith('--prompt=') for arg in sys.argv)\n"
        "raise SystemExit(1)\n"
    )
    monkeypatch.setattr(video_longue, 'CLIENT_PORTAIL', script)
    assert video_longue.main(params, portail=video_longue.Portail(), chemins=chemins) == 1
    assert json.loads((dossier / 'etat.json').read_text(encoding='utf-8'))['demande'] == ''
    assert video_longue.main(params, portail=PortailSimule({}), chemins=chemins) == 1
    capture = capfd.readouterr()
    assert 'soumission incertaine' in capture.err
    assert ERREUR_PRIVEE not in capture.out + capture.err
    assert video_longue.PROMPT_I2V not in capture.out + capture.err


def test_capture_sous_processus(monkeypatch):
    monkeypatch.setattr(
        video_longue, 'CLIENT_PORTAIL',
        f"import sys\nprint('id={ID_1}', file=sys.stderr)\n"
        f"print({ERREUR_PRIVEE!r}, file=sys.stderr)\nprint('résultat.mp4')\nraise SystemExit(2)",
    )
    identifiants = []
    code, stdout, stderr = video_longue.Portail().appeler(['video.generer'], identifiants.append)
    assert identifiants == [ID_1]
    assert code == 2 and stdout.splitlines() == ['résultat.mp4']
    assert stderr.splitlines() == [f'id={ID_1}', ERREUR_PRIVEE]


def test_cadence_et_raccord_court(tmp_path, media):
    source = clip(media, tmp_path / 'portrait.mp4', [('red', 4)], taille='64x96')
    segment_1 = clip(media, tmp_path / 'suite_1.mp4', [('red', 1), ('blue', 2)], cadence=16)
    segment_2 = clip(media, tmp_path / 'suite_2.mp4', [('blue', 1), ('lime', 2)])
    portail = PortailSimule({ID_1: [(0, 'livre', segment_1)], ID_2: [(0, 'livre', segment_2)]})
    data_dir = tmp_path / 'portail_data'
    assert video_longue.main(
        ['--source', str(source), '--segments', '2', '--nom', 'portrait'],
        portail=portail, chemins=(data_dir, tmp_path / 'portail_inbox', tmp_path / 'galerie'),
    ) == 0
    assert all('resolution=480x832' in arguments for arguments in portail.nouvelles)
    sortie = data_dir / 'video_longue' / 'portrait' / 'video_longue.mp4'
    flux = media.sonder(sortie, 'stream=width,height,avg_frame_rate,nb_read_frames,duration', '-count_frames')
    assert flux == {
        'width': 64, 'height': 96, 'avg_frame_rate': '8/1', 'nb_read_frames': '7',
        'duration': '0.875000',
    }


def test_erreur_ffmpeg_masquee(tmp_path, media, monkeypatch, capsys):
    chemin = tmp_path / 'source.mp4'
    chemin.touch()
    monkeypatch.setattr(
        video_longue.subprocess, 'run',
        lambda *a, **kw: subprocess.CompletedProcess(a, 12, b'', ERREUR_PRIVEE.encode()),
    )
    with pytest.raises(video_longue.ErreurVideo, match='^Échec de ffmpeg\\.$') as erreur:
        media.convertir('-i', chemin)
    assert erreur.value.code == 12
    assert ERREUR_PRIVEE not in str(erreur.value) + capsys.readouterr().err
