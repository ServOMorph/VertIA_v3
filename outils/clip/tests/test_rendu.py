import subprocess

import numpy as np
from PIL import Image
import pytest

from outils.clip.analyse import ANALYSE
from outils.clip.cli import main
from outils.clip.controles import controle_eclairs, sonder
from outils.clip.effets import REGISTRE, Effets
from outils.clip.etapes import STYLE, police
from outils.clip.montage import MONTAGE
from outils.clip.musique import MUSIQUE
from outils.clip.plans import PLANS, lire_json
from outils.clip.projet import ErreurClip, Projet, ecrire_json, regler
from outils.clip.rendu import exporter, ouvrir_source, transition
from outils.clip.titrage import Titrage, preparer_titrage
from outils.clip.visuels import relatif_media


NOM = 'synthetique'
TAILLE = (108, 192)
DUREE = 4.01
COUPE = 2.013
ANALYSE_TEST = dict(duree_s=DUREE, temps=[{'t': 2.010}], attaques=[{'t': 1.0}],
                    sections=[], evenements=[{'t': 1.0, 'type': 'montee'}],
                    energie={'pas_s': 1, 'valeurs': [0.2, 0.8, 0.9, 0.5, 0.1]})


def ffmpeg(*arguments):
    return subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-filter_threads', '1', *map(str, arguments)],
                          capture_output=True, check=True).stdout


def video(chemin, couleur, images=41, taille='112x192'):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg('-f', 'lavfi', '-i', f'color={couleur}:s={taille}:r=16', '-frames:v', images,
           '-threads', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', chemin)


def preparer_projet(*, videos=True, transition_='coupe', couleurs=('red', 'blue'), images=(41, 41),
                    taille_video='112x192'):
    reglages = regler('Été boréal', 'Couleurs et ondes', 10, 'auto', 42)
    with Projet.ouvrir(NOM, reglages=reglages) as projet:
        source = projet.chemin(MUSIQUE)
        source.parent.mkdir(parents=True)
        ffmpeg('-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={DUREE}',
               '-c:a', 'pcm_s16le', source)
        ecrire_json(projet.chemin(ANALYSE), ANALYSE_TEST)
        ecrire_json(projet.chemin(STYLE), {'palette': ['#ffdcad', '#f3c283', '#9bc1ea']})
        plans = [dict(n=n, debut=debut, fin=fin, description=f'Plan {n}', effets=[])
                 for n, (debut, fin) in enumerate(((0, COUPE), (COUPE, DUREE)), 1)]
        duree_transition = 0.5 if transition_ in ('fondu', 'glissement', 'zoom') else 0
        plans[0]['transition'] = dict(type=transition_, duree_s=duree_transition)
        noir = dict(type='fondu_noir', duree_s=0.25)
        ecrire_json(projet.chemin(PLANS), dict(version=1, duree_s=DUREE, entree=noir, sortie=noir, plans=plans))
        for etape, fichiers in [('script', []), ('style', [STYLE]), ('musique', [MUSIQUE]),
                                ('analyse', [ANALYSE]), ('plans', [PLANS]), ('prompts', [])]:
            projet.terminer(etape, fichiers)
        chemins_videos = []
        for n, (couleur, nombre) in enumerate(zip(couleurs, images), 1):
            png = projet.chemin(relatif_media('images', n))
            png.parent.mkdir(exist_ok=True)
            image = Image.new('RGB', (112, 192), couleur)
            image.paste('white', (8, 35, 22, 170))
            image.save(png)
            if videos:
                relatif = relatif_media('videos', n)
                video(projet.chemin(relatif), couleur, nombre, taille_video)
                chemins_videos.append(relatif)
        if videos:
            projet.terminer('images')
            projet.terminer('videos', chemins_videos)
    return projet.dossier


def preparer_export():
    for etape in ('montage', 'effets', 'titrage'):
        assert main([etape, NOM]) == 0


def decodage(chemin, taille=TAILLE):
    w, h = taille
    donnees = ffmpeg('-i', chemin, '-an', '-threads', '2', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-')
    return np.frombuffer(donnees, dtype=np.uint8).reshape(-1, h, w, 3)


@pytest.mark.parametrize('interpolation', ['repetition', 'mouvement'])
def test_export_et_position_de_coupe(espace, interpolation):
    dossier = preparer_projet(transition_='coupe')
    preparer_export()
    montage = lire_json(dossier / MONTAGE)
    assert montage['plans'][1]['debut_source'] == COUPE
    assert montage['coupes'][0]['ecart_musical_ms'] == 3
    with Projet.ouvrir(NOM) as projet:
        chemin = exporter(projet, interpolation=interpolation, taille=TAILLE, sans_effets=True, repli_polices=True)
        etape = projet.etapes['export']
        assert etape['etat'] == 'fait'
        projet.choix['export']['sans_effets'] = False
        assert projet.empreinte_entrees('export') != etape['entrees']
    rapport = lire_json(chemin.with_name('rapport_controle.json'))
    assert rapport['valide'] and rapport['images'] == round(DUREE * 32)
    assert rapport['niveau_sonore']['lufs'] < 0 and rapport['niveau_sonore']['pic_dbtp'] < 0
    flux = sonder(chemin)['streams']
    assert [(f['codec_name'], f['codec_type']) for f in flux] == [('h264', 'video'), ('aac', 'audio')]
    assert flux[0]['pix_fmt'] == 'yuv420p'
    pixels = decodage(chemin)[:, 166, 60, :]
    premiere_bleue = np.flatnonzero((pixels[:, 2] > 100) & (pixels[:, 0] < 40))[0]
    assert premiere_bleue == rapport['coupes'][0]['image_rendue'] == 65
    assert rapport['coupes'][0]['ecart_grille_ms'] == pytest.approx((premiere_bleue / 32 - COUPE) * 1000)
    assert rapport['coupes'][0]['ecart_musical_rendu_ms'] == pytest.approx(21.25)
    assert np.max(pixels[0]) < 10 and np.max(pixels[-1]) < 20
    with Image.open(chemin.with_name('planche_controle.png')) as planche:
        assert planche.size == (400, 188)
    video(dossier / relatif_media('videos', 1), 'green')
    with Projet.ouvrir(NOM) as projet:
        assert all(projet.etapes[e]['etat'] == 'perime' for e in ('videos', 'montage', 'effets', 'export'))


@pytest.mark.parametrize('type_', ['fondu', 'glissement', 'zoom', 'eclair'])
def test_transitions_dans_mp4(espace, type_):
    preparer_projet(transition_=type_)
    preparer_export()
    with Projet.ouvrir(NOM) as projet:
        chemin = exporter(projet, taille=TAILLE, sans_effets=True, repli_polices=True)
    images = decodage(chemin)
    i = 65
    if type_ == 'eclair':
        assert images[i, 166, 60, 1] > 45
        assert images[i + 8, 166, 60, 1] < 20
    elif type_ == 'glissement':
        assert images[i, 28, 60, 0] > 200
        assert images[i, 166, 60, 2] > 200
    else:
        rouge, _, bleu = images[i, 166, 60]
        assert 70 < rouge < 180 and 70 < bleu < 180
    if type_ == 'zoom':
        texture = Image.effect_noise((60, 100), 35).convert('RGB')
        assert transition(texture, texture, 'zoom', 0.5).tobytes() != texture.tobytes()


@pytest.mark.parametrize('nom', REGISTRE)
def test_effet_visible_et_deterministe(nom):
    n, h = TAILLE
    x, y = np.meshgrid(np.arange(n), np.arange(h))
    image = Image.fromarray(np.stack([100 + x, 50 + y, 100 + y // 2], axis=-1).astype(np.uint8))
    config = {'global': [{'nom': effet, 'intensite': float(effet == nom)} for effet in REGISTRE], 'plans': {'1': []}}
    args = (config, ANALYSE_TEST, ['#ffd4a6', '#ffffff'], TAILLE, 22)
    a = Effets(*args).appliquer(image, 32, 1, 1)
    b = Effets(*args).appliquer(image, 32, 1, 1)
    assert a.tobytes() != image.tobytes()
    assert a.tobytes() == b.tobytes()


def test_effet_inconnu(espace, capsys):
    dossier = preparer_projet()
    assert main(['montage', NOM]) == 0
    config = dossier / 'effets_inconnus.json'
    ecrire_json(config, {'global': [{'nom': 'absent', 'intensite': 0.5}]})
    assert main(['effets', NOM, '--fichier', str(config)]) == 10
    assert 'Effet inconnu' in capsys.readouterr().err


def test_interpolation_ajoute_une_image_de_mouvement(espace):
    reglages = regler('Test', 'Mouvement', 10, 'auto', 0)
    with Projet.ouvrir(NOM, reglages=reglages) as projet:
        plan = dict(source='mobile.mp4', n=1, video=True)
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=112x192:r=16:d=1', '-c:v', 'libx264',
               '-threads', '2', projet.chemin(plan['source']))
        trames = {}
        for interpolation in ('repetition', 'mouvement'):
            with ouvrir_source(projet, plan, TAILLE, interpolation, espace) as source:
                trames[interpolation] = [source.image(i / 32, brouillon=False).tobytes() for i in range(3)]
        assert trames['repetition'][0] == trames['repetition'][1] != trames['repetition'][2]
        assert len(set(trames['mouvement'])) == 3


def test_titre_et_credits_dans_la_zone_sure(monkeypatch, espace):
    donnees = preparer_titrage({'titre': 'Été boréal'}, 10, {
        'sous_titre': 'À travers la lumière',
        'credits': ['Création et réalisation ' + str(n) for n in range(12)],
    })
    monkeypatch.setenv('VERTIA_CLIP_POLICES', str(espace / 'absentes'))
    with pytest.raises(ErreurClip, match='Police « Inter » absente'):
        police('Inter', 12)
    titrage = Titrage(donnees, TAILLE, 10, repli=True)
    for t in (2, 8):
        boite = titrage.appliquer(Image.new('RGB', TAILLE), t).getbbox()
        assert boite is not None
        x, y, droit, bas = boite
        assert x >= 0.08 * TAILLE[0] and droit <= 0.92 * TAILLE[0]
        assert y >= 0.14 * TAILLE[1] and bas <= 0.8 * TAILLE[1]


def test_brouillon_cli_sans_videos_et_sans_etat(espace, monkeypatch):
    import outils.clip.rendu as rendu

    dossier = preparer_projet(videos=False)
    initial = (dossier / 'projet.json').read_bytes()
    exporter_original = rendu.exporter

    def exporter_test(projet, **options):
        return exporter_original(projet, taille=TAILLE, repli_polices=True, **options)

    monkeypatch.setattr(rendu, 'exporter', exporter_test)
    assert main(['export', NOM, '--brouillon', '--sans-effets']) == 0
    assert (dossier / 'projet.json').read_bytes() == initial
    rep = dossier / '13_export'
    rapport = lire_json(rep / 'rapport_controle_brouillon.json')
    assert rapport['plans_sans_video'] == [1, 2]
    assert not rapport['valide'] and rapport['audio']
    images = decodage(rep / 'brouillon.mp4')
    assert not np.array_equal(images[10, :, :30, :], images[50, :, :30, :])


def test_video_courte_signalee_dans_les_controles(espace):
    preparer_projet(images=(17, 41))
    preparer_export()
    with Projet.ouvrir(NOM) as projet:
        with pytest.raises(ErreurClip, match='Vidéo trop courte pour le plan 1'):
            exporter(projet, taille=TAILLE, repli_polices=True)
        chemin = exporter(projet, brouillon=True, taille=TAILLE, repli_polices=True)
        rapport = lire_json(chemin.with_name('rapport_controle_brouillon.json'))
        assert rapport['images_figees']['1']['retard_source'] > 3
        assert not rapport['valide']


def test_export_noir_bloque(espace):
    dossier = preparer_projet(couleurs=('black', 'blue'))
    preparer_export()
    with Projet.ouvrir(NOM) as projet:
        with pytest.raises(ErreurClip, match='Images noires'):
            exporter(projet, taille=TAILLE, sans_effets=True, repli_polices=True)
        assert projet.etapes['export']['etat'] == 'a_faire'
    export = dossier / '13_export'
    assert lire_json(export / 'rapport_controle.json')['images_noires']
    assert not (export / f'{NOM}.mp4').exists()
    assert not list(export.glob('tmp*'))


def test_limite_eclairs():
    coupes = [{'type': 'eclair', 'image': i} for i in (0, 8, 16, 24, 32)]
    assert controle_eclairs(coupes) == ([0, 8, 16, 32], [24])


def test_mesure_1080p(espace):
    dossier = preparer_projet(transition_='fondu', taille_video='480x832')
    preparer_export()
    effets = dossier / 'effets_video.json'
    ecrire_json(effets, {'global': [{'nom': nom, 'intensite': 0.35} for nom in REGISTRE]})
    assert main(['effets', NOM, '--fichier', str(effets)]) == 0
    assert main(['export', NOM]) == 0
    rapport = lire_json(dossier / '13_export/rapport_controle.json')
    assert rapport['valide'] and rapport['dimensions'] == [1080, 1920]
    duree, rendu = rapport['duree_morceau_s'], rapport['rendu_s']
    print(f'Rendu 1080p avec six effets : {duree:.2f} s en {rendu:.2f} s '
          f'({rapport["images"] / rendu:.1f} i/s, extrapolation à 30 s : {30 * rendu / duree:.1f} s).')


def test_recadrage_zoome_un_seul_plan():
    from outils.clip.effets import preparer_effets

    plans = [{'n': 1, 'effets': [{'nom': 'recadrage', 'intensite': 1.0}]}, {'n': 2, 'effets': []}]
    effets = Effets(preparer_effets(plans), ANALYSE_TEST, ['#ffffff', '#000000'], TAILLE, 1)
    image = Image.effect_noise(TAILLE, 40).convert('RGB')
    assert effets.recadrer(image, 1).tobytes() != image.tobytes()
    assert effets.recadrer(image, 2) is image
