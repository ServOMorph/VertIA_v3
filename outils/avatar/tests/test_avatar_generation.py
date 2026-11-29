import json

from PIL import Image
import pytest

from outils.avatar import composition
from outils.avatar.projet import Generation, lire_generation, lire_reponses


@pytest.fixture
def avatar(lancer, espace):
    lancer('creer', 'essai', '--graine', '100')
    lancer('repondre', 'essai', 'style', '1')
    lancer('repondre', 'essai', 'cheveux_couleur', '2')
    return espace / 'avatars' / 'essai'


def etats(lancer):
    return json.loads(lancer('etat', 'essai').out)


@pytest.fixture
def choisi(avatar, lancer):
    lancer('esquisses', 'essai', '--nombre', '2')
    lancer('choisir', 'essai', 'e02')
    return avatar


def test_esquisses_et_choix(avatar, lancer, simulation):
    sortie = lancer('esquisses', 'essai', '--nombre', '3').out.splitlines()
    assert len(sortie) == 4 and sortie[-1].endswith('planche.png')
    assert [p['seed'] for p in simulation.soumissions] == [100, 101, 102]
    assert all('mode' not in p and (p['largeur'], p['hauteur']) == (832, 1216)
               for p in simulation.soumissions)
    assert [e['id'] for e in etats(lancer)['esquisses']] == ['e01', 'e02', 'e03']
    assert all((avatar / 'esquisses' / f'e0{n}.png').is_file() for n in (1, 2, 3))
    lancer('choisir', 'essai', 'e09', attendu=10)
    lancer('choisir', 'essai', 'e02')
    assert etats(lancer)['choix'] == 'e02'
    lancer('esquisses', 'essai', '--nombre', '1')
    assert simulation.soumissions[-1]['seed'] == 103
    lancer('repondre', 'essai', 'cheveux_couleur', '3')
    assert not any(e['a_jour'] for e in etats(lancer)['esquisses'])
    lancer('esquisses', 'essai', '--nombre', '9', attendu=10)


def test_esquisses_reprises_sans_resoumission(avatar, lancer, simulation):
    simulation.codes_etat = [5]
    lancer('esquisses', 'essai', '--nombre', '2', attendu=5)
    assert etats(lancer)['demandes'] == ['esquisse.e01']
    lancer('repondre', 'essai', 'cheveux_couleur', '3')
    lancer('esquisses', 'essai')
    assert len(simulation.soumissions) == 1
    assert [e['id'] for e in etats(lancer)['esquisses']] == ['e01']
    lancer('esquisses', 'essai', '--nombre', '1')
    assert len(simulation.soumissions) == 2


def test_echec_partiel_puis_relance(avatar, lancer, simulation):
    simulation.codes_etat = [6, 0]
    lancer('esquisses', 'essai', '--nombre', '2', attendu=6)
    assert [e['livree'] for e in etats(lancer)['esquisses']] == [False, True]
    lancer('esquisses', 'essai')
    assert [p['seed'] for p in simulation.soumissions] == [100, 101, 100]
    assert all(e['livree'] for e in etats(lancer)['esquisses'])


def test_adopter_une_demande_deja_deposee(avatar, lancer, simulation):
    demande = 'a' * 32
    lancer('adopter', 'essai', demande, '--graine', '3')
    lancer('adopter', 'essai', demande, '--graine', '3', attendu=10)
    lancer('adopter', 'essai', 'pas-un-identifiant', '--graine', '3', attendu=10)
    lancer('esquisses', 'essai')
    assert not simulation.soumissions and simulation.actions == ['etat', 'retour']
    assert etats(lancer)['esquisses'] == [{'id': 'e01', 'graine': 3, 'livree': True, 'a_jour': True}]
    lancer('adopter', 'essai', demande, '--graine', '3', attendu=10)


def test_demande_adoptee_en_echec_est_abandonnee(avatar, lancer, simulation):
    lancer('adopter', 'essai', 'b' * 32, '--graine', '3')
    simulation.codes_etat = [6]
    lancer('esquisses', 'essai', attendu=6)
    lancer('esquisses', 'essai', '--nombre', '1')
    assert [e['id'] for e in etats(lancer)['esquisses']] == ['e02']
    assert 'demande' not in simulation.soumissions[0]


def test_quatre_vues_et_references(choisi, lancer, simulation):
    simulation.soumissions.clear()
    sortie = lancer('vues', 'essai').out.splitlines()
    assert len(sortie) == 5
    face, dos, gauche, droit = simulation.soumissions
    assert [len(p['references']) for p in simulation.soumissions] == [2, 1, 2, 2]
    assert all(p['mode'] == 'edit' for p in simulation.soumissions)
    # La face est cadrée par la toile en hauteur, les autres vues par la face livrée.
    assert dos['references'][0] == gauche['references'][0] == droit['references'][0]
    assert gauche['references'][1] == droit['references'][1] == face['references'][1]
    assert 'left side profile' in gauche['prompt'] and 'right side profile' in droit['prompt']
    inbox = choisi.parents[1] / 'inbox'
    with Image.open(inbox / face['references'][0]) as toile:
        assert toile.size == (768, 1344)
    assert len({p['seed'] for p in simulation.soumissions}) == 4
    assert set(etats(lancer)['vues'].values()) == {'prete'}
    with Image.open(choisi / 'vues' / 'planche.png') as planche:
        assert planche.width == 4 * 432
    lancer('vues', 'essai')
    assert len(simulation.soumissions) == 4


def test_face_requise_et_methode_toile(avatar, lancer, simulation):
    lancer('vues', 'essai', attendu=10)
    lancer('esquisses', 'essai', '--nombre', '1')
    lancer('vues', 'essai', attendu=10)
    lancer('choisir', 'essai', 'e01')
    lancer('vues', 'essai', '--vue', 'dos', attendu=10)
    lancer('vues', 'essai', '--vue', 'face', '--methode', 'toile', '--decor', 'ambiance')
    assert len(simulation.soumissions[-1]['references']) == 1
    lancer('vues', 'essai', '--vue', 'face')
    assert len(simulation.soumissions) == 2
    assert lire_generation('essai')['vues']['face']['methode'] == 'toile'
    lancer('vues', 'essai', '--vue', 'visage', attendu=10)


def test_refaire_et_peremption(choisi, lancer, simulation):
    lancer('vues', 'essai')
    premiere = lire_generation('essai')['vues']['face']
    lancer('vues', 'essai', '--vue', 'face', '--refaire')
    seconde = lire_generation('essai')['vues']['face']
    assert seconde['graine'] != premiere['graine'] and seconde['fichier'] == 'vues/face_002.png'
    assert (choisi / premiere['fichier']).is_file()
    assert etats(lancer)['vues'] == {'face': 'prete', 'dos': 'a_refaire',
                                     'profil_gauche': 'a_refaire', 'profil_droit': 'a_refaire'}
    lancer('vues', 'essai')
    assert set(etats(lancer)['vues'].values()) == {'prete'}
    lancer('choisir', 'essai', 'e01')
    assert set(etats(lancer)['vues'].values()) == {'a_refaire'}
    lancer('vues', 'essai', '--vue', 'dos', attendu=10)
    lancer('vues', 'essai')
    lancer('repondre', 'essai', 'cheveux_couleur', '4')
    assert set(etats(lancer)['vues'].values()) == {'a_refaire'}


def test_vue_reprise_avec_ses_reglages(choisi, lancer, simulation):
    simulation.soumissions.clear()
    simulation.codes_etat = [5]
    lancer('vues', 'essai', '--vue', 'face', attendu=5)
    assert etats(lancer)['demandes'] == ['vue.face']
    lancer('repondre', 'essai', 'cheveux_couleur', '3')
    lancer('vues', 'essai', '--vue', 'face')
    assert len(simulation.soumissions) == 1
    assert etats(lancer)['vues']['face'] == 'a_refaire'
    assert lire_generation('essai')['tentatives'] == {}


def test_retouche(choisi, lancer, simulation):
    lancer('retoucher', 'essai', 'face', '--consigne', 'Cheveux attachés', attendu=10)
    lancer('vues', 'essai')
    avant = lire_generation('essai')['vues']
    lancer('retoucher', 'essai', 'face', '--consigne', 'tenue sexy', attendu=10)
    lancer('retoucher', 'essai', 'face', '--consigne', 'Cheveux attachés', '--anglais', 'tie her hair')
    params = simulation.soumissions[-1]
    assert params['mode'] == 'edit' and len(params['references']) == 1
    assert 'tie her hair' in params['prompt'] and 'She is an adult' in params['prompt']
    fiche = lire_generation('essai')['vues']['face']
    assert fiche['retouche'] == 'Cheveux attachés' and fiche['sha256'] != avant['face']['sha256']
    assert etats(lancer)['vues']['face'] == 'prete'
    assert etats(lancer)['vues']['dos'] == 'a_refaire'


def test_retouche_interrompue(choisi, lancer, simulation):
    lancer('vues', 'essai', '--vue', 'face')
    simulation.codes_etat = [5]
    lancer('retoucher', 'essai', 'face', '--consigne', 'Sourire plus large', attendu=5)
    nombre = len(simulation.soumissions)
    lancer('retoucher', 'essai', 'face', '--consigne', 'Autre chose', attendu=10)
    lancer('retoucher', 'essai', 'face', '--consigne', 'Sourire plus large')
    assert len(simulation.soumissions) == nombre


def test_oublier(avatar, lancer, simulation):
    simulation.codes_etat = [5]
    lancer('esquisses', 'essai', '--nombre', '2', attendu=5)
    lancer('oublier', 'essai', 'vue.face', attendu=10)
    assert json.loads(lancer('oublier', 'essai').out)['oubliees'] == ['esquisse.e01', 'esquisse.e02']
    assert etats(lancer)['esquisses'] == [] and etats(lancer)['demandes'] == []


def test_livraison_illisible(avatar, lancer, simulation, monkeypatch):
    def livrer(identifiant):
        chemin = simulation.dossier / 'mauvaise.png'
        chemin.write_bytes(b'pas une image')
        return [chemin]

    monkeypatch.setattr(simulation, 'livrer', livrer)
    lancer('esquisses', 'essai', '--nombre', '1', attendu=1)
    assert etats(lancer)['demandes'] == []
    assert not etats(lancer)['esquisses'][0]['livree']


def test_une_seule_generation_et_questionnaire_libre(avatar, lancer, simulation):
    with Generation.ouvrir('essai'):
        lancer('esquisses', 'essai', attendu=10)
        lancer('repondre', 'essai', 'nez', '1')
    assert 'nez' in lire_reponses('essai')['reponses']
    assert not simulation.soumissions
    assert composition.prompt_esquisse(lire_reponses('essai'))
