import asyncio
import json
import os
import subprocess
from unittest.mock import Mock

import httpx
import pytest

from vertia.engines.base import EngineError
from vertia.engines.llamacpp import LlamaCppEngine, nettoyer


@pytest.fixture
async def moteur(tmp_path, monkeypatch):
    executable, modele, mmproj = (tmp_path / nom for nom in ('llama-server.exe', 'modele.gguf', 'mmproj.gguf'))
    for fichier in (executable, modele, mmproj):
        fichier.touch()

    def hors_ligne(requete):
        raise httpx.ConnectError('hors ligne', request=requete)

    reseau = Mock(side_effect=hors_ligne)
    client = httpx.AsyncClient(base_url='http://127.0.0.1:8087', transport=httpx.MockTransport(reseau))
    processus = Mock()
    processus.poll.return_value = None
    moteur = LlamaCppEngine(executable, modele, 8087, mmproj, client=client, launcher=Mock(return_value=processus))
    nettoyer_processus = Mock()
    monkeypatch.setattr(moteur, '_terminate', nettoyer_processus)
    yield moteur, reseau, processus, nettoyer_processus
    await moteur.close()


@pytest.mark.parametrize('vision', [False, True])
async def test_demarrage_et_liberation(moteur, vision, monkeypatch):
    engine, reseau, processus, nettoyer_processus = moteur
    if not vision:
        engine.mmproj = None
    reseau.side_effect = [
        httpx.ConnectError('hors ligne'), httpx.Response(503), httpx.Response(200, json={'status': 'ok'}),
        httpx.Response(200, json={'status': 'ok'}),
    ]
    attendre = asyncio.sleep

    async def sans_delai(secondes):
        assert secondes == 1
        await attendre(0)

    monkeypatch.setattr(asyncio, 'sleep', sans_delai)
    await engine.start()
    await engine.start()
    commande = [str(engine.executable), '-m', str(engine.modele), '-ngl', '99', '-c', '8192',
                '--host', '127.0.0.1', '--port', '8087']
    if vision:
        commande += ['--mmproj', str(engine.mmproj)]
    engine.launcher.assert_called_once_with(
        commande, cwd=engine.executable.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    assert [appel.args[0].url.path for appel in reseau.call_args_list] == ['/health'] * 4
    assert engine.owned()
    await engine.free()
    nettoyer_processus.assert_called_once()
    assert not engine.owned()


@pytest.mark.parametrize('statut', [200, 503])
async def test_instance_externe_refusee(moteur, statut):
    engine, reseau, _, nettoyer_processus = moteur
    reseau.side_effect = lambda requete: httpx.Response(statut, json={'status': 'ok'})
    with pytest.raises(EngineError, match='hors de VertIA'):
        await engine.start()
    with pytest.raises(EngineError, match='externe'):
        await engine.free()
    engine.launcher.assert_not_called()
    nettoyer_processus.assert_not_called()


@pytest.mark.parametrize('attribut', ['executable', 'modele', 'mmproj'])
async def test_fichier_absent(moteur, attribut):
    engine, _, _, _ = moteur
    fichier = getattr(engine, attribut)
    fichier.unlink()
    with pytest.raises(EngineError, match=fichier.name) as erreur:
        await engine.start()
    assert str(fichier.parent) not in str(erreur.value)
    engine.launcher.assert_not_called()


async def test_processus_mort_au_demarrage(moteur):
    engine, _, processus, nettoyer_processus = moteur
    processus.poll.return_value = 1
    with pytest.raises(EngineError, match='arrêté au démarrage'):
        await engine.start()
    nettoyer_processus.assert_called_once()
    assert engine.process is None


@pytest.mark.parametrize('reflexion', [False, True])
async def test_completer(moteur, reflexion):
    engine, reseau, processus, _ = moteur
    engine.process = processus
    messages = [{'role': 'user', 'content': 'Un sujet'}]
    reseau.side_effect = None
    reseau.return_value = httpx.Response(200, json={
        'choices': [{'message': {'content': 'Brouillon</think> Résultat ',
                                 'reasoning_content': 'interne' if reflexion else None}}],
        'usage': {'completion_tokens': 30},
    })
    resultat = await engine.completer(messages, 32, reflexion=reflexion, temperature=0.2)
    requete = reseau.call_args.args[0]
    assert requete.method == 'POST' and requete.url.path == '/v1/chat/completions'
    assert requete.extensions['timeout']['read'] == 300
    attendu = dict(messages=messages, temperature=0.2, max_tokens=32)
    if not reflexion:
        attendu['chat_template_kwargs'] = {'enable_thinking': False}
    assert json.loads(requete.content) == attendu
    duree = resultat.pop('duree_s')
    assert isinstance(duree, float) and duree == round(duree, 2)
    assert resultat == dict(texte='Résultat', reflexion=reflexion, jetons=30)


@pytest.mark.parametrize('statut,corps', [(500, b'Detail interne'), (200, b'non JSON'),
                                          (200, b'{"choices": []}'), (200, b'{}')])
async def test_erreur_completer(moteur, statut, corps):
    engine, reseau, processus, _ = moteur
    engine.process = processus
    reseau.side_effect = None
    reseau.return_value = httpx.Response(statut, content=corps)
    with pytest.raises(EngineError, match=r'^LFM3 indisponible ou réponse incompatible\.$'):
        await engine.completer([], 32)


async def test_completer_sans_processus(moteur):
    engine, reseau, _, _ = moteur
    with pytest.raises(EngineError, match='démarré par VertIA'):
        await engine.completer([], 32)
    reseau.assert_not_called()


@pytest.mark.parametrize('texte,attendu', [
    ('<think>une réflexion\nsur deux lignes</think> Éclaircie', 'Éclaircie'),
    ('Brouillon</think> Résultat', 'Résultat'), (' Réponse propre ', 'Réponse propre'),
    ('<think>un</think> devant <think>deux</think> derrière', 'devant  derrière'),
])
def test_nettoyer(texte, attendu):
    assert nettoyer(texte) == attendu
