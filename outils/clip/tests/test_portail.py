import time
from hashlib import sha256
import json
import signal
import subprocess

import pytest

from outils.clip.portail import Portail, preparer_inbox
from outils.clip.projet import ErreurClip, Projet, regler


RELATIF = '02_script/proposition_1.md'
PARAMS = {'prompt': 'Consigne confidentielle « privée »\n--essais', 'seed': 17}


@pytest.fixture
def projet_cree(espace):
    with Projet.ouvrir('clip', reglages=regler('Titre', 'Thème', 30, 'auto', 17)):
        pass
    return espace / 'clips' / 'clip'


def produire(projet, simulation, params=PARAMS):
    return simulation.client.produire(projet, 'script', 'chat.generer', params, RELATIF, essais=2)


def test_attente_livraison_et_retour(projet_cree, simulation, monkeypatch):
    simulation.livrer_texte('Réponse')
    simulation.codes_etat = iter([2, 0])
    simulation.code_retour = 1
    executer = simulation.client.executer

    def observer(commande, **options):
        if commande[4] == 'etat':
            etat = json.loads((projet_cree / 'projet.json').read_text(encoding='utf-8'))
            assert etat['demandes']['script']['id'] == commande[5]
        elif commande[4] == 'retour':
            assert (projet_cree / RELATIF).read_text(encoding='utf-8') == 'Réponse'
            assert (projet_cree / RELATIF).with_suffix('.json').is_file()
        return executer(commande, **options)

    monkeypatch.setattr(simulation.client, 'executer', observer)
    with Projet.ouvrir('clip') as projet:
        assert produire(projet, simulation) == projet_cree / RELATIF
        assert projet.demandes == {}

    assert [action[0] for action in simulation.actions] == ['chat.generer', 'etat', 'etat', 'retour']
    arguments = simulation.soumissions[0]
    assert arguments[arguments.index('--essais') + 1] == '2'
    params = dict(arguments[i + 1].split('=', 1) for i, arg in enumerate(arguments) if arg == '--param')
    assert {cle: json.loads(valeur) for cle, valeur in params.items()} == PARAMS
    assert len(simulation.avertissements) == 1
    assert 'code 1' in simulation.avertissements[0]


@pytest.mark.parametrize('incident', [KeyboardInterrupt(), subprocess.TimeoutExpired([], 1), 5, 9])
def test_reprise_sans_resoumission(projet_cree, simulation, incident):
    simulation.livrer_texte('Réponse')
    simulation.codes_etat = iter([incident])
    with Projet.ouvrir('clip') as projet:
        with pytest.raises(KeyboardInterrupt if isinstance(incident, KeyboardInterrupt) else ErreurClip):
            produire(projet, simulation)
        identifiant = projet.demandes['script']['id']
    with Projet.ouvrir('clip') as projet:
        produire(projet, simulation)
        assert not projet.demandes
    assert len(simulation.soumissions) == 1
    assert simulation.actions[-2] == ('etat', identifiant)


@pytest.mark.parametrize('code', [1, 4, 6, 7, 11])
def test_echec_efface_la_demande_sans_divulguer_le_prompt(projet_cree, simulation, code):
    simulation.codes_etat = iter([code])
    with Projet.ouvrir('clip') as projet:
        with pytest.raises(ErreurClip) as erreur:
            produire(projet, simulation)
        assert erreur.value.code == code
        assert 'Consigne confidentielle' not in str(erreur.value)
        assert not projet.demandes
    with Projet.ouvrir('clip') as projet:
        assert not projet.demandes


def test_empreinte_differente_declenche_une_nouvelle_demande(projet_cree, simulation):
    simulation.livrer_texte('Réponse')
    simulation.codes_etat = iter([5, 0])
    with Projet.ouvrir('clip') as projet:
        with pytest.raises(ErreurClip):
            produire(projet, simulation)
        ancien = projet.demandes['script']['id']
    with Projet.ouvrir('clip') as projet:
        produire(projet, simulation, dict(PARAMS, seed=19))
    assert len(simulation.soumissions) == 2
    assert simulation.actions[-2][1] != ancien


def test_interruption_pendant_la_soumission_conserve_identifiant(projet_cree, simulation, monkeypatch):
    simulation.livrer_texte('Réponse')
    executer = simulation.client.executer

    def interrompre(commande, **options):
        resultat = executer(commande, **options)
        if commande[4] == 'chat.generer':
            signal.raise_signal(signal.SIGINT)
        return resultat

    monkeypatch.setattr(simulation.client, 'executer', interrompre)
    with Projet.ouvrir('clip') as projet:
        with pytest.raises(KeyboardInterrupt):
            produire(projet, simulation)
    assert [action[0] for action in simulation.actions] == ['chat.generer']
    with Projet.ouvrir('clip') as projet:
        assert projet.demandes['script']['id'] == f'{1:032x}'
        produire(projet, simulation)
    assert len(simulation.soumissions) == 1


def test_soumission_sans_identifiant_n_est_pas_rejouee(projet_cree, simulation):
    simulation.avec_identifiant = False
    for _ in range(2):
        with Projet.ouvrir('clip') as projet:
            with pytest.raises(ErreurClip, match='sans identifiant'):
                produire(projet, simulation)
    assert len(simulation.soumissions) == 1
    assert len(simulation.actions) == 1


def test_preparation_inbox(espace):
    source = espace / 'exemple.PNG'
    source.write_bytes(b'fichier image')
    nom = preparer_inbox(source)
    assert nom == 'clip_' + sha256(source.read_bytes()).hexdigest()[:12] + '.png'
    assert (espace / 'inbox' / nom).read_bytes() == source.read_bytes()
    assert preparer_inbox(source) == nom


def test_erreur_passagere_de_suivi_ne_perd_pas_la_demande(tmp_path):
    import subprocess

    reponses = iter([
        subprocess.CompletedProcess([], 1, '', 'timed out'),
        subprocess.CompletedProcess([], 0, str(tmp_path / 'x.md'), ''),
    ])

    class Faux:
        demandes = {'c': {}}

    portail = Portail(intervalle=0, executer=lambda *a, **k: next(reponses))
    assert portail.attendre(Faux(), 'c', 'a' * 32, time.monotonic() + 30) == [tmp_path / 'x.md']
    assert 'c' in Faux.demandes
