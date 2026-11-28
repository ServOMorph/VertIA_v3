import json

import pytest

from outils.clip.cli import main
from outils.clip.musique import valider_propositions
from outils.clip.projet import ErreurClip, Projet


PROPOSITION = dict(id='electro', nom='Électro', description='Une pulsation nocturne', prompt='Deep house')


def test_propositions_valides():
    resultat = valider_propositions({'propositions': [PROPOSITION, dict(
        PROPOSITION, id='chanson', paroles='[verse]\nDans la nuit', langue='fr', bpm=120, tonalite='A minor')]})
    instrumentale, chantee = resultat['propositions']
    assert instrumentale == dict(PROPOSITION, instrumental=True, paroles='', langue='en')
    assert chantee['instrumental'] is False
    assert chantee['bpm'] == 120
    assert chantee['tonalite'] == 'A minor'


@pytest.mark.parametrize('changements', [
    {'id': '../autre'}, {'description': ''}, {'nom': None}, {'prompt': 'x' * 1001},
    {'paroles': 'x' * 8001}, {'instrumental': 1}, {'instrumental': True, 'paroles': 'Texte'},
    {'langue': 'FR'}, {'bpm': 301}, {'bpm': True}, {'tonalite': 'x' * 21},
])
def test_champs_invalides(changements):
    with pytest.raises(ErreurClip):
        valider_propositions({'propositions': [dict(PROPOSITION, **changements)]})


@pytest.mark.parametrize('propositions', [[], [PROPOSITION] * 2, [PROPOSITION] * 7, [None]])
def test_liste_invalide(propositions):
    with pytest.raises(ErreurClip):
        valider_propositions({'propositions': propositions})


@pytest.fixture
def lancer(espace, simulation):
    def commande(*args):
        return main(list(args), portail=simulation.client)

    assert commande('creer', 'clip', '--theme', 'La nuit', '--graine', '42') == 0
    assert commande('musique', 'clip', 'proposer') == 10
    script = espace / 'script.md'
    script.write_text('Une ville sous la pluie.', encoding='utf-8')
    assert commande('script', 'clip', 'choisir', '--fichier', str(script)) == 0
    return commande


def params_soumis(simulation):
    args = simulation.soumissions[-1]
    return {cle: json.loads(valeur) for index, arg in enumerate(args) if arg == '--param'
            for cle, valeur in [args[index + 1].split('=', 1)]}


def test_propositions_portail(espace, simulation, lancer):
    with Projet.ouvrir('clip') as projet:
        style = projet.chemin('03_style/style.json')
        style.parent.mkdir()
        style.write_text('{"nom": "Noir bleuté"}', encoding='utf-8')
        projet.choix['style'] = 'bleu'
        projet.terminer('style', ['03_style/style.json'])
    propositions = [dict(PROPOSITION, id=identifiant) for identifiant in ('electro', 'rock', 'jazz')]
    simulation.livrer_texte(f'```json\n{json.dumps({"propositions": propositions})}\n```')
    assert lancer('musique', 'clip', 'proposer', '--consigne', 'Une montée') == 0
    params = params_soumis(simulation)
    assert all(texte in params['prompt'] for texte in ('ville sous la pluie', 'Noir bleuté', 'Une montée'))
    assert 'trois' in params['systeme']
    fichier = espace / 'clips/clip/04_musique/propositions.json'
    assert len(json.loads(fichier.read_text(encoding='utf-8'))['propositions']) == 3


def test_generation_reprise_retouche_choix(espace, simulation, lancer, capsys):
    fichier = espace / 'propositions.json'
    fichier.write_text(json.dumps({'propositions': [dict(PROPOSITION, bpm=120, tonalite='A minor')]}),
                       encoding='utf-8')
    assert lancer('musique', 'clip', 'proposer', '--fichier', str(fichier)) == 0
    assert simulation.soumissions == []

    simulation.livrer_musique()
    generer = ('musique', 'clip', 'generer', '--ids', 'electro')
    simulation.codes_etat = iter((KeyboardInterrupt(),))
    assert lancer(*generer) == 130
    assert lancer(*generer) == 0
    assert lancer(*generer) == 0
    assert len(simulation.soumissions) == 1
    assert simulation.actions[0][0] == 'musique.generer'
    assert simulation.soumissions[0][4] == '3'
    assert params_soumis(simulation) == dict(prompt='Deep house', paroles='', instrumental=True,
                                            langue='en', bpm=120, tonalite='A minor', duree=30, seed=42)
    prise = espace / 'clips/clip/04_musique/prises/electro_s42.wav'
    prise.write_bytes(b'endommage')
    assert lancer(*generer) == 0
    assert len(simulation.soumissions) == 2
    assert prise.read_bytes() == simulation.fichiers[0].read_bytes()
    assert prise.with_suffix('.json').is_file()

    retoucher = ('musique', 'clip', 'retoucher', '--prise', 'electro_s42', '--prompt', 'Warm synths',
                 '--bpm', '123', '--graine', '78', '--force-cover', '0.4')
    simulation.codes_etat = iter((KeyboardInterrupt(),))
    assert lancer(*retoucher) == 130
    assert lancer(*retoucher) == 0
    assert len(simulation.soumissions) == 3
    params = params_soumis(simulation)
    assert params['tache'] == 'cover' and params['force_cover'] == 0.4
    assert (espace / 'inbox' / params['source']).read_bytes() == prise.read_bytes()
    assert (params['prompt'], params['bpm'], params['seed']) == ('Warm synths', 123, 78)
    with Projet.ouvrir('clip') as projet:
        fiche = projet.donnees['prises']['electro_s42_r1']
        assert fiche['parente'] == 'electro_s42' and fiche['proposition'] == 'electro'
    capsys.readouterr()
    assert lancer('musique', 'clip', 'prises') == 0
    assert capsys.readouterr().out.splitlines() == ['electro_s42', 'electro_s42_r1']

    assert lancer('analyse', 'clip') == 10
    assert lancer('musique', 'clip', 'choisir', '--prise', 'electro_s42') == 0
    assert lancer('analyse', 'clip') == 0
    assert lancer('musique', 'clip', 'choisir', '--prise', 'electro_s42') == 0
    with Projet.ouvrir('clip') as projet:
        assert projet.etapes['analyse']['etat'] == 'fait'
        assert projet.chemin('04_musique/musique.wav').read_bytes() == prise.read_bytes()
    assert lancer('musique', 'clip', 'choisir', '--prise', 'electro_s42_r1') == 0
    with Projet.ouvrir('clip') as projet:
        assert projet.choix['musique'] == 'electro_s42_r1'
        assert projet.etapes['musique']['etat'] == 'fait'
        assert projet.etapes['analyse']['etat'] == 'perime'
    assert lancer('musique', 'clip', 'retoucher', '--prise', 'electro_s42_r1') == 0
    assert params_soumis(simulation)['seed'] == 78
    assert 'source' not in params_soumis(simulation)
