from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from test_api_v1 import attendre
from vertia.app import create_app
from vertia.chemins import resoudre_chemins
from vertia.demandes.service import construire
from vertia.modules.registry import RegistreModules
from modules.image.outil import POIDS_Z_IMAGE, OutilImage

ROOT = Path(__file__).resolve().parents[1]
PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


def png_valide():
    tampon = BytesIO()
    Image.new('RGB', (64, 48), 'red').save(tampon, format='PNG')
    return tampon.getvalue()


def creer_poids(chemins, noms):
    for nom in noms:
        fichier = chemins.models_dir / nom
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.touch()


class FauxMoteurImage:
    def __init__(self):
        self.appels = []
        self.previews = []
        self.demarrages = 0

    async def generate(self, params, progress):
        self.appels.append(dict(params))
        progress(100)
        return {'images': [{'filename': 'factice.png', 'type': 'output'}]}

    async def upload_image(self, data, mime):
        self.envois = getattr(self, 'envois', []) + [(data, mime)]
        return f'envoi_{len(self.envois)}.png'

    async def preview(self, image, formats=None):
        self.previews.append(image)
        assert formats == {'.png': 'image/png'}
        return PNG, 'image/png'

    async def start(self):
        self.demarrages += 1

    async def free(self):
        pass

    async def stop(self):
        pass

    async def health(self):
        return True


@pytest.fixture
def image_api(settings, tmp_path):
    registre = RegistreModules(ROOT / 'modules')
    moteur = FauxMoteurImage()
    engines = {name: SimpleNamespace(start=AsyncMock(), free=AsyncMock())
               for name in ('ollama', 'ace')}
    engines['comfy'] = moteur
    state = dict(gpus=[], ram=dict(percent=1, total_mb=48000, used_mb=100),
                 models=[], processes=[], warnings=[])
    app = create_app(settings, overrides=dict(
        modules=registre, chemins=resoudre_chemins(tmp_path, environ={}), engines=engines,
        monitor=SimpleNamespace(latest=state, sample=AsyncMock(return_value=state))))
    assert not registre.erreurs
    assert app.state.services.demandes.outils['image.generer'][0].adapter is moteur
    assert app.state.services.arbiter.engines['comfy'] is moteur
    with TestClient(app) as client:
        yield client, moteur, app


def test_api_image_livraison_et_nouvel_essai(image_api, tmp_path):
    client, moteur, app = image_api
    capacites = client.get('/api/v1/capacites').json()
    assert any(c['capacite'] == 'image.generer' for c in capacites)
    params = dict(prompt='  paysage  ', seed=123, largeur=768, hauteur=512, etapes=12)
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=params))
    assert response.status_code == 202, response.text
    demande_id = response.json()['id']
    demande = attendre(client, demande_id)
    cible = tmp_path / 'outbox' / 'vertia' / demande_id / 'essai_1.png'
    assert demande['etat'] == 'livre'
    assert demande['chemins'] == [str(cible.resolve())]
    assert cible.read_bytes() == PNG
    assert len(moteur.appels) == len(moteur.previews) == moteur.demarrages == 1
    assert moteur.appels[0] == dict(params, prompt='paysage', negatif='', mode='t2i', references=[], masque=None)
    assert app.state.services.jobs.list()[0]['engine'] == 'comfy'
    assert client.post(f'/api/v1/demandes/{demande_id}/retour',
                       json={'verdict': 'a_refaire'}).status_code == 200
    assert attendre(client, demande_id)['etat'] == 'livre'
    assert len(moteur.appels) == len(moteur.previews) == 2


def test_api_image_references(image_api, tmp_path):
    client, moteur, app = image_api
    inbox = resoudre_chemins(tmp_path, environ={}).inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    for nom in ('a.png', 'b.png'):
        (inbox / nom).write_bytes(png_valide())
    params = dict(prompt='fusionne', mode='edit', references=['a.png', 'b.png'], seed=5)
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=params))
    assert response.status_code == 202, response.text
    demande = attendre(client, response.json()['id'])
    assert demande['etat'] == 'livre'
    assert len(moteur.envois) == 2
    assert moteur.appels[0]['mode'] == 'edit'
    assert moteur.appels[0]['references'] == ['envoi_1.png', 'envoi_2.png']


@pytest.mark.parametrize('references', [
    ['absent.png'], ['../x.png'], ['a.png', 'a.png'], ['a.png'] * 4, [1], [],
])
def test_api_image_references_refusees(image_api, tmp_path, references):
    client, moteur, _ = image_api
    inbox = resoudre_chemins(tmp_path, environ={}).inbox_dir
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / 'a.png').write_bytes(png_valide())
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer',
        params=dict(prompt='x', mode='edit', references=references)))
    assert response.status_code == 422
    assert not moteur.appels and not getattr(moteur, 'envois', [])


@pytest.mark.parametrize('params', [
    {}, {'prompt': ' '}, {'prompt': 'x', 'largeur': '512'},
    {'prompt': 'x', 'largeur': 257}, {'prompt': 'x', 'seed': -1},
    {'prompt': 'x', 'largeur': 1536, 'hauteur': 1536},
    {'prompt': 'x', 'mode': 'edit'}, {'prompt': 'x', 'mode': 'inpaint'},
    {'prompt': 'x', 'references': ['fichier']}, {'prompt': 'x', 'masque': 'masque'},
    {'prompt': 'x', 'masque': ''}, {'prompt': 'x', 'inconnu': 1},
])
def test_api_image_parametres_refuses(image_api, params):
    client, moteur, _ = image_api
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=params))
    assert response.status_code == 422
    assert not moteur.appels and not moteur.previews and not moteur.demarrages


def test_sante_image_passive(tmp_path, monkeypatch):
    module = RegistreModules(ROOT / 'modules').capacites()['image.generer']
    declaration = sys.modules[module.sante.__module__]
    chemins = resoudre_chemins(tmp_path, environ={})
    monkeypatch.setattr(declaration, 'resoudre_chemins', lambda: chemins)
    interdit = Mock(side_effect=AssertionError('Appel moteur interdit'))
    monkeypatch.setattr(FauxMoteurImage, 'start', interdit)
    monkeypatch.setattr(FauxMoteurImage, 'health', interdit)
    avant = set(tmp_path.rglob('*'))
    assert module.sante() == dict(pret=False, installation=False, poids_manquants=module.poids,
                                  poids_manquants_z_image=POIDS_Z_IMAGE)
    assert set(tmp_path.rglob('*')) == avant
    chemins.comfy_dir.mkdir(parents=True)
    creer_poids(chemins, module.poids)
    avant = set(tmp_path.rglob('*'))
    # Les poids Z-Image absents ne rendent pas Qwen indisponible.
    assert module.sante() == dict(pret=True, installation=True, poids_manquants=[],
                                  poids_manquants_z_image=POIDS_Z_IMAGE)
    assert set(tmp_path.rglob('*')) == avant
    creer_poids(chemins, POIDS_Z_IMAGE)
    assert module.sante() == dict(pret=True, installation=True, poids_manquants=[],
                                  poids_manquants_z_image=[])
    interdit.assert_not_called()
    assert module.moteurs == module.besoins == {}


def test_api_z_image_livraison_et_metadonnees(image_api, tmp_path):
    client, moteur, _ = image_api
    creer_poids(resoudre_chemins(tmp_path, environ={}), POIDS_Z_IMAGE)
    capacite = next(c for c in client.get('/api/v1/capacites').json() if c['capacite'] == 'image.generer')
    assert 'z_image' in capacite['parametres']['modele']
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=dict(prompt='paysage', modele='z_image')))
    assert response.status_code == 202, response.text
    demande = attendre(client, response.json()['id'])
    assert demande['etat'] == 'livre', demande
    attendu = dict(prompt='paysage', negatif='', largeur=1024, hauteur=1024, etapes=8, seed=0,
                   mode='t2i', references=[], masque=None, modele='z_image')
    assert moteur.appels == [attendu]
    metadonnees = json.loads(Path(demande['chemins'][0]).with_suffix('.json').read_text(encoding='utf-8'))
    assert metadonnees['modele'] == 'z_image'
    assert metadonnees['params'] == attendu


@pytest.mark.parametrize('fournis,attendus', [
    ({}, {'etapes': 25}),
    ({'modele': 'qwen'}, {'etapes': 25, 'modele': 'qwen'}),
    ({'modele': 'z_image'}, {'etapes': 8, 'modele': 'z_image'}),
    ({'modele': 'z_image', 'etapes': 12}, {'etapes': 12, 'modele': 'z_image'}),
])
def test_normalisation_modele(tmp_path, fournis, attendus):
    chemins = resoudre_chemins(tmp_path, environ={})
    creer_poids(chemins, POIDS_Z_IMAGE)
    outil = OutilImage(None, chemins, {'comfy': FauxMoteurImage()})
    params = dict(fournis, prompt='x')
    resultat = outil.valider(params)
    defauts = dict(prompt='x', negatif='', largeur=1024, hauteur=1024, seed=0,
                   mode='t2i', references=[], masque=None)
    assert resultat == dict(defauts, **attendus)
    assert outil.valider(resultat) == resultat
    assert params == dict(fournis, prompt='x')


@pytest.mark.parametrize('modification,message', [
    ({'mode': 'edit', 'references': ['a.png']}, 'texte vers image'),
    ({'mode': 'edit'}, 'texte vers image'),
    ({'mode': 'inpaint'}, 'texte vers image'),
    ({'references': ['a.png']}, 'texte vers image'),
    ({'masque': 'a.png'}, 'texte vers image'),
    ({'modele': 'autre'}, 'qwen ou z_image'),
    ({'modele': None}, 'qwen ou z_image'),
    ({'modele': ['z_image']}, 'qwen ou z_image'),
    ({'etapes': 31}, 'etapes'),
])
def test_api_z_image_refus(image_api, tmp_path, modification, message):
    client, moteur, _ = image_api
    chemins = resoudre_chemins(tmp_path, environ={})
    creer_poids(chemins, POIDS_Z_IMAGE)
    chemins.inbox_dir.mkdir(parents=True, exist_ok=True)
    (chemins.inbox_dir / 'a.png').write_bytes(png_valide())
    params = dict(prompt='x', modele='z_image')
    params.update(modification)
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=params))
    assert response.status_code == 422, response.text
    assert message in response.text
    assert not moteur.appels and not moteur.demarrages and not getattr(moteur, 'envois', [])


def test_api_z_image_sans_poids(image_api):
    client, moteur, _ = image_api
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=dict(prompt='x', modele='z_image')))
    assert response.status_code == 422, response.text
    assert 'Poids Z-Image absents' in response.text and POIDS_Z_IMAGE[0] in response.text
    assert not moteur.appels and not moteur.demarrages
    response = client.post('/api/v1/demandes', json=dict(
        session='vertia', capacite='image.generer', params=dict(prompt='x', modele='qwen')))
    assert response.status_code == 202, response.text
    assert attendre(client, response.json()['id'])['etat'] == 'livre'


def test_construire_fabriques_compatibles(tmp_path):
    settings, chemins, moteurs = object(), object(), {'comfy': FauxMoteurImage()}
    assert construire(lambda: 'zero', settings, chemins, moteurs) == 'zero'
    assert construire(lambda s, c: (s, c), settings, chemins, moteurs) == (settings, chemins)
    assert construire(lambda s, c, m: (s, c, m), settings, chemins, moteurs) == (settings, chemins, moteurs)
    factice = RegistreModules(Path(__file__).parent / 'fixtures/modules').capacites()['test.echo']
    outil = construire(factice.outils['echo'], settings, chemins, moteurs)
    assert outil.valider({'texte': 'ok'})['texte'] == 'ok'
    assert construire(outil, settings, chemins, moteurs) is outil

    def erreur_interne(s, c, m):
        raise TypeError('Erreur interne')

    with pytest.raises(TypeError, match='Erreur interne'):
        construire(erreur_interne, settings, chemins, moteurs)


def test_capacite_retouche_partage_moteur(image_api):
    client, moteur, app = image_api
    outils = app.state.services.demandes.outils
    assert outils['image.retoucher'][0].adapter is outils['image.generer'][0].adapter is moteur
    assert outils['image.retoucher'][1] is outils['image.generer'][1]
    assert any(c['capacite'] == 'image.retoucher' for c in client.get('/api/v1/capacites').json())
    assert not moteur.appels and not moteur.demarrages
