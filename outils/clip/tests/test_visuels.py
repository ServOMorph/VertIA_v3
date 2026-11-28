import json
import os

from PIL import Image
import pytest

from outils.clip import prompts
from outils.clip.analyse import ANALYSE
from outils.clip.cli import main
from outils.clip.etapes import SCRIPT, STYLE
from outils.clip.plans import PLANS
from outils.clip.projet import Projet, ecrire_json, regler
from outils.clip.prompts import PROMPTS


@pytest.fixture
def clip(espace, simulation):
    def cli(*arguments):
        commande, *suite = arguments
        return main([commande, 'test', *suite], portail=simulation.client)

    with Projet.ouvrir('test', reglages=regler('Titre', 'Thème', 10, 'auto', 42)) as projet:
        ecrire_json(projet.chemin(SCRIPT), {'texte': 'Script'})
        ecrire_json(projet.chemin(STYLE), {'bloc_prompt': 'cinematic light', 'negatif': 'grain'})
        ecrire_json(projet.chemin(ANALYSE), {'duree_s': 9.5, 'temps': [{'t': 4.5, 'force': 1}]})
        projet.terminer('script', [SCRIPT])
        projet.terminer('style', [STYLE])
        projet.terminer('musique')
        projet.terminer('analyse', [ANALYSE])
    assert cli('plans', 'proposer') == 0
    dossier = espace / 'clips' / 'test'
    assert cli('plans', 'choisir', '--fichier', str(dossier / '06_plans/proposition.json')) == 0
    return cli, dossier


def exemple_prompts():
    return dict(commun=dict(image='blue tones', negatif='blur'), plans=[
        dict(n=2, image='Blue roof', mouvement='Camera pans left'),
        dict(n=1, image='A street', mouvement='Slow dolly', negatif='noise'),
    ])


@pytest.fixture
def clip_prompts(clip, espace):
    cli, _ = clip
    source = espace / 'prompts.json'
    ecrire_json(source, exemple_prompts())
    assert cli('prompts', 'choisir', '--fichier', str(source)) == 0
    return clip


@pytest.fixture
def clip_images(clip_prompts, simulation):
    cli, _ = clip_prompts
    simulation.livrer_image()
    assert cli('images', 'produire') == 0
    assert cli('images', 'valider') == 0
    return clip_prompts


def lire(chemin):
    return json.loads(chemin.read_text(encoding='utf-8'))


def parametres(soumission):
    return dict((cle, json.loads(valeur)) for cle, valeur in
                (arg.split('=', 1) for arg in soumission[soumission.index('--param') + 1::2]))


def test_proposer_et_choisir_prompts(clip, simulation):
    cli, dossier = clip
    document = exemple_prompts()
    reponse = 'Voici le document.\n```json\n' + json.dumps(document) + '\n```'
    simulation.livrer_texte(reponse)
    assert not (dossier / PROMPTS).exists()
    assert cli('prompts', 'proposer') == 0
    destination = dossier / '07_prompts/proposition.json'
    assert lire(destination) == dict(reponse=reponse, json=document)
    assert not (dossier / PROMPTS).exists()
    assert cli('prompts', 'choisir', '--fichier', str(destination)) == 0
    assert lire(dossier / PROMPTS)['plans'] == [
        dict(n=1, image='A street\nblue tones\ncinematic light', mouvement='Slow dolly',
             negatif='grain\nblur\nnoise'),
        dict(n=2, image='Blue roof\nblue tones\ncinematic light', mouvement='Camera pans left',
             negatif='grain\nblur'),
    ]


def test_reprise_proposition_prompts_en_lots(clip, simulation, monkeypatch):
    cli, dossier = clip
    monkeypatch.setattr(prompts, 'TAILLE_LOT', 1)
    source = exemple_prompts()
    executer = simulation.client.executer

    def livrer_lot(commande, **options):
        if commande[4] == 'chat.generer':
            contexte = json.loads(parametres(commande[5:])['prompt'])
            n = contexte['plans'][0]['n']
            fiche = next(p for p in source['plans'] if p['n'] == n)
            if n == 2:
                assert contexte['commun'] == source['commun']
            simulation.livrer_texte(json.dumps(dict(commun=source['commun'] if n == 1 else {}, plans=[fiche])))
        return executer(commande, **options)

    simulation.client.executer = livrer_lot
    simulation.codes_etat = iter((0, KeyboardInterrupt()))
    assert cli('prompts', 'proposer') == 130
    assert cli('prompts', 'proposer') == 0
    assert len(simulation.soumissions) == 2
    proposition = lire(dossier / '07_prompts/proposition.json')['json']
    assert proposition['commun'] == source['commun']
    assert proposition['plans'] == source['plans'][::-1]


def test_validation_prompts_et_coupe_hors_reperes(clip, espace, capsys):
    cli, dossier = clip
    plans = lire(dossier / PLANS)
    plans['plans'][0]['fin'] = plans['plans'][1]['debut'] = 4.6
    source = espace / 'plans.json'
    ecrire_json(source, plans)
    assert cli('plans', 'choisir', '--fichier', str(source)) == 0
    assert 'hors des repères' in capsys.readouterr().err
    source = espace / 'prompts.json'
    document = exemple_prompts()
    document['plans'][0]['image'] = 'ne pas afficher ' * 400
    ecrire_json(source, document)
    assert cli('prompts', 'choisir', '--fichier', str(source)) == 10
    message = capsys.readouterr().err
    assert '4000' in message and 'ne pas afficher' not in message
    document['plans'] = [exemple_prompts()['plans'][0]] * 2
    ecrire_json(source, document)
    assert cli('prompts', 'choisir', '--fichier', str(source)) == 10


def test_reprise_images_et_validation(clip_prompts, simulation):
    cli, dossier = clip_prompts
    simulation.livrer_image()
    simulation.codes_etat = iter((KeyboardInterrupt(),))
    graine = str(2**53 - 1)
    assert cli('images', 'produire', '--plans', '1', '--graine', graine) == 130
    assert lire(dossier / 'projet.json')['demandes']['images.plan.1']['id']
    assert cli('images', 'produire', '--plans', '1') == 0
    assert len(simulation.soumissions) == 1
    assert parametres(simulation.soumissions[0])['seed'] == int(graine)
    assert (dossier / '08_images/planche.png').is_file()
    assert cli('images', 'valider') == 10
    assert cli('images', 'produire') == 0
    assert cli('images', 'valider') == 0
    etat = lire(dossier / 'projet.json')
    assert list(etat['etapes']['images']['fichiers']) == ['08_images/plan_01.png', '08_images/plan_02.png']
    assert len(simulation.soumissions) == 2
    assert set(etat['durees']) == {'images.plan.1', 'images.plan.2'}
    assert all(duree >= 0 for variantes in etat['durees'].values() for duree in variantes.values())


def test_regeneration_reference_limite_et_reutilisation(clip_images, espace, simulation):
    cli, dossier = clip_images
    ancienne = (dossier / '08_images/plan_01.png').read_bytes()
    Image.new('RGB', (768, 1344), 'purple').save(simulation.fichiers[0])
    assert cli('images', 'produire', '--plans', '1', '--reference', '2') == 0
    params = parametres(simulation.soumissions[-1])
    assert (params['largeur'], params['hauteur'], params['seed'], params['mode']) == (768, 1344, 43, 'edit')
    assert (espace / 'inbox' / params['references'][0]).read_bytes() == ancienne
    assert (dossier / '08_images/plan_01.png').read_bytes() != ancienne
    assert next((dossier / '08_images/anciennes').glob('plan_01_*.png')).read_bytes() == ancienne
    assert cli('images', 'produire', '--plans', '1', '--graine', '7') == 0
    assert cli('images', 'produire', '--plans', '1', '--graine', '8') == 11
    assert cli('images', 'produire') == 0
    assert len(simulation.soumissions) == 4
    assert cli('images', 'valider') == 0
    assert lire(dossier / 'projet.json')['images']['1']['courante']['graine'] == 7


def test_limite_images_par_version_du_prompt(clip_images, simulation, espace):
    cli, _ = clip_images
    assert cli('images', 'produire', '--plans', '1', '--graine', '5') == 0
    assert cli('images', 'produire', '--plans', '1', '--graine', '6') == 0
    document = exemple_prompts()
    document['plans'][1]['image'] = 'A street at dusk'
    fichier = espace / 'nouveaux_prompts.json'
    ecrire_json(fichier, document)
    assert cli('prompts', 'choisir', '--fichier', str(fichier)) == 0
    assert cli('images', 'produire', '--plans', '1', '--graine', '7') == 0
    assert parametres(simulation.soumissions[-1])['seed'] == 7


def test_video_reprise_delai_et_refaire(clip_images, simulation, capsys, monkeypatch):
    cli, dossier = clip_images
    simulation.livrer_video()
    simulation.codes_etat = iter((KeyboardInterrupt(),))
    assert cli('videos', 'produire', '--plans', '1', '--delai', '70') == 130
    capsys.readouterr()
    assert cli('videos', 'etat') == 0
    assert 'en attente (00000000000000000000000000000003)' in capsys.readouterr().out
    soumis = lire(dossier / 'projet.json')['demandes']['videos.plan.1']['soumis_a']
    os.utime(simulation.fichiers[0], (soumis + 120, soumis + 120))
    monkeypatch.setattr('outils.clip.portail.time.time', lambda: soumis + 3600)
    assert cli('videos', 'produire') == 0
    assert cli('videos', 'produire') == 0
    assert len(simulation.soumissions) == 4
    soumission = simulation.soumissions[2]
    assert soumission[soumission.index('--timeout') + 1] == '70.0'
    assert soumission[soumission.index('--essais') + 1] == '1'
    assert simulation.soumissions[3][simulation.soumissions[3].index('--timeout') + 1] == '28800'
    etat = lire(dossier / 'projet.json')
    assert etat['etapes']['videos']['etat'] == 'fait'
    assert list(etat['durees']['videos.plan.1'].values()) == [120]
    ancien = (dossier / '09_videos/plan_01.mp4').read_bytes()
    simulation.livrer_video(b'video suivante')
    assert cli('videos', 'produire', '--refaire', '1') == 0
    assert parametres(simulation.soumissions[-1])['seed'] == 1043
    assert next((dossier / '09_videos/anciennes').glob('plan_01_*.mp4')).read_bytes() == ancien
    assert cli('videos', 'produire') == 0
    assert len(simulation.soumissions) == 5


def test_video_echec_partiel_et_un_seul_essai(clip_images, simulation, capsys):
    cli, dossier = clip_images
    simulation.livrer_video()
    simulation.codes_etat = iter((6, 0))
    assert cli('videos', 'produire') == 6
    message = capsys.readouterr().err
    assert 'Échec pour les plans 1' in message
    assert 'Consigne confidentielle' not in message
    assert (dossier / '09_videos/plan_02.mp4').is_file()
    assert cli('videos', 'produire') == 11
    assert len(simulation.soumissions) == 4
    assert cli('videos', 'produire', '--refaire', '1') == 0
    assert lire(dossier / 'projet.json')['etapes']['videos']['etat'] == 'fait'


def test_video_livraison_invalide_puis_nouvel_essai(clip_images, simulation):
    cli, dossier = clip_images
    simulation.livrer_video()
    simulation.fichiers[0].write_bytes(b'mp4 incomplet')
    assert cli('videos', 'produire', '--plans', '1') == 1
    assert not lire(dossier / 'projet.json')['demandes']
    assert cli('videos', 'produire', '--plans', '1') == 11
    simulation.livrer_video()
    assert cli('videos', 'produire', '--refaire', '1') == 0


@pytest.mark.parametrize(('etape', 'code'), [('images', 7), ('images', 9), ('videos', 7), ('videos', 9)])
def test_arret_immediat(clip_prompts, simulation, etape, code):
    cli, _ = clip_prompts
    simulation.livrer_image()
    if etape == 'videos':
        assert cli('images', 'produire') == 0
        assert cli('images', 'valider') == 0
        simulation.livrer_video()
    avant = len(simulation.soumissions)
    simulation.codes_etat = iter((code, 0))
    assert cli(etape, 'produire') == code
    assert len(simulation.soumissions) == avant + 1


def test_video_recadre_le_centre(clip_prompts, espace, simulation):
    cli, dossier = clip_prompts
    simulation.livrer_image()
    image = Image.new('RGB', (700, 832), 'black')
    image.paste('lime', (110, 0, 590, 832))
    image.save(simulation.fichiers[0])
    assert cli('images', 'produire') == 0
    assert cli('images', 'valider') == 0
    simulation.livrer_video()
    assert cli('videos', 'produire', '--plans', '1') == 0
    params = parametres(simulation.soumissions[-1])
    assert (params['mode'], params['resolution'], params['seed']) == ('i2v', '480x832', 43)
    assert params['images'] == lire(dossier / PLANS)['plans'][0]['images']
    assert params['prompt'] == 'Slow dolly' and params['negatif'] == 'grain\nblur\nnoise'
    with Image.open(espace / 'inbox' / params['image']) as recadree:
        assert recadree.format == 'PNG'
        assert recadree.size == (480, 832)
        assert recadree.getextrema() == ((0, 0), (255, 255), (0, 0))
