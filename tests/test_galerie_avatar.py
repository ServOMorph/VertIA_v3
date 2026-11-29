from __future__ import annotations

import json
import os
import secrets
import subprocess
import threading
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image, PngImagePlugin

import run_galerie
from outils.avatar import composition, questionnaire
from outils.avatar.projet import creer, lire_reponses, modifier_reponses
from outils.clip.portail import Portail
from outils.clip.projet import ecrire_json, empreinte_fichier
from outils.galerie_serveur import serveur as module_galerie
from outils.galerie_serveur.serveur import creer_serveur
from test_galerie_serveur import ouvrir_session, requete


@pytest.fixture
def avatars(tmp_path, monkeypatch):
    racine = tmp_path / 'avatars'
    monkeypatch.setenv('VERTIA_AVATARS_DIR', str(racine))
    cle = secrets.token_urlsafe(24)
    with creer_serveur([], cle, tmp_path / 'cache', port=0, dossier_avatars=racine) as serveur:
        fil = threading.Thread(target=serveur.serve_forever, kwargs={'poll_interval': 0.01})
        fil.start()
        try:
            yield SimpleNamespace(serveur=serveur, cle=cle, racine=racine, dossier=racine / 'essai',
                                  tmp=tmp_path)
        finally:
            serveur.shutdown()
            fil.join()


def image(chemin, couleur):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (48, 84), couleur).save(chemin)
    return chemin


def preparer(avatars):
    creer('essai', 5)
    with modifier_reponses('essai') as donnees:
        questionnaire.repondre(donnees, 'style', 'photo')
        questionnaire.repondre(donnees, 'signe', libre='<img src=x onerror=alert(1)>'.strip('<>'),
                               anglais='consigne-privee')
    reponses = lire_reponses('essai')
    dossier = avatars.dossier
    image(dossier / 'esquisses' / 'e01.png', 'red')
    image(dossier / 'vues' / 'face_001.png', 'blue')
    image(dossier / 'vues' / 'planche.png', 'white')
    generation = dict(
        version=1, choix='e01', compteurs={}, tentatives={},
        demandes={'vue.dos': {'id': 'identifiant-prive', 'empreinte': 'x', 'destination': 'interne'}},
        esquisses=[
            dict(id='e01', graine=5, sha256='a' * 64, fichier='esquisses/e01.png',
                 base=composition.EXTERNE),
            dict(id='e02', graine=6, base='x', params={'prompt': 'parametre-prive'}),
        ],
        vues={}, planche=dict(fichier='vues/planche.png', sources={'face': 'b' * 64}))
    base = composition.base_vue(reponses, generation, 'face')
    generation['vues']['face'] = dict(
        fichier='vues/face_001.png', sha256=empreinte_fichier(dossier / 'vues' / 'face_001.png'),
        base=base, graine=7, methode='fond',
        decor='studio', numero=1, retouche=None)
    generation['planche']['sources']['face'] = generation['vues']['face']['sha256']
    ecrire_json(dossier / 'generation.json', generation)
    return generation


def detail(avatars, session):
    statut, _, corps = requete(avatars, '/api/avatars/essai', entetes=session)
    assert statut == 200
    return json.loads(corps), corps


ROUTES = ('/avatar', '/avatar.css', '/avatar.js', '/api/avatars', '/api/avatars/essai',
          '/avatar-fichier/' + '0' * 64)


@pytest.mark.parametrize('route', ROUTES)
def test_routes_protegees_et_lecture_seule(avatars, route):
    preparer(avatars)
    for methode in ('GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'):
        statut, entetes, corps = requete(avatars, route, methode)
        assert statut == 401
        assert entetes['X-Content-Type-Options'] == 'nosniff'
        assert "default-src 'self'" in entetes['Content-Security-Policy']
        assert b'essai' not in corps
    session = ouvrir_session(avatars)
    for methode in ('POST', 'PUT', 'PATCH', 'DELETE'):
        statut, entetes, _ = requete(avatars, route, methode, session)
        assert statut == 405 and entetes['Allow'] == 'GET, HEAD'
    for methode in ('GET', 'HEAD'):
        statut, entetes, corps = requete(avatars, route, methode, session)
        assert statut == (404 if route.startswith('/avatar-fichier/') else 200)
        assert "default-src 'self'" in entetes['Content-Security-Policy']
        if methode == 'HEAD':
            assert corps == b''


def test_detail_sans_donnees_internes(avatars):
    preparer(avatars)
    session = ouvrir_session(avatars)
    statut, _, corps = requete(avatars, '/api/avatars', entetes=session)
    assert statut == 200 and [a['nom'] for a in json.loads(corps)] == ['essai']
    avatar, corps = detail(avatars, session)
    assert avatar['etat_disponible']
    assert avatar['progression']['repondues'] == 2
    assert [r['id'] for r in avatar['portrait']] == ['style', 'signe']
    assert [(e['id'], e['choisie'], e['a_jour']) for e in avatar['esquisses']] == [('e01', True, True)]
    assert avatar['vues']['face']['etat'] == 'prete'
    assert avatar['vues']['dos'] == {'nom': 'Dos', 'fichier': None, 'etat': 'absente',
                                     'en_cours': True, 'retouchee': False}
    assert avatar['planche']['nom'] == 'planche.png' and avatar['en_cours'] == 1
    for secret in ('identifiant-prive', 'parametre-prive', 'consigne-privee', 'interne', 'sha256',
                   str(avatars.racine)):
        assert secret.encode() not in corps
    with modifier_reponses('essai') as donnees:
        questionnaire.repondre(donnees, 'cheveux_couleur', 'roux')
    assert detail(avatars, session)[0]['vues']['face']['etat'] == 'a_refaire'


def test_questionnaire_seul(avatars):
    creer('essai')
    avatar, _ = detail(avatars, ouvrir_session(avatars))
    assert avatar['etat_disponible'] and avatar['portrait'] == [] and avatar['esquisses'] == []
    assert {vue['etat'] for vue in avatar['vues'].values()} == {'absente'}
    assert avatar['planche'] is None


def test_images_diffusees(avatars):
    preparer(avatars)
    session = ouvrir_session(avatars)
    avatar, _ = detail(avatars, session)
    fichier = avatar['vues']['face']['fichier']
    contenu = (avatars.dossier / 'vues' / 'face_001.png').read_bytes()
    route = '/avatar-fichier/' + fichier['id']
    statut, entetes, corps = requete(avatars, route + '?v=' + fichier['version'], entetes=session)
    assert (statut, corps, entetes['Content-Type']) == (200, contenu, 'image/png')
    statut, _, corps = requete(avatars, route, entetes={**session, 'Range': 'bytes=0-3'})
    assert (statut, corps) == (206, b'\x89PNG')
    assert requete(avatars, route)[0] == 401
    assert requete(avatars, '/media/' + fichier['id'], entetes=session)[0] == 404
    assert requete(avatars, '/api/medias', entetes=session)[2] == b'[]'


def test_traversee_et_fichiers_hors_perimetre(avatars):
    generation = preparer(avatars)
    image(avatars.dossier / '.travail' / 'fond.png', 'grey')
    image(avatars.dossier / 'racine.png', 'grey')
    image(avatars.tmp / 'secret.png', 'green')
    generation['vues']['face']['fichier'] = '../../secret.png'
    generation['esquisses'][0]['fichier'] = str(avatars.tmp / 'secret.png')
    ecrire_json(avatars.dossier / 'generation.json', generation)
    session = ouvrir_session(avatars)
    avatar, _ = detail(avatars, session)
    assert avatar['esquisses'] == [] and avatar['vues']['face']['fichier'] is None
    inventaire = avatars.serveur.avatars
    inventaire.fichier('0' * 64)
    assert sorted(m.chemin.name for m in inventaire.fichiers.values()) == [
        'e01.png', 'face_001.png', 'planche.png']
    for route in ('/api/avatars/..', '/api/avatars/%2e%2e', '/api/avatars/ESSAI',
                  '/api/avatars/essai/reponses.json', '/api/avatars/absent',
                  '/avatar-fichier/../reponses.json', '/avatar-fichier/' + '0' * 64 + '/x'):
        assert requete(avatars, route, entetes=session)[0] == 404


def test_liens_refuses_apres_inventaire(avatars):
    preparer(avatars)
    session = ouvrir_session(avatars)
    avatar, _ = detail(avatars, session)
    route = '/avatar-fichier/' + avatar['vues']['face']['fichier']['id']
    assert requete(avatars, route, entetes=session)[0] == 200
    dehors = avatars.tmp / 'dehors'
    image(dehors / 'face_001.png', 'green')
    vues = avatars.dossier / 'vues'
    for chemin in vues.iterdir():
        chemin.unlink()
    vues.rmdir()
    if os.name == 'nt':
        import _winapi

        _winapi.CreateJunction(str(dehors), str(vues))
    else:
        vues.symlink_to(dehors, target_is_directory=True)
    os.link(dehors / 'face_001.png', avatars.dossier / 'esquisses' / 'lien.png')
    assert requete(avatars, route, entetes=session)[0] == 404
    avatar, _ = detail(avatars, session)
    assert avatar['vues']['face']['fichier'] is None and avatar['planche'] is None
    inventaire = avatars.serveur.avatars
    assert [m.chemin.name for m in inventaire.images(avatars.dossier)] == ['e01.png']


@pytest.mark.parametrize('fichier,contenu', [
    ('reponses.json', b'{'),
    ('reponses.json', b'[]'),
    ('reponses.json', b'{"version": 1, "graine": 1, "reponses": {"style": 3}, "ajouts": [], "historique": []}'),
    ('generation.json', b'{"version": 1}'),
    ('generation.json', b'\xff'),
])
def test_etat_illisible(avatars, fichier, contenu):
    preparer(avatars)
    (avatars.dossier / fichier).write_bytes(contenu)
    avatar, _ = detail(avatars, ouvrir_session(avatars))
    assert not avatar['etat_disponible'] and avatar['portrait'] == [] and avatar['vues'] == {}


def test_dossier_absent(avatars):
    session = ouvrir_session(avatars)
    assert requete(avatars, '/api/avatars', entetes=session)[2] == b'[]'
    assert requete(avatars, '/api/avatars/essai', entetes=session)[0] == 404


def test_page_et_lanceur():
    ressources = module_galerie.RESSOURCES
    index = (ressources / 'index.html').read_text(encoding='utf-8')
    assert index.count('href="/avatar"') == 2
    page = (ressources / 'avatar.html').read_text(encoding='utf-8')
    assert 'style=' not in page and 'onclick=' not in page
    assert page.count('<script') == 1 and 'src="/avatar.js"' in page
    assert 'maxlength="300"' in page and 'id="form-creation"' in page
    script = (ressources / 'avatar.js').read_text(encoding='utf-8')
    assert 'innerHTML' not in script and 'insertAdjacentHTML' not in script
    assert run_galerie.creer_serveur.keywords['dossier_avatars'] == run_galerie.ROOT / 'outputs' / 'avatar'


def test_post_creations_protections(avatars):
    creer('essai')
    route = '/api/avatars/essai/creations'
    session = ouvrir_session(avatars)
    entetes = dict(session, **{'Content-Type': 'application/json', 'X-Galerie': '1'})
    cas = [
        (route, {}, b'{}', 401),
        (route, session, b'{}', 403),
        (route, {**entetes, 'Origin': 'https://ailleurs.example'}, b'{}', 403),
        (route, {**entetes, 'Content-Type': 'text/plain'}, b'{}', 415),
        (route, {**entetes, 'Transfer-Encoding': 'chunked'}, b'{}', 400),
        (route, entetes, b' ' * 2049, 413),
        (route, entetes, b'{"consigne":', 400),
        (route, entetes, b'{"consigne":"Au parc","references":["autre.png"]}', 400),
        (route, entetes, b'{"consigne":"teen"}', 400),
        ('/api/avatars/absent/creations', entetes, b'{"consigne":"Au parc"}', 404),
        ('/api/avatars/%2e%2e/creations', entetes, b'{"consigne":"Au parc"}', 404),
        (route, entetes, b'{"consigne":"Au parc"}', 409),
    ]
    for chemin, headers, corps, attendu in cas:
        statut, headers, resultat = requete(avatars, chemin, 'POST', headers, corps)
        assert statut == attendu
        assert headers['Content-Type'] == 'application/json'
        assert json.loads(resultat).keys() == {'erreur'} and b'teen' not in resultat
    for methode in ('GET', 'HEAD', 'PUT', 'PATCH', 'DELETE'):
        statut, headers, _ = requete(avatars, route, methode, session)
        assert statut == 405 and headers['Allow'] == 'POST'


def test_creation_visible_sur_la_page(avatars, monkeypatch):
    preparer(avatars)
    monkeypatch.setenv('VERTIA_INBOX_DIR', str(avatars.tmp / 'inbox'))
    livraison = avatars.tmp / 'livraison.png'
    meta = PngImagePlugin.PngInfo()
    meta.add_itxt('prompt', 'Sous les lampions')
    pixels = Image.new('RGBA', (48, 84), (255, 165, 0, 128))
    pixels.save(livraison, pnginfo=meta)
    identifiant = 'a' * 32
    attente, liberer = threading.Event(), threading.Event()

    def executer(commande, **_):
        if commande[4] == 'image.generer':
            return subprocess.CompletedProcess(commande, 2, '', f'id={identifiant}\n')
        if commande[4] == 'etat':
            attente.set()
            assert liberer.wait(5)
            return subprocess.CompletedProcess(commande, 0, str(livraison), '')
        assert commande[4:7] == ['retour', identifiant, 'valide']
        return subprocess.CompletedProcess(commande, 0, '', '')

    creations = avatars.serveur.avatars.creations
    creations.portail = Portail(intervalle=0, executer=executer)
    session = ouvrir_session(avatars)
    route = '/api/avatars/essai/creations'
    entetes = dict(session, **{'Content-Type': 'application/json', 'X-Galerie': '1',
                              'Origin': 'https://galerie.example', 'X-Forwarded-Host': 'galerie.example'})
    consigne = b'{"consigne":"Sous les lampions"}'
    try:
        statut, _, corps = requete(avatars, route, 'POST', entetes, consigne.ljust(2048))
        assert statut == 202 and json.loads(corps) == {'numero': 1, 'statut': 'en_cours'}
        assert attente.wait(5)
        assert requete(avatars, route, 'POST', entetes, consigne)[0] == 409
        avatar, corps = detail(avatars, session)
        assert avatar['creations'][0]['statut'] == 'en_cours'
        assert identifiant.encode() not in corps and b'lampions' not in corps
    finally:
        liberer.set()
        if creations.fil is not None:
            creations.fil.join(5)

    assert requete(avatars, route, 'POST', entetes, consigne)[0] == 202
    creations.fil.join(5)
    avatar, corps = detail(avatars, session)
    assert [(c['numero'], c['statut']) for c in avatar['creations']] == [(2, 'livree'), (1, 'livree')]
    assert identifiant.encode() not in corps and b'lampions' not in corps
    fichier = avatar['creations'][0]['fichier']
    url = '/avatar-fichier/' + fichier['id']
    statut, _, contenu = requete(avatars, url, entetes=session)
    assert statut == 200 and b'lampions' not in contenu
    with Image.open(BytesIO(contenu)) as copie:
        assert copie.info == {} and copie.tobytes() == pixels.tobytes()
    assert requete(avatars, url)[0] == 401
    copie = avatars.dossier / 'creations' / fichier['nom']
    copie.unlink()
    os.link(livraison, copie)
    assert requete(avatars, url, entetes=session)[0] == 404
