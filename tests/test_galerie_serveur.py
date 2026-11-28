from __future__ import annotations

import errno
import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from http.client import HTTPConnection
from io import BufferedReader, BytesIO
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from PIL import Image

import run_galerie
from outils.galerie_serveur import serveur as module_galerie
from outils.galerie_serveur.serveur import creer_serveur


@contextmanager
def serveur_de_test(racines, cle, cache):
    with creer_serveur(racines, cle, cache, port=0) as serveur:
        fil = threading.Thread(target=serveur.serve_forever, kwargs={'poll_interval': 0.05})
        fil.start()
        try:
            yield serveur
        finally:
            serveur.shutdown()
            fil.join()


@pytest.fixture
def galerie(tmp_path):
    racine = tmp_path / 'Premier'
    sous_dossier = racine / 'Album'
    sous_dossier.mkdir(parents=True)
    autre = tmp_path / 'Second'
    autre.mkdir()
    image = sous_dossier / 'synthèse-test.png'
    Image.new('RGB', (640, 320), 'red').save(image)
    video = autre / 'mire-test.mp4'
    subprocess.run(
        ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi',
         '-i', 'testsrc=size=640x360:rate=5', '-t', '1', '-c:v', 'libx264', '-pix_fmt',
         'yuv420p', '-threads', '1', str(video)],
        check=True, capture_output=True, timeout=15,
    )
    mtime = time.time() - 60
    os.utime(image, (mtime, mtime))
    (racine / 'ignore.txt').write_text('synthétique', encoding='utf-8')
    cache = tmp_path / 'vignettes'
    cle = secrets.token_urlsafe(24)
    with serveur_de_test([racine, autre], cle, cache) as serveur:
        yield SimpleNamespace(serveur=serveur, image=image, video=video, cache=cache, cle=cle,
                              racine=racine, tmp=tmp_path)


def requete(galerie, chemin, methode='GET', entetes=None, corps=None):
    client = HTTPConnection(*galerie.serveur.server_address, timeout=20)
    try:
        client.request(methode, chemin, corps, entetes or {})
        reponse = client.getresponse()
        return reponse.status, dict(reponse.getheaders()), reponse.read()
    finally:
        client.close()


def ouvrir_session(galerie, *, https=False):
    formulaire = urlencode({'cle': galerie.cle})
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    if https:
        headers['X-Forwarded-Proto'] = 'https'
    statut, entetes, corps = requete(galerie, '/', 'POST', headers, formulaire)
    assert statut == 303
    assert entetes['Location'] == '/'
    assert not corps
    cookie = entetes['Set-Cookie']
    attributs = cookie.split('; ')[1:]
    assert {'Path=/', 'HttpOnly', 'SameSite=Lax', 'Max-Age=604800'} <= set(attributs)
    assert ('Secure' in attributs) == https
    assert galerie.cle not in cookie
    return {'Cookie': cookie.split(';', 1)[0]}


def lister(galerie, entetes):
    statut, headers, corps = requete(galerie, '/api/medias', entetes=entetes)
    assert statut == 200 and headers['Content-Type'] == 'application/json'
    return json.loads(corps)


@pytest.mark.parametrize('route', ['/', '/index.html', '/page.js', '/api/medias', '/api/garder',
                                   '/api/supprimer', '/media/' + '0' * 64, '/vignette/' + '0' * 64,
                                   '/fonts/inconnue.woff2', '/inconnue'])
def test_routes_protegees(galerie, route):
    statut, entetes, corps = requete(galerie, route)
    assert statut == 401
    assert b'<form action="/" method="post">' in corps
    assert b'name="cle"' in corps
    assert b'href="/page.css"' in corps
    assert b'src="/logo.webp"' in corps
    assert b'id="accueil"' not in corps
    assert corps.count(b'<script') == 1
    assert b'<script type="module" src="/connexion.js"></script>' in corps
    assert galerie.image.name not in corps.decode()
    assert str(galerie.racine) not in corps.decode()
    assert str(galerie.video) not in corps.decode()
    assert entetes['X-Content-Type-Options'] == 'nosniff'
    assert entetes['Referrer-Policy'] == 'no-referrer'
    assert entetes['X-Robots-Tag'] == 'noindex'
    assert entetes['Cache-Control'] == 'private, no-store'
    assert "default-src 'self'" in entetes['Content-Security-Policy']


def test_ressources_publiques(galerie, tmp_path, monkeypatch):
    ressources = {
        '/connexion.js': ('text/javascript; charset=utf-8', b'function connecterDepuisFragment()'),
        '/page.css': ('text/css; charset=utf-8', b'@font-face'),
        '/logo.webp': ('image/webp', b'RIFF'),
        '/fonts/inter-latin.woff2': ('font/woff2', b'wOF2'),
        '/fonts/space-grotesk-latin.woff2': ('font/woff2', b'wOF2'),
    }
    assert set(module_galerie.STATIQUES_PUBLIQUES) == set(ressources)
    statiques = tmp_path / 'statiques'
    (statiques / 'fonts').mkdir(parents=True)
    for route in ressources:
        nom = route.removeprefix('/')
        if nom == 'logo.webp':
            Image.new('RGB', (10, 10)).save(statiques / nom)
        else:
            shutil.copyfile(module_galerie.RESSOURCES / nom, statiques / nom)
    monkeypatch.setattr(module_galerie, 'RESSOURCES', statiques)
    for route, (mime, signature) in ressources.items():
        statut, entetes, corps = requete(galerie, route)
        assert statut == 200 and entetes['Content-Type'] == mime
        assert corps.startswith(signature)
        assert entetes['Content-Security-Policy'] == module_galerie.CSP
        statut_head, entetes_head, corps_head = requete(galerie, route, 'HEAD')
        assert statut_head == 200 and corps_head == b''
        assert entetes_head['Content-Type'] == mime
        assert int(entetes_head['Content-Length']) == len(corps)
    assert requete(galerie, '/page.css', 'POST')[0] == 401


def test_accueil_authentifie(galerie):
    session = ouvrir_session(galerie)
    statut, entetes, corps = requete(galerie, '/', entetes=session)
    assert statut == 200
    assert entetes['Content-Security-Policy'] == module_galerie.CSP
    assert b'<main id="accueil"' in corps
    assert b'<title>Galerie VertIA</title>' in corps
    assert b'id="entrer" class="bouton-principal" type="button">Entrer' in corps
    assert b'<main id="galerie" hidden>' in corps
    assert b'id="titre-galerie" tabindex="-1"' in corps
    assert b'id="retour-accueil"' in corps
    assert b'<form' not in corps
    assert galerie.image.name.encode() not in corps


def test_authentification_et_silence(galerie, capfd):
    sans_cle = requete(galerie, '/')
    for cle in (galerie.cle, 'incorrecte', ''):
        statut, headers, corps = requete(galerie, f'/?{urlencode({"cle": cle})}')
        assert statut == sans_cle[0] == 401
        assert 'Set-Cookie' not in headers and 'Location' not in headers
        assert corps == sans_cle[2] and galerie.cle.encode() not in corps
    assert requete(galerie, '/api/medias', entetes={'Cookie': 'galerie_session=invalide'})[0] == 401
    formulaire = {'Content-Type': 'application/x-www-form-urlencoded'}
    assert requete(galerie, '/', 'POST', formulaire, 'cle=incorrecte')[0] == 401
    assert requete(galerie, '/', 'POST', formulaire, 'cle=' + 'a' * 1024)[0] == 401
    assert requete(galerie, '/', entetes=ouvrir_session(galerie))[0] == 200
    entetes = ouvrir_session(galerie, https=True)
    for route in ('/', '/page.js', '/page.css'):
        assert requete(galerie, route, entetes=entetes)[0] == 200
    liste = lister(galerie, entetes)
    assert [media['nom'] for media in liste] == [galerie.video.name, galerie.image.name]
    assert [media['chemin'] for media in liste] == [str(galerie.video), str(galerie.image)]
    assert [media['dossier'] for media in liste] == ['Second', 'Premier/Album']
    assert [media['type'] for media in liste] == ['video', 'image']
    assert [media['taille'] for media in liste] == [galerie.video.stat().st_size, galerie.image.stat().st_size]
    assert datetime.fromisoformat(liste[0]['date']) > datetime.fromisoformat(liste[1]['date'])
    assert all(len(media['id']) == 64 and '.' not in media['id'] for media in liste)
    assert requete(galerie, '/media/' + liste[0]['id'], entetes=entetes)[0] == 200
    assert capfd.readouterr() == ('', '')


def test_expiration_et_format_session(galerie, monkeypatch):
    instant = 1_700_000_000
    monkeypatch.setattr(module_galerie, 'time', SimpleNamespace(time=lambda: instant, monotonic=time.monotonic))
    session = ouvrir_session(galerie)
    assert ouvrir_session(galerie) != session
    jeton = session['Cookie'].split('=', 1)[1]
    expiration, alea, signature = jeton.split('.')
    assert int(expiration) == instant + 604800

    dernier_caractere = '1' if signature[-1] == '0' else '0'
    falsifies = (
        f'{expiration}.{alea}.{signature[:-1]}{dernier_caractere}',
        f'{int(expiration) + 1}.{alea}.{signature}',
        f'{expiration}.{alea[:-1]}.{signature}',
        f'{expiration}.{alea}.{signature}.0',
        f'0{jeton}',
    )
    for invalide in falsifies:
        assert requete(galerie, '/', entetes={'Cookie': f'{module_galerie.COOKIE}={invalide}'})[0] == 401
    instant = int(expiration) - 1
    assert requete(galerie, '/', entetes=session)[0] == 200
    instant += 1
    assert requete(galerie, '/', entetes=session)[0] == 401


def test_attentes_reservees_aux_cles_invalides(galerie, monkeypatch):
    session = ouvrir_session(galerie)
    quatre_attentes = threading.Event()
    terminer = threading.Event()
    verrou = threading.Lock()
    nombre = 0

    def attendre(duree):
        nonlocal nombre
        assert duree == 1
        with verrou:
            nombre += 1
            if nombre == 4:
                quatre_attentes.set()
        assert terminer.wait(5)

    monkeypatch.setattr(module_galerie, 'time', SimpleNamespace(
        monotonic=time.monotonic, time=time.time, sleep=attendre,
    ))
    formulaire = {'Content-Type': 'application/x-www-form-urlencoded'}
    with ThreadPoolExecutor(max_workers=4) as executant:
        tentatives = [executant.submit(requete, galerie, '/', 'POST', formulaire, 'cle=incorrecte')
                      for _ in range(4)]
        try:
            assert quatre_attentes.wait(5)
            assert requete(galerie, '/api/medias')[0] == 401
            assert requete(galerie, '/', 'POST', formulaire, 'autre=champ')[0] == 401
            assert requete(galerie, '/?cle=incorrecte')[0] == 401
            assert requete(galerie, '/', 'POST', formulaire, 'cle=incorrecte')[0] == 401
            assert requete(galerie, '/api/medias', entetes=session)[0] == 200
        finally:
            terminer.set()
        assert [tentative.result()[0] for tentative in tentatives] == [401] * 4
    assert nombre == 4


def test_lecture_anonyme_bornee_par_une_echeance(monkeypatch):
    instant = 0
    delais = []
    monkeypatch.setattr(module_galerie, 'time', SimpleNamespace(monotonic=lambda: instant))
    connexion = SimpleNamespace(settimeout=delais.append)
    with module_galerie.LectureRequete(BytesIO(b'abc'), connexion, 2) as lecture:
        assert lecture.readinto(bytearray(1)) == 1
        instant = 1
        assert lecture.readinto(bytearray(1)) == 1
        instant = 2
        with pytest.raises(TimeoutError):
            lecture.readinto(bytearray(1))
    assert delais == [2, 1]


def test_ranges_et_head(galerie):
    entetes = ouvrir_session(galerie)
    video = galerie.video.read_bytes()
    route = '/media/' + lister(galerie, entetes)[0]['id']
    for plage, debut, fin in [('bytes=1-12', 1, 12), ('bytes=-5', len(video) - 5, len(video) - 1),
                              ('bytes=25-', 25, len(video) - 1)]:
        statut, headers, corps = requete(galerie, route, entetes={**entetes, 'Range': plage})
        assert statut == 206 and headers['Accept-Ranges'] == 'bytes'
        assert headers['Content-Range'] == f'bytes {debut}-{fin}/{len(video)}'
        assert headers['Content-Length'] == str(fin - debut + 1)
        assert corps == video[debut:fin + 1]
    for plage in [f'bytes={len(video)}-', 'bytes=22-1', 'bytes=0-3,5-6', 'bytes=-0']:
        statut, headers, corps = requete(galerie, route, entetes={**entetes, 'Range': plage})
        assert statut == 416 and headers['Content-Range'] == f'bytes */{len(video)}' and not corps
    statut, headers, corps = requete(galerie, route, 'HEAD', entetes)
    assert statut == 200 and headers['Content-Length'] == str(len(video)) and not corps
    statut, headers, corps = requete(galerie, route, 'HEAD', {**entetes, 'Range': 'bytes=0-9'})
    assert statut == 206 and headers['Content-Length'] == '10' and not corps


def test_deconnexion_pendant_lecture(galerie, capfd):
    with galerie.video.open('r+b') as video:
        video.truncate(8 * 1024 * 1024)
    entetes = ouvrir_session(galerie)
    route = '/media/' + lister(galerie, entetes)[0]['id']
    with socket.create_connection(galerie.serveur.server_address, timeout=5) as client:
        format_linger = 'HH' if sys.platform == 'win32' else 'ii'
        client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack(format_linger, 1, 0))
        client.sendall(f'GET {route} HTTP/1.0\r\nCookie: {entetes["Cookie"]}\r\n\r\n'.encode('ascii'))
        with client.makefile('rb') as reponse:
            assert b'200 OK' in reponse.readline()
    assert requete(galerie, route, 'HEAD', entetes)[0] == 200
    assert capfd.readouterr() == ('', '')


def test_traversee_et_remplacement(galerie):
    entetes = ouvrir_session(galerie)
    image = lister(galerie, entetes)[1]
    for route in ('/media/' + '0' * 64, '/vignette/' + '0' * 64, '/media/../page.js',
                  '/media/%2e%2e%2fpage.js', '/media/..%5cpage.js', '/vignette/../' + image['id']):
        assert requete(galerie, route, entetes=entetes)[0] == 404
    galerie.image.unlink()
    for route in ('/media/', '/vignette/'):
        assert requete(galerie, route + image['id'], entetes=entetes)[0] == 404


def test_ignore_liens_et_jonctions(galerie):
    exterieur = galerie.tmp / 'Exterieur'
    exterieur.mkdir()
    Image.new('RGB', (10, 10)).save(exterieur / 'hors-racine.png')
    image = lister(galerie, ouvrir_session(galerie))[1]
    galerie.image.unlink()
    galerie.image.parent.rmdir()
    if sys.platform == 'win32':
        import _winapi

        _winapi.CreateJunction(str(exterieur), str(galerie.image.parent))
    else:
        galerie.image.parent.symlink_to(exterieur, target_is_directory=True)
    try:
        entetes = ouvrir_session(galerie)
        assert requete(galerie, '/media/' + image['id'], entetes=entetes)[0] == 404
        assert poster_tri(galerie, '/api/supprimer', confirmer_suppression(image), entetes)[0] == 404
        assert (exterieur / 'hors-racine.png').is_file()
        galerie.serveur.inventaire.expiration = 0
        assert [media['nom'] for media in lister(galerie, entetes)] == [galerie.video.name]
    finally:
        if sys.platform == 'win32':
            galerie.image.parent.rmdir()
        else:
            galerie.image.parent.unlink()


def test_vignettes_cache_et_repli(galerie):
    invalide = galerie.racine / 'illisible.png'
    invalide.write_bytes(b'pas une image')
    entetes = ouvrir_session(galerie)
    medias = {media['nom']: media['id'] for media in lister(galerie, entetes)}
    dimensions = {galerie.image.name: (400, 200), galerie.video.name: (400, 225), invalide.name: (400, 250)}
    for nom, taille in dimensions.items():
        statut, headers, corps = requete(galerie, '/vignette/' + medias[nom], entetes=entetes)
        assert statut == 200 and headers['Content-Type'] == 'image/jpeg'
        with Image.open(BytesIO(corps)) as miniature:
            assert miniature.format == 'JPEG' and miniature.size == taille
    cache = sorted(galerie.cache.glob('*.jpg'))
    assert len(cache) == 2
    dates = [fichier.stat().st_mtime_ns for fichier in cache]
    assert requete(galerie, '/vignette/' + medias[galerie.image.name], entetes=entetes)[0] == 200
    assert [fichier.stat().st_mtime_ns for fichier in cache] == dates
    Image.new('RGB', (480, 320), 'blue').save(galerie.image)
    galerie.serveur.inventaire.expiration = 0
    assert requete(galerie, '/vignette/' + medias[galerie.image.name], entetes=entetes)[0] == 200
    assert len(list(galerie.cache.glob('*.jpg'))) == 3


def test_demarrage_et_lien(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(run_galerie, 'DONNEES', tmp_path)
    dossiers = [tmp_path / 'photos', tmp_path / 'videos']
    racines = [option for dossier in dossiers for option in ('--dossier', str(dossier))]

    def servir(dossiers_recus, cle, cache, port):
        assert dossiers_recus == dossiers and cache == tmp_path / 'vignettes' and port == 5011
        assert cle == (tmp_path / 'cle.txt').read_text(encoding='ascii').strip()

        class ServeurFictif:
            inventaire = SimpleNamespace(obtenir=lambda: {})

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def serve_forever(self):
                return None

        return ServeurFictif()

    monkeypatch.setattr(run_galerie, 'creer_serveur', servir)
    monkeypatch.setattr(sys, 'argv', ['run_galerie.py', '--port', '5011', *racines])
    run_galerie.main()
    cle = (tmp_path / 'cle.txt').read_text(encoding='ascii').strip()
    assert len(cle) == 32
    sortie = capsys.readouterr()
    assert sortie.out.splitlines() == ['http://127.0.0.1:5011/', 'Médias : 0', f'Fichier de clé : {tmp_path / "cle.txt"}']
    assert not sortie.err
    monkeypatch.setattr(sys, 'argv', ['run_galerie.py', '--port', '5011', '--lien'])
    run_galerie.main()
    assert capsys.readouterr().out == f'http://127.0.0.1:5011/#cle={cle}\n'


def test_echec_rotation_preserve_cle(tmp_path, monkeypatch):
    chemin = tmp_path / 'cle.txt'
    cle = run_galerie.charger_cle(chemin)

    def remplacer(provisoire, destination):
        assert provisoire.parent == destination.parent == tmp_path
        assert provisoire != destination == chemin
        assert run_galerie.charger_cle(chemin) == cle
        raise PermissionError

    monkeypatch.setattr(Path, 'replace', remplacer)
    with pytest.raises(PermissionError):
        run_galerie.creer_cle(chemin, remplacer=True)
    assert run_galerie.charger_cle(chemin) == cle
    assert list(tmp_path.iterdir()) == [chemin]


def poster_tri(galerie, route, donnees, session, **entetes):
    headers = {'X-Galerie': '1', 'Content-Type': 'application/json', **session, **entetes}
    return requete(galerie, route, 'POST', headers, json.dumps(donnees))


def confirmer_suppression(media):
    return {'id': media['id'], 'confirmation': True, 'version': media['version']}


def requete_sans_ecoute(tri, inventaire, route, donnees=None):
    cle = secrets.token_bytes(32)
    session = module_galerie.creer_session(cle)
    serveur = SimpleNamespace(tri=tri, inventaire=inventaire, cle=cle)
    methode = 'GET' if donnees is None else 'POST'
    entetes = f'{methode} {route} HTTP/1.0\r\nCookie: {module_galerie.COOKIE}={session}\r\n'
    corps = b''
    if donnees is not None:
        corps = json.dumps(donnees).encode('ascii')
        entetes += f'X-Galerie: 1\r\nContent-Type: application/json\r\nContent-Length: {len(corps)}\r\n'
    requete = (entetes + '\r\n').encode('ascii') + corps
    reponse = BytesIO()
    connexion = SimpleNamespace(makefile=lambda *args: BufferedReader(BytesIO(requete)),
                                settimeout=lambda delai: None, sendall=reponse.write)
    module_galerie.RequeteGalerie(connexion, ('127.0.0.1', 0), serveur)
    entetes_reponse, contenu = reponse.getvalue().split(b'\r\n\r\n', 1)
    return int(entetes_reponse.split(b' ', 2)[1]), json.loads(contenu) if contenu else None


@pytest.fixture
def doublons(tmp_path):
    racine = tmp_path / 'Photos'
    chemins = [racine / dossier / 'synthese.png' for dossier in ('Album', 'Autre', '.travail')]
    maintenant = time.time()
    for index, chemin in enumerate(chemins):
        chemin.parent.mkdir(parents=True)
        chemin.write_bytes(b'synthese')
        date = maintenant - (30 - index) * 60
        os.utime(chemin, (date, date))
    tri = module_galerie.Tri(tmp_path / 'tri')
    inventaire = module_galerie.Inventaire([racine], secrets.token_bytes(32), tri.corbeille)
    return tri, inventaire, chemins


def test_vedettes_en_tete_de_l_api(tmp_path):
    racine = tmp_path / 'medias'
    fichiers = [
        ('video_longue/ancienne.mp4', b'ancienne', 1),
        ('video_longue/copie.mp4', b'doublon', 2),
        ('album/representant.mp4', b'doublon', 3),
        ('video_longue/recente.mp4', b'recente', 4),
        ('video_longue/sous_dossier/imbriquee.mp4', b'imbriquee', 5),
        ('album/video_longue/autre.mp4', b'autre', 6),
        ('video_longue/image.png', b'image', 7),
    ]
    for nom, contenu, decalage in fichiers:
        chemin = racine / nom
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_bytes(contenu)
        os.utime(chemin, (1_700_000_000 + decalage,) * 2)

    tri = module_galerie.Tri(tmp_path / 'tri')
    inventaire = module_galerie.Inventaire([racine], secrets.token_bytes(32), tri.corbeille)
    statut, medias = requete_sans_ecoute(tri, inventaire, '/api/medias')
    assert statut == 200
    assert [media['nom'] for media in medias] == [
        'recente.mp4', 'representant.mp4', 'ancienne.mp4', 'image.png', 'autre.mp4', 'imbriquee.mp4',
    ]
    assert all(media['vedette'] is (index < 3) for index, media in enumerate(medias))
    assert medias[1]['copies'] == 2


def test_badge_vedette_dans_la_page():
    page = (module_galerie.RESSOURCES / 'index.html').read_text(encoding='utf-8')
    assert '<span class="badge-vedette">Vidéo longue</span>' in page
    visionneuse = page.split('<dialog id="visionneuse"', 1)[1].split('</dialog>', 1)[0]
    assert '<span id="vedette-active" hidden></span>' in visionneuse


def test_doublons_regroupes_et_cache_persistant(doublons, monkeypatch):
    tri, inventaire, (ancien, representant, travail) = doublons
    different = ancien.with_name('different.png')
    different.write_bytes(b'distinct')
    unique = ancien.with_name('unique.png')
    unique.write_bytes(b'unique')
    calculer = tri.empreintes.calculer
    calculs = []

    def empreinte(media):
        calculs.append(media.chemin)
        return calculer(media)

    monkeypatch.setattr(module_galerie.Empreintes, 'calculer', staticmethod(empreinte))
    statut, medias = requete_sans_ecoute(tri, inventaire, '/api/medias')
    assert statut == 200
    groupe = next(media for media in medias if media['copies'] == 3)
    assert groupe['chemin'] == str(representant) and groupe['dossier'] == 'Photos/Autre'
    assert groupe['dossiers'] == ['Photos/.travail', 'Photos/Album', 'Photos/Autre']
    assert {media['nom'] for media in medias if media['copies'] == 1} == {different.name, unique.name}
    assert set(calculs) == {ancien, representant, travail, different}
    assert set(json.loads((tri.dossier / 'empreintes.json').read_text(encoding='utf-8'))) == {
        str(chemin) for chemin in calculs
    }
    calculs.clear()
    redemarrage = module_galerie.Tri(tri.dossier)
    assert redemarrage.lister(inventaire) == medias
    assert calculs == []


@pytest.mark.parametrize('cache_existant', [False, True])
def test_doublon_illisible_ou_modifie_pendant_le_hash(doublons, monkeypatch, cache_existant):
    tri, inventaire, (ancien, _, _) = doublons
    if cache_existant:
        assert tri.lister(inventaire)[0]['copies'] == 3
    ouvrir = module_galerie.Media.ouvrir

    @contextmanager
    def ouvrir_instable(media, *, sans_ecriture):
        assert sans_ecriture
        if media.chemin == ancien and cache_existant:
            raise PermissionError
        with ouvrir(media) as fichier:
            if media.chemin == ancien:
                os.utime(ancien, ns=(media.info.st_atime_ns, media.info.st_mtime_ns + 1_000_000_000))
            yield fichier

    monkeypatch.setattr(module_galerie.Media, 'ouvrir', ouvrir_instable)
    assert {media['copies']: media['chemin'] for media in tri.lister(inventaire)}[1] == str(ancien)
    assert sorted(media['copies'] for media in tri.lister(inventaire)) == [1, 2]
    assert str(ancien) not in tri.empreintes.cache


@pytest.mark.skipif(os.name != 'nt', reason='Partage de fichier Windows')
def test_doublon_ouvert_en_ecriture(doublons):
    tri, inventaire, (ancien, _, _) = doublons
    assert tri.lister(inventaire)[0]['copies'] == 3
    with ancien.open('r+b'):
        assert sorted(media['copies'] for media in tri.lister(inventaire)) == [1, 2]
    assert tri.lister(inventaire)[0]['copies'] == 3


def test_tri_sur_tous_les_doublons(doublons):
    tri, inventaire, chemins = doublons
    marque = hashlib.sha256(os.fsencode(chemins[0])).hexdigest()
    tri.enregistrer_gardes({marque})
    media, = tri.lister(inventaire)
    assert media['garde']
    suppression = confirmer_suppression(media)
    statut, erreur = requete_sans_ecoute(tri, inventaire, '/api/supprimer', suppression)
    assert statut == 409 and 'gardé' in erreur['erreur']
    assert all(chemin.is_file() for chemin in chemins)
    for garde in (True, False):
        donnees = {'id': media['id'], 'garde': garde}
        assert requete_sans_ecoute(tri, inventaire, '/api/garder', donnees)[0] == 204
        attendues = {hashlib.sha256(os.fsencode(chemin)).hexdigest() for chemin in chemins} if garde else set()
        assert tri.lire_gardes() == attendues
    assert requete_sans_ecoute(tri, inventaire, '/api/supprimer', suppression)[0] == 204
    assert all(not chemin.exists() for chemin in chemins)
    assert tri.lister(inventaire) == []
    journal = (tri.dossier / 'journal.jsonl').read_text(encoding='utf-8').splitlines()
    assert [json.loads(ligne)['etat'] for ligne in journal] == ['prevu', 'fait'] * 3
    assert [chemin.read_bytes() for chemin in tri.corbeille.rglob('*.png')] == [b'synthese'] * 3


@pytest.mark.parametrize('changement', ['ajout', 'retrait', 'contenu', 'date', 'travail_recent'])
def test_refus_global_si_un_doublon_change(doublons, changement):
    tri, inventaire, (ancien, representant, travail) = doublons
    if changement == 'travail_recent':
        os.utime(travail, None)
    media, = tri.lister(inventaire)
    if changement == 'ajout':
        copie = ancien.with_name('copie.png')
        shutil.copy2(ancien, copie)
    elif changement == 'retrait':
        ancien.unlink()
    elif changement == 'contenu':
        ancien.write_bytes(b'distinct')
    elif changement == 'date':
        os.utime(ancien, None)
    statut, erreur = requete_sans_ecoute(tri, inventaire, '/api/supprimer', confirmer_suppression(media))
    assert statut == 409
    attendu = 'Fichier de travail récent' if changement == 'travail_recent' else 'a changé'
    assert attendu in erreur['erreur']
    assert not tri.corbeille.exists()
    assert representant.is_file() and travail.is_file()
    assert ancien.exists() == (changement != 'retrait')
    if changement != 'travail_recent':
        nouvelle = next(entree for entree in tri.lister(inventaire) if entree['copies'] > 1)
        assert nouvelle['version'] != media['version']


def test_refus_global_si_un_dossier_de_doublon_devient_un_lien(doublons):
    tri, inventaire, (ancien, representant, travail) = doublons
    media, = tri.lister(inventaire)
    exterieur = tri.dossier.parent / 'Exterieur'
    ancien.parent.rename(exterieur)
    if sys.platform == 'win32':
        import _winapi

        _winapi.CreateJunction(str(exterieur), str(ancien.parent))
    else:
        ancien.parent.symlink_to(exterieur, target_is_directory=True)
    try:
        statut, erreur = requete_sans_ecoute(tri, inventaire, '/api/supprimer', confirmer_suppression(media))
        assert statut == 409 and 'a changé' in erreur['erreur']
        assert not tri.corbeille.exists()
        assert representant.is_file() and travail.is_file()
        assert (exterieur / ancien.name).read_bytes() == b'synthese'
    finally:
        if sys.platform == 'win32':
            ancien.parent.rmdir()
        else:
            ancien.parent.unlink()


@pytest.mark.parametrize('journal_final', [False, True])
def test_echec_partiel_doublons_compte_les_exemplaires_deplaces(doublons, monkeypatch, journal_final):
    tri, inventaire, chemins = doublons
    media, = tri.lister(inventaire)
    if journal_final:
        journaliser = tri.journaliser

        def journal_interrompu(fichier, evenement, etat):
            if etat == 'fait':
                raise OSError(errno.ENOSPC, 'Journal indisponible')
            journaliser(fichier, evenement, etat)

        monkeypatch.setattr(tri, 'journaliser', journal_interrompu)
    else:
        renommer = Path.rename

        def verrouille(origine, destination):
            if origine == chemins[1]:
                raise PermissionError(errno.EACCES, str(origine))
            return renommer(origine, destination)

        monkeypatch.setattr(Path, 'rename', verrouille)
    statut, erreur = requete_sans_ecoute(tri, inventaire, '/api/supprimer', confirmer_suppression(media))
    assert statut == 409 and '1 exemplaire déplacé' in erreur['erreur']
    assert all(str(chemin) not in erreur['erreur'] for chemin in chemins)
    assert sum(chemin.is_file() for chemin in chemins) == 2
    destination, = tri.corbeille.rglob('*.png')
    assert destination.read_bytes() == b'synthese'
    assert tri.lister(inventaire)[0]['copies'] == 2


@pytest.mark.parametrize('rafraichir', [False, True])
@pytest.mark.parametrize('champ', ['taille', 'date'])
def test_confirmation_refuse_version_perimee(galerie, rafraichir, champ):
    session = ouvrir_session(galerie)
    avant = lister(galerie, session)[1]
    info = galerie.image.stat()
    if champ == 'taille':
        with galerie.image.open('ab') as fichier:
            fichier.write(b'x')
        mtime = info.st_mtime_ns
    else:
        mtime = info.st_mtime_ns + 100
    os.utime(galerie.image, ns=(info.st_atime_ns, mtime))
    if rafraichir:
        galerie.serveur.inventaire.invalider()
    statut, _, corps = poster_tri(galerie, '/api/supprimer', confirmer_suppression(avant), session)
    assert statut == 409 and 'a changé' in json.loads(corps)['erreur']
    assert galerie.image.is_file()
    apres = next(media for media in lister(galerie, session) if media['id'] == avant['id'])
    assert apres['version'] != avant['version']
    assert poster_tri(galerie, '/api/supprimer', confirmer_suppression(apres), session)[0] == 204


def test_garde_persistante_et_suppression_refusee(tmp_path):
    racine = tmp_path / 'Photos'
    racine.mkdir()
    image = racine / 'synthese.png'
    Image.new('RGB', (10, 10)).save(image)
    cle, cache = secrets.token_urlsafe(24), tmp_path / 'galerie' / 'vignettes'
    for attendue, nouvelle in [(False, True), (True, False), (False, False)]:
        with serveur_de_test([racine], cle, cache) as serveur:
            galerie = SimpleNamespace(serveur=serveur, cle=cle)
            session = ouvrir_session(galerie)
            media, = lister(galerie, session)
            assert media['garde'] is attendue
            if attendue:
                statut, _, corps = poster_tri(galerie, '/api/supprimer', confirmer_suppression(media), session)
                assert statut == 409 and 'gardé' in json.loads(corps)['erreur']
                assert image.is_file()
                assert not (cache.parent / 'corbeille').exists()
            assert poster_tri(galerie, '/api/garder', {'id': media['id'], 'garde': nouvelle}, session)[0] == 204
            assert lister(galerie, session)[0]['garde'] is nouvelle


def test_migration_garde_et_rotation_de_cle(tmp_path, monkeypatch, capsys):
    racine = tmp_path / 'Photos'
    racine.mkdir()
    image = racine / 'synthese.png'
    Image.new('RGB', (10, 10)).save(image)
    cache = tmp_path / 'vignettes'
    chemin_cle = tmp_path / 'cle.txt'
    cle = run_galerie.charger_cle(chemin_cle)
    absent = 'f' * 64
    etat = tmp_path / 'gardes.json'
    with serveur_de_test([racine], cle, cache) as serveur:
        galerie = SimpleNamespace(serveur=serveur, cle=cle)
        session = ouvrir_session(galerie)
        ancien_cookie = hmac.digest(cle.encode('utf-8'), b'session', 'sha256').hex()
        assert requete(galerie, '/', entetes={'Cookie': f'{module_galerie.COOKIE}={ancien_cookie}'})[0] == 401
        ancien = lister(galerie, session)[0]['id']
        etat.write_text(json.dumps([ancien, absent]), encoding='utf-8')
        assert lister(galerie, session)[0]['garde']
        assert set(json.loads(etat.read_text(encoding='utf-8'))) == {
            hashlib.sha256(os.fsencode(image)).hexdigest(), absent,
        }

    with serveur_de_test([racine], cle, cache) as serveur:
        assert lister(SimpleNamespace(serveur=serveur), session)[0]['garde']

    etat_avant = etat.read_bytes()
    monkeypatch.setattr(run_galerie, 'DONNEES', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['run_galerie.py', '--nouvelle-cle', '--port', '5011'])

    def ne_pas_servir(*args):
        pytest.fail('La rotation a tenté de démarrer la galerie.')

    monkeypatch.setattr(run_galerie, 'creer_serveur', ne_pas_servir)
    run_galerie.main()
    nouvelle_cle = run_galerie.charger_cle(chemin_cle)
    assert nouvelle_cle != cle and etat.read_bytes() == etat_avant
    assert capsys.readouterr().out.splitlines() == [f'http://127.0.0.1:5011/#cle={nouvelle_cle}',
                                                  'Relancez la galerie pour appliquer la nouvelle clé.']
    with serveur_de_test([racine], nouvelle_cle, cache) as serveur:
        galerie = SimpleNamespace(serveur=serveur, cle=nouvelle_cle)
        assert requete(galerie, '/', entetes=session)[0] == 401
        nouvelle_session = ouvrir_session(galerie)
        media, = lister(galerie, nouvelle_session)
        assert media['id'] != ancien and media['garde']
        assert poster_tri(galerie, '/api/supprimer', confirmer_suppression(media), nouvelle_session)[0] == 409
        assert poster_tri(galerie, '/api/garder', {'id': media['id'], 'garde': False}, nouvelle_session)[0] == 204
        assert json.loads(etat.read_text(encoding='utf-8')) == [absent]


@pytest.mark.parametrize('entre_volumes', [False, True])
def test_corbeille_journal_et_absence_ecrasement(galerie, monkeypatch, entre_volumes):
    if entre_volumes:
        def autre_volume(*args):
            raise OSError(errno.EXDEV, 'Volumes différents')

        monkeypatch.setattr(Path, 'rename', autre_volume)
    session = ouvrir_session(galerie)
    for couleur in ('red', 'blue'):
        Image.new('RGB', (13, 10), couleur).save(galerie.image)
        galerie.serveur.inventaire.invalider()
        media = next(media for media in lister(galerie, session) if media['type'] == 'image')
        identifiant = media['id']
        donnees = confirmer_suppression(media)
        assert poster_tri(galerie, '/api/supprimer', donnees, session)[0] == 204
        assert not galerie.image.exists()
        assert all(media['id'] != identifiant for media in lister(galerie, session))
        assert poster_tri(galerie, '/api/supprimer', donnees, session)[0] == 404

    journal = galerie.tmp / 'journal.jsonl'
    lignes = [json.loads(ligne) for ligne in journal.read_text(encoding='utf-8').splitlines()]
    assert [ligne['etat'] for ligne in lignes] == ['prevu', 'fait'] * 2
    for prevu, fait in zip(lignes[::2], lignes[1::2]):
        assert prevu | {'etat': 'fait'} == fait
    lignes = lignes[1::2]
    destinations = [Path(ligne['destination']) for ligne in lignes]
    assert destinations[0] != destinations[1]
    for ligne, destination, pixel in zip(lignes, destinations, [(255, 0, 0), (0, 0, 255)]):
        assert datetime.fromisoformat(ligne['date']).tzinfo is not None
        assert Path(ligne['origine']) == galerie.image
        relative = destination.relative_to(galerie.tmp / 'corbeille')
        assert relative.parts[1:] == ('Premier', 'Album', galerie.image.name)
        with Image.open(destination) as image:
            assert image.getpixel((0, 0)) == pixel
    with serveur_de_test([galerie.tmp, galerie.tmp / 'corbeille'], galerie.cle, galerie.cache) as serveur:
        autre_galerie = SimpleNamespace(serveur=serveur)
        assert [media['nom'] for media in lister(autre_galerie, session)] == [galerie.video.name]


def test_echec_copie_et_fichier_verrouille(galerie, monkeypatch):
    session = ouvrir_session(galerie)
    donnees = confirmer_suppression(lister(galerie, session)[1])

    def verrouille(*args):
        raise PermissionError(errno.EACCES, 'Verrouillé')

    monkeypatch.setattr(Path, 'rename', verrouille)
    statut, _, corps = poster_tri(galerie, '/api/supprimer', donnees, session)
    assert statut == 409 and 'verrouillé' in json.loads(corps)['erreur']
    assert str(galerie.tmp) not in json.loads(corps)['erreur']

    def autre_volume(*args):
        raise OSError(errno.EXDEV, 'Volumes différents')

    monkeypatch.setattr(Path, 'rename', autre_volume)
    monkeypatch.setattr(module_galerie.shutil, 'copyfileobj', lambda source, copie: copie.write(b'x'))
    assert poster_tri(galerie, '/api/supprimer', donnees, session)[0] == 409
    assert galerie.image.is_file()
    assert not list((galerie.tmp / 'corbeille').rglob('*.png'))
    lignes = (galerie.tmp / 'journal.jsonl').read_text(encoding='utf-8').splitlines()
    assert [json.loads(ligne)['etat'] for ligne in lignes] == ['prevu', 'annule'] * 2


@pytest.mark.parametrize('entre_volumes', [False, True])
def test_echec_journal_preserve_original(galerie, monkeypatch, entre_volumes):
    session = ouvrir_session(galerie)
    media = lister(galerie, session)[1]
    if entre_volumes:
        def autre_volume(*args):
            raise OSError(errno.EXDEV, 'Volumes différents')

        monkeypatch.setattr(Path, 'rename', autre_volume)

    def journal_indisponible(*args):
        raise OSError(errno.ENOSPC, 'Journal indisponible')

    monkeypatch.setattr(galerie.serveur.tri, 'journaliser', journal_indisponible)
    statut, _, _ = poster_tri(galerie, '/api/supprimer', confirmer_suppression(media), session)
    assert statut == 409
    assert galerie.image.is_file()
    assert not list((galerie.tmp / 'corbeille').rglob('*.png'))


@pytest.mark.parametrize('entre_volumes', [False, True])
def test_intention_synchronisee_avant_deplacement(galerie, monkeypatch, entre_volumes):
    tri = galerie.serveur.tri
    inventaire = galerie.serveur.inventaire
    media = next(media for media in inventaire.obtenir().values() if media.chemin == galerie.image)
    journal = galerie.tmp / 'journal.jsonl'
    renommer = Path.rename
    synchroniser = os.fsync
    synchronisations = []

    def fsync(descripteur):
        synchroniser(descripteur)
        synchronisations.append(descripteur)

    def verifier_intention(origine, destination):
        assert synchronisations
        ligne, = journal.read_text(encoding='utf-8').splitlines()
        info = json.loads(ligne)
        assert info['etat'] == 'prevu'
        assert (Path(info['origine']), Path(info['destination'])) == (origine, destination)
        if entre_volumes:
            raise OSError(errno.EXDEV, 'Volumes différents')
        return renommer(origine, destination)

    journaliser = tri.journaliser

    def interruption(fichier, evenement, etat):
        if etat == 'fait':
            raise KeyboardInterrupt
        journaliser(fichier, evenement, etat)

    monkeypatch.setattr(os, 'fsync', fsync)
    monkeypatch.setattr(Path, 'rename', verifier_intention)
    monkeypatch.setattr(tri, 'journaliser', interruption)
    contenu = galerie.image.read_bytes()
    with pytest.raises(KeyboardInterrupt):
        tri.deplacer(media)
    ligne, = journal.read_text(encoding='utf-8').splitlines()
    info = json.loads(ligne)
    assert info['etat'] == 'prevu'
    assert not galerie.image.exists()
    assert Path(info['destination']).read_bytes() == contenu


def test_refus_requetes_de_tri(galerie):
    session = ouvrir_session(galerie)
    media = lister(galerie, session)[1]
    identifiant = media['id']
    route = '/api/supprimer'
    donnees = confirmer_suppression(media)
    assert poster_tri(galerie, route, donnees, {})[0] == 401
    for entete, statut in [({'Origin': 'https://ailleurs.test'}, 403),
                           ({'Content-Type': 'text/plain'}, 415),
                           ({'Content-Length': '1025'}, 413),
                           ({'Transfer-Encoding': 'chunked'}, 400)]:
        assert poster_tri(galerie, route, donnees, session, **entete)[0] == statut
    assert requete(galerie, route, 'POST', {**session, 'Content-Type': 'application/json'},
                   json.dumps(donnees))[0] == 403
    for invalide in ({'id': identifiant}, {'id': identifiant, 'confirmation': True},
                     {**donnees, 'confirmation': False}, {**donnees, 'version': 42},
                     {**donnees, 'id': [identifiant]}):
        assert poster_tri(galerie, route, invalide, session)[0] == 400
    assert poster_tri(galerie, route, {**donnees, 'id': str(galerie.image)}, session)[0] == 404
    assert poster_tri(galerie, route, {**donnees, 'id': '0' * 64}, session)[0] == 404
    for chemin in ('/api/garder', route):
        assert requete(galerie, chemin + f'?id={identifiant}', entetes=session)[0] == 405
    assert galerie.image.is_file()
    assert lister(galerie, session)[1]['garde'] is False

    assert poster_tri(galerie, '/api/garder', {'id': identifiant, 'garde': True}, session,
                      Origin='https://galerie.test', **{'X-Forwarded-Host': 'galerie.test'})[0] == 204
    assert poster_tri(galerie, '/api/garder', {'id': identifiant, 'garde': False}, session,
                      Origin='https://galerie.test', Host='galerie.test')[0] == 204


def test_longueur_de_requete_unique(galerie):
    session = ouvrir_session(galerie)
    corps = json.dumps(confirmer_suppression(lister(galerie, session)[1])).encode()
    client = HTTPConnection(*galerie.serveur.server_address, timeout=10)
    try:
        client.putrequest('POST', '/api/supprimer')
        client.putheader('Cookie', session['Cookie'])
        client.putheader('X-Galerie', '1')
        client.putheader('Content-Type', 'application/json')
        client.putheader('Content-Length', str(len(corps)))
        client.putheader('Content-Length', str(len(corps)))
        client.endheaders(corps)
        assert client.getresponse().status == 400
    finally:
        client.close()
    assert galerie.image.is_file()


@pytest.mark.parametrize('dossier, age, modification, statut', [
    ('.travail', 60, None, 409),
    ('Album/.travail/Sous-dossier', 16 * 60, None, 204),
    ('Album', 60, None, 204),
    ('.travail', 16 * 60, 'apres_inventaire', 409),
    ('.travail', 16 * 60, 'avant_deplacement', 409),
])
def test_suppression_dossier_a_point(tmp_path, monkeypatch, dossier, age, modification, statut):
    racine = tmp_path / 'Photos'
    image = racine / dossier / 'synthese.png'
    image.parent.mkdir(parents=True)
    Image.new('RGB', (10, 10)).save(image)
    maintenant = time.time()
    os.utime(image, (maintenant - age, maintenant - age))

    tri = module_galerie.Tri(racine / '.tri')
    tri.corbeille.mkdir(parents=True)
    Image.new('RGB', (10, 10)).save(tri.corbeille / 'supprimee.png')
    inventaire = module_galerie.Inventaire([racine], secrets.token_bytes(32), tri.corbeille)
    media, = tri.lister(inventaire)
    assert media['nom'] == image.name
    assert media['dossier'] == f'Photos/{dossier}'

    if modification == 'apres_inventaire':
        os.utime(image, (maintenant, maintenant))
    elif modification == 'avant_deplacement':
        ouvrir = Path.open

        def ouvrir_et_modifier(chemin, *args, **kwargs):
            if chemin == tri.dossier / 'journal.jsonl':
                os.utime(image, (maintenant, maintenant))
            return ouvrir(chemin, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', ouvrir_et_modifier)

    reponse, contenu = requete_sans_ecoute(tri, inventaire, '/api/supprimer', confirmer_suppression(media))
    assert reponse == statut
    if statut == 409:
        erreur = contenu['erreur']
        assert ('a changé' if modification else 'Fichier de travail récent') in erreur
        assert image.is_file()
        assert not list(tri.corbeille.rglob(image.name))
    else:
        assert not image.exists()
        destination, = tri.corbeille.rglob(image.name)
        assert destination.relative_to(tri.corbeille).parts[1:] == ('Photos', *Path(dossier).parts, image.name)
