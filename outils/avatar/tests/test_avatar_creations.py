import json
from concurrent.futures import ThreadPoolExecutor
from subprocess import CompletedProcess
from threading import Event
import time

import pytest
from PIL import Image

from outils.avatar import creations as module_creations
from outils.avatar.creations import DELAI, ETAT, FENETRE, ErreurCreation, composer
from outils.avatar.projet import GENERATION, creer, generation_vide, verrou
from outils.avatar.questionnaire import ErreurAvatar, verifier_texte
from outils.clip.projet import ecrire_json, empreinte_fichier
from outils.galerie_serveur.avatar import InventaireAvatars


def preparer(espace, nom):
    creer(nom)
    dossier = espace / 'avatars' / nom
    face = dossier / 'vues' / 'face_001.png'
    face.parent.mkdir()
    Image.new('RGB', (32, 48)).save(face)
    generation = generation_vide()
    generation['vues']['face'] = dict(fichier='vues/face_001.png', sha256=empreinte_fichier(face),
                                      base='x', methode='fond', decor='studio')
    ecrire_json(dossier / GENERATION, generation)
    return dossier, face


def service(espace, simulation):
    creations = InventaireAvatars(espace / 'avatars', b'cle-test').creations
    creations.portail = simulation.client
    return creations


def attendre(creations):
    creations.fil.join(5)
    assert not creations.fil.is_alive()


def test_filtre_et_composition():
    prompt = composer('Sur un sentier en montagne')
    assert all(texte in prompt for texte in ('Sur un sentier en montagne', '<image1>', 'fictional adult',
                                             'face, hair, skin tone and body proportions',
                                             'photorealistic', 'opaque swimsuit', 'Exactly one person',
                                             'no text, no watermark'))
    assert composer('x' * 300)
    with pytest.raises(ErreurAvatar, match='200 caractères'):
        verifier_texte('x' * 201)
    with pytest.raises(ErreurAvatar, match='« teen »'):
        verifier_texte('teen')
    for consigne, message in [('x' * 301, '300 caractères'), ('', 'vide'), ([], 'vide'),
                              ('teen', 'enfance'), ('18 ans', 'âge'), ('nue', 'nudité'),
                              ('pose sexuelle', 'contenu sexuel'), ('une actrice', 'personne réelle')]:
        with pytest.raises(ErreurCreation, match=message) as erreur:
            composer(consigne)
        assert erreur.value.statut == 400 and '«' not in str(erreur.value)


def test_livraison_unique_et_confidentielle(espace, simulation, monkeypatch, capsys):
    dossier, face = preparer(espace, 'alice')
    creations = service(espace, simulation)
    commandes = []

    def executer(commande, **options):
        commandes.append(commande[4:])
        return simulation.executer(commande, **options)

    monkeypatch.setattr(simulation.client, 'executer', executer)
    consigne = 'Sous les lampions du marché'
    assert creations.demander('alice', consigne) == {'numero': 1, 'statut': 'en_cours'}
    attendre(creations)
    ligne, = creations.lire(dossier)
    assert ligne['statut'] == 'livree' and ligne['fichier'] == 'creation_0001.png'
    assert ligne.keys() == {'numero', 'statut', 'date', 'id', 'fichier', 'erreur', 'empreinte'}
    texte = (dossier / ETAT).read_text(encoding='utf-8')
    assert consigne not in texte and 'photorealistic' not in texte
    assert sorted(p.name for p in (dossier / 'creations').iterdir()) == ['creation_0001.png', 'etat.json']
    assert commandes[0][4:8] == ['--essais', '1', '--timeout', str(DELAI)]
    assert commandes[2][:3] == ['retour', ligne['id'], 'valide']
    params, = simulation.soumissions
    assert params['mode'] == 'edit' and 0 <= params['seed'] < 2**53
    assert params['prompt'] == composer(consigne) and 'nudity' in params['negatif']
    assert params['references'] == [f'clip_{empreinte_fichier(face)[:12]}.png']
    assert capsys.readouterr() == ('', '')


def test_une_generation_globale_et_verrou_avatar_libre(espace, simulation, monkeypatch):
    preparer(espace, 'alice')
    preparer(espace, 'bea')
    creations = service(espace, simulation)
    liberer = Event()
    suivi = Event()

    def executer(commande, **options):
        if commande[4] == 'etat':
            suivi.set()
            assert liberer.wait(5)
        return simulation.executer(commande, **options)

    def demander(nom):
        try:
            creations.demander(nom, 'Dans un parc')
            return 202, nom
        except ErreurCreation as erreur:
            return erreur.statut, nom

    monkeypatch.setattr(simulation.client, 'executer', executer)
    try:
        with ThreadPoolExecutor(2) as groupe:
            (acceptee, nom), (refusee, _) = sorted(groupe.map(demander, ('alice', 'bea')))
        assert (acceptee, refusee) == (202, 409)
        assert suivi.wait(5)
        with verrou(espace / 'avatars' / nom, 'generation'):
            assert len(simulation.soumissions) == 1
    finally:
        liberer.set()
        attendre(creations)


def test_reprise_sans_resoumettre(espace, simulation):
    dossier, _ = preparer(espace, 'alice')
    reprise, _ = preparer(espace, 'bea')
    ligne = dict(numero=1, statut='en_cours', date=time.time(), fichier=None, erreur=None)
    ecrire_json(dossier / ETAT, [dict(ligne, id=None)])
    ecrire_json(reprise / ETAT, [dict(ligne, id='f' * 32)])
    creations = service(espace, simulation)
    creations.reprendre()
    attendre(creations)
    assert creations.lire(dossier)[0]['erreur'] == 'interrompue'
    assert creations.lire(reprise)[0]['statut'] == 'livree'
    assert simulation.actions == ['etat', 'retour']


def test_face_modifiee_et_quota_glissant_global(espace, simulation):
    dossier, face = preparer(espace, 'alice')
    autre, _ = preparer(espace, 'bea')
    creations = service(espace, simulation)
    face.write_bytes(b'fichier altere')
    with pytest.raises(ErreurCreation) as erreur:
        creations.demander('alice', 'Dans un parc')
    assert erreur.value.statut == 409
    assert not (dossier / ETAT).exists()
    maintenant = time.time()
    lignes = [dict(numero=numero, statut='echec', date=maintenant, erreur='generation')
              for numero in range(1, 21)]
    ecrire_json(dossier / ETAT, lignes)
    with pytest.raises(ErreurCreation) as erreur:
        creations.demander('bea', 'Dans un parc')
    assert erreur.value.statut == 429
    lignes[0]['date'] -= FENETRE + 5
    ecrire_json(dossier / ETAT, lignes)
    creations.demander('bea', 'Dans un parc')
    attendre(creations)
    assert json.loads((autre / ETAT).read_bytes())[0]['statut'] == 'livree'


def test_delai_de_suivi_et_echec_sans_detail_prive(espace, simulation, monkeypatch, capsys):
    dossier, _ = preparer(espace, 'alice')
    creations = service(espace, simulation)
    verifier = Event()
    liberer = Event()
    appels = 0
    monkeypatch.setattr(module_creations, 'DELAI', 0.02)

    def executer(commande, **options):
        nonlocal appels
        if commande[4] != 'etat':
            return simulation.executer(commande, **options)
        appels += 1
        if appels == 1:
            time.sleep(0.04)
            return CompletedProcess(commande, 2, '', '')
        verifier.set()
        assert liberer.wait(5)
        return CompletedProcess(commande, 6, '', 'Erreur moteur avec consigne-privee')

    monkeypatch.setattr(simulation.client, 'executer', executer)
    creations.demander('alice', 'Dans un parc')
    try:
        assert verifier.wait(5)
        ligne, = creations.lire(dossier)
        assert (ligne['statut'], ligne['erreur']) == ('en_cours', 'suivi')
        with pytest.raises(ErreurCreation) as erreur:
            creations.demander('alice', 'Dans une rue')
        assert erreur.value.statut == 409
    finally:
        liberer.set()
        attendre(creations)
    ligne, = creations.lire(dossier)
    assert (ligne['statut'], ligne['erreur']) == ('echec', 'generation')
    assert 'consigne-privee' not in (dossier / ETAT).read_text(encoding='utf-8')
    assert capsys.readouterr() == ('', '')
