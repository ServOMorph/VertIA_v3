from __future__ import annotations

import json
import os
import secrets
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from outils.clip.projet import copier_atomiquement, ecrire_json
from outils.galerie_serveur.clips import LectureClip
from outils.galerie_serveur.serveur import creer_serveur
from test_galerie_serveur import ouvrir_session, requete


@pytest.fixture
def clips(tmp_path):
    racine = tmp_path / 'clips'
    dossier = racine / 'ile-test'
    (dossier / '02_script').mkdir(parents=True)
    script = dossier / '02_script' / 'script.md'
    script.write_text('# Île\n<img src=x onerror=alert(1)>', encoding='utf-8')
    (dossier / '13_export').mkdir()
    video = dossier / '13_export' / 'clip.mp4'
    video.write_bytes(b'0123456789')
    etat = dossier / 'projet.json'
    ecrire_json(etat, {'reglages': {'titre': 'Île test', 'duree_s': 20},
                       'etapes': {'script': {'etat': 'fait'}}, 'choix': {'musique': 'prise-test'},
                       'demandes': {'videos.plan.1': {'id': 'identifiant-prive', 'destination': '/interne',
                                                     'params': {'prompt': 'parametre-prive'}}},
                       'durees': {'videos.plan.1': {'empreinte': 31.5}}})
    cle = secrets.token_urlsafe(24)
    with creer_serveur([], cle, tmp_path / 'cache', port=0, dossier_clips=racine) as serveur:
        fil = threading.Thread(target=serveur.serve_forever, kwargs={'poll_interval': 0.01})
        fil.start()
        try:
            yield SimpleNamespace(serveur=serveur, cle=cle, racine=racine, dossier=dossier,
                                  video=video, script=script, etat=etat, tmp=tmp_path)
        finally:
            serveur.shutdown()
            fil.join()


ROUTES = ('/clips', '/clips.css', '/clips.js', '/api/clips', '/api/clips/ile-test', '/clip-fichier/' + '0' * 64)


@pytest.mark.parametrize('route', ROUTES)
def test_routes_clips_protegees_et_lecture_seule(clips, route):
    for methode in ('GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'):
        statut, entetes, corps = requete(clips, route, methode)
        assert statut == 401
        assert entetes['X-Content-Type-Options'] == 'nosniff'
        assert "default-src 'self'" in entetes['Content-Security-Policy']
        if methode == 'HEAD':
            assert not corps
    session = ouvrir_session(clips)
    for methode in ('POST', 'PUT', 'PATCH', 'DELETE'):
        statut, entetes, _ = requete(clips, route, methode, session)
        assert statut == 405 and entetes['Allow'] == 'GET, HEAD'
    for methode in ('GET', 'HEAD'):
        statut, _, corps = requete(clips, route, methode, session)
        assert statut == (404 if route.startswith('/clip-fichier/') else 200)
        if methode == 'HEAD':
            assert corps == b''


def detail(clips, session):
    statut, _, corps = requete(clips, '/api/clips/ile-test', entetes=session)
    assert statut == 200
    return json.loads(corps), corps


def test_inventaire_et_etat_incomplet(clips):
    dossier = clips.dossier
    (dossier / '06_plans').mkdir()
    proposition = {'plans': [{'n': 1, 'debut': 0, 'fin': 4}]}
    ecrire_json(dossier / '06_plans' / 'proposition.json', proposition)
    (dossier / '02_script' / 'ignore.tmp').touch()
    (dossier / '02_script' / 'trop-long.md').write_bytes(b'a' * (1024 * 1024 + 1))
    (dossier / '02_script' / '.brouillons').mkdir()
    (dossier / '02_script' / '.brouillons' / 'cache.md').touch()
    (dossier / 'execution.lock').touch()
    (clips.racine / '.cache').mkdir()
    (clips.racine / 'Nom invalide').mkdir()
    (clips.racine / 'brise').mkdir()
    (clips.racine / 'brise' / 'projet.json').write_bytes(b'{')
    os.utime(clips.racine / 'brise' / 'projet.json', (1_700_000_000, 1_700_000_000))
    session = ouvrir_session(clips)
    statut, _, corps = requete(clips, '/api/clips', entetes=session)
    assert statut == 200
    assert [fiche['nom'] for fiche in json.loads(corps)] == ['ile-test', 'brise']
    projet, corps = detail(clips, session)
    assert projet['titre'] == 'Île test'
    assert projet['etapes']['script']['etat'] == 'fait'
    assert projet['etapes']['montage']['etat'] == 'a_faire'
    assert projet['etapes']['montage']['dependances'] == ['videos', 'plans']
    assert projet['plans'] == proposition
    assert projet['final'] == projet['fichiers']['export'][0]
    assert projet['durees'] == {'videos.plan.1': [31.5]}
    assert projet['demandes'] == [{'cle': 'videos.plan.1', 'identifiant_present': True,
                                    'age_s': projet['demandes'][0]['age_s']}]
    assert projet['demandes'][0]['age_s'] >= 0
    assert all(secret not in corps for secret in (b'identifiant-prive', b'/interne', b'parametre-prive'))
    assert [f['nom'] for f in projet['fichiers']['script']] == ['script.md']
    assert projet['fichiers']['brief'] == []
    statut, _, corps = requete(clips, '/api/clips/brise', entetes=session)
    assert statut == 200 and not json.loads(corps)['etat_disponible']
    clips.etat.unlink()
    projet, _ = detail(clips, session)
    assert not projet['etat_disponible'] and projet['final']
    assert requete(clips, '/api/clips/absent', entetes=session)[0] == 404
    assert requete(clips, '/api/medias', entetes=session)[2] == b'[]'


def test_range_et_textes(clips):
    session = ouvrir_session(clips)
    projet, _ = detail(clips, session)
    route = '/clip-fichier/' + projet['final']['id']
    for methode, attendu in [('GET', b'2345'), ('HEAD', b'')]:
        statut, entetes, corps = requete(clips, route, methode, {**session, 'Range': 'bytes=2-5'})
        assert (statut, corps) == (206, attendu)
        assert entetes['Content-Type'] == 'video/mp4'
        assert entetes['Content-Range'] == 'bytes 2-5/10'
        assert entetes['Content-Length'] == '4'
    statut, entetes, _ = requete(clips, route, entetes={**session, 'Range': 'bytes=20-'})
    assert statut == 416 and entetes['Content-Range'] == 'bytes */10'
    script = projet['fichiers']['script'][0]
    statut, entetes, corps = requete(clips, '/clip-fichier/' + script['id'], entetes=session)
    assert statut == 200 and entetes['Content-Type'] == 'text/plain; charset=utf-8'
    assert corps == clips.script.read_bytes()


def test_traversee_refusee(clips):
    session = ouvrir_session(clips)
    for route in ('/api/clips/../ile-test', '/api/clips/%2e%2e', '/api/clips/ile-test%5c..',
                  '/api/clips/ile-test/projet.json', '/clip-fichier/../projet.json', '/clip-fichier/%2e%2e',
                  '/clip-fichier/' + '0' * 64 + '/projet.json'):
        assert requete(clips, route, entetes=session)[0] == 404


def test_liens_refuses_apres_inventaire(clips):
    session = ouvrir_session(clips)
    projet, _ = detail(clips, session)
    route = '/clip-fichier/' + projet['final']['id']
    assert requete(clips, route, entetes=session)[0] == 200
    dehors = clips.tmp / 'hors-clips'
    dehors.mkdir()
    (dehors / 'clip.mp4').write_bytes(b'exterieur')
    exp = clips.video.parent
    clips.video.unlink()
    exp.rmdir()
    if os.name == 'nt':
        import _winapi

        _winapi.CreateJunction(str(dehors), str(exp))
    else:
        exp.symlink_to(dehors, target_is_directory=True)
    os.link(dehors / 'clip.mp4', clips.script.parent / 'lien.mp4')
    assert requete(clips, route, entetes=session)[0] == 404
    projet, _ = detail(clips, session)
    assert projet['final'] is None
    assert [f['nom'] for f in projet['fichiers']['script']] == ['script.md']


@pytest.mark.skipif(os.name != 'nt', reason='Partage des ouvertures sous Windows')
def test_deplacement_pendant_lecture_windows(clips):
    inventaire = clips.serveur.clips
    identifiant = inventaire.detail('ile-test')['final']['id']
    media = inventaire.fichier(identifiant)
    ancien = clips.video.with_name('ancien.mp4')
    nouveau = clips.tmp / 'nouveau.mp4'
    nouveau.write_bytes(b'nouvelle version')
    with media.ouvrir() as flux:
        assert flux.read(2) == b'01'
        clips.video.replace(ancien)
        copier_atomiquement(nouveau, clips.video)
        assert flux.read() == b'23456789'
    with inventaire.fichier(identifiant).ouvrir() as flux:
        assert flux.read() == b'nouvelle version'


@pytest.mark.skipif(os.name != 'nt', reason='Remplacement de la destination sous Windows')
def test_remplacement_pendant_diffusion_windows(clips):
    ancien = b'a' * (1024 * 1024 + 1)
    clips.video.write_bytes(ancien)
    inventaire = clips.serveur.clips
    identifiant = inventaire.detail('ile-test')['final']['id']
    flux = LectureClip(inventaire.fichier(identifiant))
    assert flux.read(2) == b'aa'
    nouveau = clips.tmp / 'nouveau.mp4'
    nouveau.write_bytes(b'nouvelle version')
    copier_atomiquement(nouveau, clips.video)
    assert flux.read(len(ancien)) == ancien[2:-1]
    assert flux.read(1) == b''
    assert LectureClip(inventaire.fichier(identifiant)).read(1024) == b'nouvelle version'


def test_remplacement_reessaye_apres_permission_error(clips, monkeypatch):
    remplacer = Path.replace
    tentatives = []

    def remplacer_apres_attente(chemin, destination):
        tentatives.append(destination)
        if len(tentatives) == 1:
            raise PermissionError
        return remplacer(chemin, destination)

    monkeypatch.setattr(Path, 'replace', remplacer_apres_attente)
    ecrire_json(clips.etat, {'reglages': {}})
    assert tentatives == [clips.etat, clips.etat]
    assert json.loads(clips.etat.read_text(encoding='utf-8')) == {'reglages': {}}
