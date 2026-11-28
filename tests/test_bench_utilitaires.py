import asyncio
import json
import shutil
from collections import Counter
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from outils import bench_utilitaires as bench


def test_corpus_verrouille_et_exemples_reussis():
    corpus, images = bench.charger_corpus()
    cas = corpus['cas']
    comptes = Counter(c['tache'] for c in cas)
    assert set(comptes) == set(bench.TACHES)
    assert all(comptes[nom] >= 12 for nom in bench.BUDGETS)
    assert len(images) >= 6 and all(comptes[nom] >= 1 for nom in bench.VISION)
    assert len({c['id'] for c in cas}) == len(cas)
    for nom in images:
        with Image.open(bench.CORPUS / nom) as image:
            assert image.format == 'PNG' and max(image.size) <= 2048
            image.verify()
    for c in cas:
        exemple = c['exemple']
        assert bench.noter(c, exemple, bench.valider(c, exemple))['reussite'], c['id']


def test_modification_refusee_meme_avec_empreinte_recalculee(tmp_path):
    copie = tmp_path / 'corpus'
    shutil.copytree(bench.CORPUS, copie, ignore=shutil.ignore_patterns('resultats*.json'))
    fichier = copie / 'cas.json'
    document = json.loads(fichier.read_text(encoding='utf-8'))
    document['cas'][0]['prompt'] += ' Modification.'
    del document['empreinte']
    document['empreinte'] = bench.empreinte(document)
    fichier.write_text(json.dumps(document), encoding='utf-8')
    with pytest.raises(ValueError, match='Corpus modifié'):
        bench.charger_corpus(copie)


def test_image_modifiee_refusee(tmp_path):
    copie = tmp_path / 'corpus'
    shutil.copytree(bench.CORPUS, copie, ignore=shutil.ignore_patterns('resultats*.json'))
    fichier = copie / 'recu.png'
    fichier.write_bytes(fichier.read_bytes() + b' ')
    with pytest.raises(ValueError, match='Image modifiée'):
        bench.charger_corpus(copie)


@pytest.mark.parametrize('texte', [
    '{"code": "AX"}',
    '{"code": "AX", "montant": true}',
    '{"code": "AX", "montant": null, "extra": "?"}',
    '{"code": "BX", "code": "AX", "montant": null}',
    '```json\n{"code": "AX", "montant": null}\n```',
])
def test_extraction_verifie_le_json_brut(texte):
    cas = dict(tache='extraction', options={'cles': ['code', 'montant']},
               attendu={'valeur': {'code': 'AX', 'montant': None}})
    assert not bench.noter(cas, texte, bench.valider(cas, texte))['reussite']


def test_ocr_preserve_accents_et_symboles():
    assert bench.taux_caracteres('réglé\n2,50 €', 're\u0301gle\u0301  2,50 €') == 1
    assert bench.taux_caracteres('réglé 2,50 €', 'regle 2,50 $') == pytest.approx(9 / 12)
    assert bench.taux_caracteres('abc', 'xyz+' * 3) == 0
    assert not bench.contient('Total 12,50 €', '2,50 €')


@pytest.mark.parametrize(('premiere', 'lfm3', 'nb_essais', 'reussite'), [
    ('', True, 2, True),
    ('Titre sans rapport', True, 1, False),
    ('', False, 1, False),
])
def test_relance_selon_le_validateur_du_module(premiere, lfm3, nb_essais, reussite):
    corpus, _ = bench.charger_corpus()
    cas = next(c for c in corpus['cas'] if c['tache'] == 'titre')
    appels = []

    async def completer(invites, **options):
        appels.append(options)
        return dict(texte=premiere if len(appels) == 1 else cas['exemple'], jetons=5)

    resultat = asyncio.run(bench.evaluer(SimpleNamespace(completer=completer), cas, None, lfm3, lambda: None))
    assert resultat['reussite'] is reussite
    assert resultat['jetons_s'] > 0
    assert len(appels) == nb_essais
    assert appels[0] == dict(max_tokens=bench.BUDGETS['titre'], reflexion=False, temperature=0.1)
    if nb_essais == 2:
        assert appels[1] == dict(max_tokens=1500, reflexion=True, temperature=0.1)


@pytest.mark.parametrize('jeton', [
    None, {'holder': 'creation_llm', 'expires': 12}, {'holder': 'vertia', 'expires': 10},
    {'holder': 'vertia', 'expires': '12'}, {'holder': 'vertia', 'expires': float('nan')},
])
def test_jeton_invalide_refuse_avant_tout_client(monkeypatch, jeton):
    monkeypatch.setattr(bench.vram_lock, 'read_json', lambda *_: jeton)
    monkeypatch.setattr(bench.vram_lock, 'now', lambda: 10)
    monkeypatch.setattr(bench.httpx, 'AsyncClient', lambda **_: pytest.fail('Client réseau créé'))
    with pytest.raises(RuntimeError, match='Jeton GPU vertia actif requis'):
        asyncio.run(bench.execution_reelle([], {}))


def test_jeton_valide_consulte_sans_ecriture(monkeypatch, tmp_path):
    monkeypatch.setattr(bench.vram_lock, 'STATE', tmp_path)
    chemin = tmp_path / 'lock.json'
    contenu = '{"holder":"vertia","expires":20}'
    chemin.write_text(contenu)
    monkeypatch.setattr(bench.vram_lock, 'now', lambda: 10)
    bench.verifier_jeton()
    assert list(tmp_path.iterdir()) == [chemin]
    assert chemin.read_text() == contenu
    (tmp_path / 'hold.json').touch()
    with pytest.raises(RuntimeError, match='Pause GPU'):
        bench.verifier_jeton()


@pytest.mark.parametrize('erreur', ['chargement', 'completion', 'annulation', None])
def test_cycle_de_vie_nettoye_avant_de_rendre_la_main(erreur):
    evenements = []

    class Moteur:
        async def start(self):
            evenements.append('start')
            if erreur == 'chargement':
                raise RuntimeError

        async def close(self):
            await asyncio.sleep(0)
            evenements.append('close')

    async def scenario():
        async with bench.modele_actif(Moteur()):
            if erreur == 'completion':
                raise RuntimeError
            if erreur == 'annulation':
                asyncio.current_task().cancel()
                await asyncio.sleep(0)

    if erreur is None:
        asyncio.run(scenario())
    else:
        attendu = asyncio.CancelledError if erreur == 'annulation' else RuntimeError
        with pytest.raises(attendu):
            asyncio.run(scenario())
    assert evenements == ['start', 'close']


def test_ollama_decharge_apres_une_generation_annulee():
    async def scenario():
        appels = []
        actif = []
        debut_inference = asyncio.Event()
        fin_inference = asyncio.Event()

        async def repondre(req):
            corps = json.loads(req.content) if req.method == 'POST' else {}
            appels.append((req.url.path, corps.get('keep_alive')))
            if req.url.path == '/api/ps':
                return httpx.Response(200, json={'models': actif})
            if req.url.path == '/api/chat':
                debut_inference.set()
                await fin_inference.wait()
                assert actif
                assert corps['options'] == dict(num_ctx=8192, num_predict=32, temperature=0.1)
                return httpx.Response(200, json={'message': {'content': 'titre'}, 'eval_count': 1})
            actif[:] = [corps['model']] if corps['keep_alive'] == -1 else []
            return httpx.Response(200, json={})

        async with httpx.AsyncClient(transport=httpx.MockTransport(repondre), base_url='http://127.0.0.1') as client:
            ollama = bench.Ollama(client, 'gemma4:12b', ctx=8192)

            async def lot():
                await ollama.verifier_vide()
                async with bench.modele_actif(ollama):
                    await ollama.completer([], 32, False, 0.1)

            tache = asyncio.create_task(lot())
            await debut_inference.wait()
            tache.cancel()
            await asyncio.sleep(0)
            fin_inference.set()
            with pytest.raises(asyncio.CancelledError):
                await tache
        assert appels == [
            ('/api/ps', None), ('/api/generate', -1), ('/api/chat', -1),
            ('/api/generate', 0), ('/api/ps', None),
        ]
        assert actif == []

    asyncio.run(scenario())


def test_execution_reelle_traite_les_modeles_successivement(monkeypatch):
    corpus, images = bench.charger_corpus()
    cas = [next(c for c in corpus['cas'] if c['tache'] == nom) for nom in ('titre', 'vision.lire')]
    historique, actifs = [], set()

    class Modele:
        def __init__(self, nom, exemple):
            self.nom, self.exemple = nom, exemple

        async def verifier_vide(self):
            assert not actifs

        async def start(self):
            assert not actifs
            actifs.add(self.nom)
            historique.append(('start', self.nom))

        async def completer(self, invites, **options):
            assert actifs == {self.nom}
            return {'texte': self.exemple}

        async def close(self):
            actifs.remove(self.nom)
            historique.append(('close', self.nom))

    async def reseau_interdit(req):
        pytest.fail(f'Requête inattendue : {req.url}')

    client = httpx.AsyncClient(transport=httpx.MockTransport(reseau_interdit))
    monkeypatch.setattr(bench.httpx, 'AsyncClient', lambda **_: client)
    monkeypatch.setattr(bench, 'verifier_jeton', lambda: None)
    monkeypatch.setattr(bench.Settings, 'from_env', lambda: SimpleNamespace(ollama_url='http://127.0.0.1:11434'))
    monkeypatch.setattr(bench, 'resoudre_chemins', lambda: None)
    exemples = {'gemma4:12b': cas[0]['exemple'], 'qwen2.5vl:latest': cas[1]['exemple']}
    monkeypatch.setattr(bench, 'Ollama', lambda client, nom, ctx: Modele(nom, exemples.get(nom)))
    groupes = (
        (bench.MODELE_TEXTE, ('titre',), lambda *_: Modele(bench.MODELE_TEXTE, cas[0]['exemple'])),
        ('gemma4:12b', ('titre',), None),
        (bench.MODELE_VISION, ('vision.lire',), lambda *_: Modele(bench.MODELE_VISION, cas[1]['exemple'])),
        ('qwen2.5vl:latest', ('vision.lire',), None),
    )
    monkeypatch.setattr(bench, 'GROUPES', groupes)

    resultat = asyncio.run(bench.execution_reelle(cas, images))
    assert all(notes[0]['reussite'] for notes in resultat.values())
    assert historique == [(action, nom) for nom, _, _ in groupes for action in ('start', 'close')]


def test_simulation_filtree_sans_jeton_ni_reseau(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(bench, 'ROOT', tmp_path)

    def interdit(*args, **kwargs):
        pytest.fail('La simulation a sollicité une ressource externe')

    monkeypatch.setattr(bench, 'verifier_jeton', interdit)
    monkeypatch.setattr(bench.httpx, 'AsyncClient', interdit)
    sortie = tmp_path / 'resultats.json'
    assert bench.main(['--simulation', '--filtre', 'vision.lire', '--sortie', str(sortie)]) == 0
    document = json.loads(sortie.read_text(encoding='utf-8'))
    assert document['simulation']
    assert set(document['modeles']) == {bench.MODELE_VISION, 'qwen2.5vl:latest'}
    assert all(l['tache'] == 'vision.lire' and l['reussites'] == 3 and l['mediane_s'] is None
               for l in document['synthese'])
    assert 'Simulation' in capsys.readouterr().out
