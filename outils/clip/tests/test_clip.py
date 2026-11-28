from copy import deepcopy
import json

from PIL import Image
import pytest

from outils.clip.cli import main
from outils.clip.etapes import extraire_styles, valider_styles
from outils.clip.projet import DEPENDANCES, ErreurClip, Projet, regler


@pytest.fixture
def styles():
    return {
        'scenes': ['A roof in the rain', 'A light flickers below'],
        'styles': [
            dict(id='encre', nom='Encre bleue', description='Dessin à l’encre',
                 bloc_prompt='hand-painted ink wash', negatif='text', palette=['#0077aa', '#111111']),
            dict(id='film', nom='Pellicule', description='Film argentique',
                 bloc_prompt='grainy film photograph', negatif='', palette=['#eeeeee', '#232323']),
        ],
    }


@pytest.fixture
def clip_script(espace, simulation):
    dossier = espace / 'clips' / 'clip'
    source = espace / 'manuel.md'
    source.write_text('# Script\nUne scène.', encoding='utf-8')
    assert main(['creer', 'clip', '--theme', 'La pluie', '--graine', '17'], portail=simulation.client) == 0
    assert main(['script', 'clip', 'choisir', '--fichier', str(source)], portail=simulation.client) == 0
    return dossier


def test_cli_script_et_style(clip_script, simulation, styles, capsys):
    simulation.livrer_texte('# Proposition')
    simulation.codes_etat = iter([KeyboardInterrupt()])
    commande = ['script', 'clip', 'proposer', '--consigne', 'Soigner la scène finale']
    assert main(commande, portail=simulation.client) == 130
    assert main(commande, portail=simulation.client) == 0
    assert len(simulation.soumissions) == 1
    assert main(commande, portail=simulation.client) == 0
    for numero in (1, 2):
        assert (clip_script / f'02_script/proposition_{numero}.md').is_file()
        assert (clip_script / f'02_script/proposition_{numero}.json').is_file()
    simulation.livrer_texte('Voici les styles.\n```json\n' + json.dumps(styles) + '\n```')
    assert main(['style', 'clip', 'proposer'], portail=simulation.client) == 0
    assert main(['style', 'clip', 'choisir', '--id', 'film'], portail=simulation.client) == 0
    assert json.loads((clip_script / '03_style/style.json').read_text(encoding='utf-8')) == styles['styles'][1]
    with Projet.ouvrir('clip') as projet:
        assert projet.choix['style'] == 'film'
        assert projet.etapes['style']['etat'] == 'fait'
    assert main(['etat', 'clip'], portail=simulation.client) == 0
    assert 'style : fait' in capsys.readouterr().out


def test_cli_erreurs(espace, simulation):
    assert main(['creer', '../clip', '--theme', 'Thème'], portail=simulation.client) == 10
    assert main(['creer', 'clip', '--theme', 'Thème', '--duree', '9'], portail=simulation.client) == 10
    assert main(['creer', 'clip', '--graine', '-1', '--theme', 'Thème'], portail=simulation.client) == 10
    assert main(['creer', 'clip'], portail=simulation.client) == 10
    assert main(['style', 'absent', 'proposer'], portail=simulation.client) == 10
    assert simulation.actions == []


@pytest.mark.parametrize('champ,valeur', [
    ('id', '../hors-clip'), ('id', 'film'), ('nom', ''), ('description', 2),
    ('bloc_prompt', 'x' * 1501), ('negatif', 'x' * 1001), ('palette', ['red', '#222222']),
])
def test_styles_invalides(styles, champ, valeur):
    donnees = deepcopy(styles)
    donnees['styles'][0][champ] = valeur
    with pytest.raises(ErreurClip):
        valider_styles(donnees)


def test_styles_extraction_et_bornes(styles):
    assert extraire_styles('Préambule {exemple}\n' + json.dumps(styles) + '\nConclusion.') == styles
    with pytest.raises(ErreurClip):
        valider_styles(dict(styles, scenes=[]))
    with pytest.raises(ErreurClip):
        valider_styles(dict(styles, styles=styles['styles'][:1]))


def test_planches_et_reprise_par_image(clip_script, espace, simulation, styles):
    source = espace / 'styles.json'
    source.write_text(json.dumps(styles), encoding='utf-8')
    importer = ['style', 'clip', 'proposer', '--fichier', str(source)]
    assert main(importer, portail=simulation.client) == 0
    assert simulation.actions == []
    simulation.livrer_image()
    simulation.codes_etat = iter([0, KeyboardInterrupt()])
    planches = ['style', 'clip', 'planches', '--ids', 'encre,film']
    assert main(planches, portail=simulation.client) == 130
    assert main(planches, portail=simulation.client) == 0
    assert len(simulation.soumissions) == 4
    dossier = clip_script / '03_style'
    with Image.open(dossier / 'moodboard.png') as tableau, Image.open(dossier / 'planche_encre.png') as planche:
        assert tableau.width == planche.width
        assert tableau.height == 2 * planche.height
        assert len(planche.crop((0, 0, planche.width, 40)).getcolors(maxcolors=256)) > 1
    assert main(planches, portail=simulation.client) == 0
    assert len(simulation.soumissions) == 4
    (dossier / 'encre_1.png').unlink()
    assert main(planches, portail=simulation.client) == 0
    assert len(simulation.soumissions) == 5
    styles['styles'][0]['bloc_prompt'] = 'different ink wash'
    source.write_text(json.dumps(styles), encoding='utf-8')
    assert main(importer, portail=simulation.client) == 0
    assert main(planches, portail=simulation.client) == 0
    assert len(simulation.soumissions) == 7
    arguments = simulation.soumissions[-1]
    params = dict(arguments[i + 1].split('=', 1) for i, arg in enumerate(arguments) if arg == '--param')
    assert {cle: json.loads(valeur) for cle, valeur in params.items()} == {
        'prompt': 'A light flickers below\ndifferent ink wash', 'negatif': 'text',
        'largeur': 480, 'hauteur': 832, 'seed': 17,
    }
    assert arguments[arguments.index('--essais') + 1] == '3'
    assert main(['style', 'clip', 'planches', '--ids', 'absent'], portail=simulation.client) == 10
    assert len(simulation.soumissions) == 7


@pytest.mark.parametrize('changement', ['contenu', 'suppression', 'reglages'])
def test_peremption_et_reexecution_identique(clip_script, espace, simulation, changement):
    script = clip_script / '02_script/script.md'
    with Projet.ouvrir('clip') as projet:
        for etape in DEPENDANCES:
            if etape not in ('brief', 'script'):
                projet.terminer(etape)
    assert main(['script', 'clip', 'choisir', '--fichier', str(espace / 'manuel.md')],
                portail=simulation.client) == 0
    with Projet.ouvrir('clip') as projet:
        assert all(fiche['etat'] == 'fait' for fiche in projet.etapes.values())
    if changement == 'contenu':
        script.write_text('Un script différent.', encoding='utf-8')
    elif changement == 'suppression':
        script.unlink()
    else:
        chemin = clip_script / 'projet.json'
        donnees = json.loads(chemin.read_text(encoding='utf-8'))
        donnees['reglages']['theme'] = 'La neige'
        chemin.write_text(json.dumps(donnees), encoding='utf-8')
    with Projet.ouvrir('clip') as projet:
        intacts = set() if changement == 'reglages' else {'brief', 'titrage'}
        assert {etape for etape, fiche in projet.etapes.items() if fiche['etat'] == 'fait'} == intacts
        assert all(fiche['etat'] == 'perime' for etape, fiche in projet.etapes.items() if etape not in intacts)


def test_verrou_exclusif(espace):
    reglages = regler('Titre', 'Thème', 30, 'auto', 0)
    with Projet.ouvrir('clip', reglages=reglages):
        with pytest.raises(ErreurClip, match='utilise déjà'):
            with Projet.ouvrir('clip'):
                pytest.fail('Le verrou a laissé entrer une deuxième exécution.')
    with Projet.ouvrir('clip') as projet:
        assert projet.etapes['brief']['etat'] == 'fait'


def test_oublier_debloque_une_soumission_sans_identifiant(tmp_path, monkeypatch, capsys):
    from outils.clip.cli import main
    from outils.clip.projet import Projet

    monkeypatch.setenv('VERTIA_CLIPS_DIR', str(tmp_path))
    assert main(['creer', 'essai', '--theme', 'mer']) == 0
    with Projet.ouvrir('essai') as projet:
        projet.demandes['script.proposer'] = {'empreinte': 'x', 'id': None, 'destination': 'a.md'}
        projet.sauver()
    assert main(['oublier', 'essai']) == 0
    assert 'sans identifiant' in capsys.readouterr().out
    assert main(['oublier', 'essai', 'script.proposer']) == 0
    assert main(['oublier', 'essai', 'script.proposer']) == 10
    with Projet.ouvrir('essai') as projet:
        assert projet.demandes == {}
