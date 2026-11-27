import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from modules.utilitaires import module, taches
from modules.utilitaires.outil import OutilDescription, OutilLecture, OutilTexte
from vertia.app import create_app
from vertia.chemins import resoudre_chemins
from vertia.config import Settings
from vertia.engines.base import EngineError
from vertia.modules.registry import RegistreModules
from vertia.tools.base import ParameterError


@pytest.mark.parametrize('validateur,texte,options,attendu', [
    (taches.valider_titre, '\n «Une éclaircie sur Paris !»\nDétail', (), 'Une éclaircie sur Paris'),
    (taches.valider_resume, ' Un résumé. ', (), 'Un résumé.'),
    (taches.valider_extraction, '```json\n{"nom":"Éva","extra":[],"age":30}\n```',
     (['nom', 'age', 'ville'],), {'nom': 'Éva', 'age': 30, 'ville': None}),
    (taches.valider_choix_outil, 'Choix : dessiner, donc dessiner.', (['lire', 'dessiner'],), 'dessiner'),
    (taches.valider_reecriture_prompt, '\n “A still lake at dusk.” \n', (), 'A still lake at dusk.'),
])
def test_validateurs(validateur, texte, options, attendu):
    assert validateur(texte, *options) == attendu


@pytest.mark.parametrize('validateur,texte,options', [
    (taches.valider_titre, '1. Un\n2. Deux\n3. Trois\n4. Quatre\n5. Cinq', ()),
    (taches.valider_titre, '- Un joli titre', ()),
    (taches.valider_titre, 'Un titre de plus de cinq mots', ()),
    (taches.valider_titre, 'x' * 81, ()),
    (taches.valider_titre, '«...»', ()),
    (taches.valider_resume, '   ', ()),
    (taches.valider_resume, 'x' * 2001, ()),
    (taches.valider_extraction, '["Éva"]', (['nom'],)),
    (taches.valider_extraction, '{"nom":', (['nom'],)),
    (taches.valider_extraction, '{"nom":[]}', (['nom'],)),
    (taches.valider_extraction, '{"nom":{"texte":"Éva"}}', (['nom'],)),
    (taches.valider_extraction, '{"nom":NaN}', (['nom'],)),
    (taches.valider_choix_outil, 'lire ou dessiner', (['lire', 'dessiner'],)),
    (taches.valider_choix_outil, 'relire', (['lire', 'dessiner'],)),
    (taches.valider_reecriture_prompt, 'A lake.\nA forest.', ()),
    (taches.valider_reecriture_prompt, '""', ()),
    (taches.valider_reecriture_prompt, 'x' * 1001, ()),
])
def test_reponses_invalides(validateur, texte, options):
    with pytest.raises(taches.ReponseInvalide):
        validateur(texte, *options)


def reponse(texte, reflexion=False):
    return dict(texte=texte, reflexion=reflexion, jetons=12, duree_s=0.24)


@pytest.fixture
def contexte(tmp_path):
    chemins = resoudre_chemins(tmp_path, environ={})
    chemins.inbox_dir.mkdir()
    Image.new('RGB', (4096, 1024)).save(chemins.inbox_dir / 'source.png')
    moteurs = {nom: SimpleNamespace(completer=AsyncMock(), start=AsyncMock(), free=AsyncMock(),
                                    stop=AsyncMock(), memory=memory)
               for nom, memory in module.BESOINS.items()}
    return SimpleNamespace(chemins=chemins, moteurs=moteurs,
                           texte=OutilTexte(None, chemins, moteurs),
                           vision=OutilLecture(None, chemins, moteurs))


@pytest.mark.parametrize('params', [
    {}, {'tache': 'inconnue'}, {'prompt': '  ', 'tache': 'titre'},
    {'prompt': 'x' * 20001, 'tache': 'titre'}, {'prompt': 1, 'tache': 'titre'},
    {'tache': 'titre', 'inconnu': 1}, {'tache': 'titre', 'phrases': 2},
    {'tache': 'titre', 'descriptions': None}, {'tache': 'titre', 'cles': ['nom']},
    {'tache': 'titre', 'outils': ['lire', 'ecrire']}, {'tache': 'resume', 'phrases': '2'},
    {'tache': 'resume', 'phrases': 0}, {'tache': 'resume', 'phrases': 6},
    {'tache': 'resume', 'phrases': None}, {'tache': 'extraction'}, {'tache': 'extraction', 'cles': []},
    {'tache': 'extraction', 'cles': ['Nom']}, {'tache': 'extraction', 'cles': ['nom', 'nom']},
    {'tache': 'choix_outil'}, {'tache': 'choix_outil', 'outils': ['lire']},
    {'tache': 'choix_outil', 'outils': ['lire', 'lire']},
    {'tache': 'choix_outil', 'outils': ['lire', 'ecrire'], 'descriptions': {'autre': 'Texte'}},
    {'tache': 'choix_outil', 'outils': ['lire', 'ecrire'], 'descriptions': {'lire': 'x' * 201}},
])
def test_parametres_texte_invalides(contexte, params):
    with pytest.raises(ParameterError):
        contexte.texte.valider({'prompt': 'Texte', **params})


def test_parametres_idempotents(contexte):
    outil = contexte.texte
    params = outil.valider(dict(prompt='  Texte  ', tache='resume'))
    assert params == dict(prompt='Texte', tache='resume', phrases=2)
    assert outil.valider(json.loads(json.dumps(params))) == params


@pytest.mark.parametrize('params', [
    {}, {'source': '../source.png'}, {'source': 'absent.png'}, {'source': 1},
    {'source': 'source.png', 'prompt': ' '}, {'source': 'source.png', 'prompt': 'x' * 2001},
    {'source': 'source.png', 'autre': False},
])
def test_parametres_vision_invalides(contexte, params):
    with pytest.raises(ParameterError):
        contexte.vision.valider(params)


@pytest.mark.parametrize('tache,params,texte,resultat,budget,consigne', [
    ('titre', {}, 'Un éclairage', 'Un éclairage', 32, '5 mots maximum'),
    ('resume', {'phrases': 3}, 'Un résumé.', 'Un résumé.', 400, '3 phrase(s)'),
    ('extraction', {'cles': ['nom']}, '{"nom":"Éva"}', {'nom': 'Éva'}, 512, '["nom"]'),
    ('choix_outil', {'outils': ['lire', 'ecrire'], 'descriptions': {'lire': 'Lire un texte'}},
     'lire', 'lire', 16, '- lire : Lire un texte'),
    ('reecriture_prompt', {}, 'A calm sea.', 'A calm sea.', 200, 'en anglais'),
])
async def test_outil_texte(contexte, tmp_path, tache, params, texte, resultat, budget, consigne):
    outil = contexte.texte
    outil.adapter.completer.return_value = reponse(texte)
    fichiers = await outil.executer(dict(prompt=' Entrée ', tache=tache, **params), tmp_path)
    assert fichiers == [tmp_path / 'resultat.json']
    assert json.loads(fichiers[0].read_text(encoding='utf-8')) == dict(
        tache=tache, resultat=resultat, modele='LFM3-1.7B-Q4_K_M', essais=1, reflexion=False, duree_s=0.24)
    appel = outil.adapter.completer.call_args
    assert appel.kwargs == dict(max_tokens=budget, reflexion=False)
    assert consigne in appel.args[0][0]['content']
    assert appel.args[0][1] == dict(role='user', content='Entrée')


@pytest.mark.parametrize('outil,params,texte_invalide,texte_valide,budget,fichier', [
    ('texte', dict(prompt='Texte', tache='titre'), '- Liste', 'Un titre', 32, 'resultat.json'),
    ('vision', dict(source='source.png'), '  ', 'Texte lu', 2048, 'vision.json'),
])
@pytest.mark.parametrize('succes', [True, False])
async def test_reessai(contexte, tmp_path, outil, params, texte_invalide, texte_valide, budget, fichier, succes):
    outil = getattr(contexte, outil)
    completer = outil.adapter.completer
    completer.side_effect = [reponse(texte_invalide), reponse(texte_valide if succes else texte_invalide, True)]
    if succes:
        assert await outil.executer(params, tmp_path) == [tmp_path / fichier]
        contenu = json.loads((tmp_path / fichier).read_text(encoding='utf-8'))
        assert contenu['essais'] == 2 and contenu['reflexion'] is True
    else:
        with pytest.raises(EngineError, match='Réponse LFM3'):
            await outil.executer(params, tmp_path)
        assert not (tmp_path / fichier).exists()
    a, b = completer.call_args_list
    assert a.args == b.args
    assert a.kwargs == dict(max_tokens=budget, reflexion=False)
    assert b.kwargs == dict(max_tokens=1500, reflexion=True)


@pytest.mark.parametrize('classe,prompt,consigne,budget', [
    (OutilLecture, None, 'Recopie fidèlement le texte de cette image, ligne par ligne, sans commentaire.', 2048),
    (OutilDescription, None, 'Décris cette image en français en deux phrases.', 400),
    (OutilDescription, '  Décris les couleurs.  ', 'Décris les couleurs.', 400),
])
async def test_vision(contexte, tmp_path, classe, prompt, consigne, budget):
    outil = classe(None, contexte.chemins, contexte.moteurs)
    outil.adapter.completer.return_value = reponse('Ligne 1\nLigne 2')
    fichiers = await outil.executer(dict(source='source.png', prompt=prompt), tmp_path)
    assert fichiers == [tmp_path / 'vision.json']
    assert json.loads(fichiers[0].read_text(encoding='utf-8')) == dict(
        capacite=outil.capacite, texte='Ligne 1\nLigne 2', modele='LFM3-VL-2B-Q4_K_M',
        taille=[4096, 1024], essais=1, reflexion=False, duree_s=0.24)
    appel = outil.adapter.completer.call_args
    assert appel.kwargs == dict(max_tokens=budget, reflexion=False)
    message, = appel.args[0]
    assert message['role'] == 'user'
    image, texte = message['content']
    assert texte == dict(type='text', text=consigne)
    assert image['type'] == 'image_url'
    prefixe, contenu = image['image_url']['url'].split(',', 1)
    assert prefixe == 'data:image/png;base64'
    with Image.open(BytesIO(base64.b64decode(contenu))) as png:
        assert png.format == 'PNG' and png.size == (2048, 512)


async def test_registre_et_sante(tmp_path, monkeypatch):
    registre = RegistreModules()
    assert not registre.erreurs
    charge = next(m for m in registre.modules() if m.nom == 'utilitaires')
    assert {nom for nom, m in registre.capacites().items() if m is charge} == {
        'texte.utilitaire', 'vision.lire', 'vision.decrire'}

    chemins = resoudre_chemins(tmp_path, environ={})
    monkeypatch.setattr(module, 'resoudre_chemins', lambda: chemins)
    assert module.sante() == dict(pret=False, executable_present=False, poids_manquants=charge.poids)
    fichiers = [chemins.engines_dir / module.EXECUTABLE, *(chemins.models_dir / p for p in charge.poids)]
    for fichier in fichiers:
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.touch()
    assert module.sante() == dict(pret=True, executable_present=True, poids_manquants=[])
    monkeypatch.setenv('VERTIA_LLAMACPP_PORT', '9087')
    settings = Settings.from_env(local_config=tmp_path / '.vertia-local.json')
    for index, (nom, fabrique) in enumerate(charge.moteurs.items()):
        moteur = fabrique(settings, chemins)
        try:
            assert moteur.port == 9087 + index and moteur.ctx == 8192
            assert moteur.executable == fichiers[0] and moteur.modele == fichiers[index + 1]
            assert moteur.mmproj == (fichiers[3] if index else None)
            assert moteur.memory == charge.besoins[nom] and moteur.memory.jeton_gb == 3
        finally:
            await moteur.close()


@pytest.mark.parametrize('args,moteur,champ', [
    (['texte.utilitaire', '--prompt', 'Un sujet', '--param', 'tache=titre'], 'lfm3_texte', 'resultat'),
    (['vision.lire', '--param', 'source=source.png'], 'lfm3_vision', 'texte'),
    (['vision.decrire', '--param', 'source=source.png'], 'lfm3_vision', 'texte'),
])
def test_cli_en_memoire(contexte, settings, tmp_path, monkeypatch, capsys, args, moteur, champ):
    from test_vertia_gen import brancher_cli_en_memoire, cli

    dossier_modules = tmp_path / 'modules'
    module_test = dossier_modules / 'utilitaires'
    module_test.mkdir(parents=True)
    (module_test / 'module.py').write_text('from modules.utilitaires.module import MODULE\n', encoding='utf-8')
    registre = RegistreModules(dossier_modules)
    factories = {nom: (lambda settings, chemins, adapter=adapter: adapter)
                 for nom, adapter in contexte.moteurs.items()}
    module_charge, = registre.modules()
    module_charge = replace(module_charge, moteurs=factories)
    registre._modules[module_charge.nom] = module_charge
    for capacite in module_charge.capacites:
        registre._capacites[capacite] = module_charge
    contexte.moteurs[moteur].completer.return_value = reponse('Résultat')
    state = dict(gpus=[], ram=dict(percent=1, total_mb=48000, used_mb=100), models=[], processes=[], warnings=[])
    engines = {nom: SimpleNamespace(start=AsyncMock(), free=AsyncMock()) for nom in ('ollama', 'ace', 'comfy')}
    app = create_app(settings, overrides=dict(
        modules=registre, chemins=contexte.chemins, engines=engines,
        monitor=SimpleNamespace(latest=state, sample=AsyncMock(return_value=state))))
    verrou = SimpleNamespace(detenu=False, acquerir=AsyncMock(), liberer=AsyncMock(), prolonger=AsyncMock())
    app.state.services.jobs.arbiter.verrou = verrou
    assert not registre.erreurs
    with TestClient(app) as client:
        brancher_cli_en_memoire(monkeypatch, client)
        lanceur = Mock(side_effect=AssertionError('Lancement réel interdit'))
        assert cli.main([*args, '--session', 'vertia'], lanceur=lanceur) == 0
        chemin, = capsys.readouterr().out.splitlines()
        fichier = Path(chemin)
        assert fichier.name == 'essai_1_1.json'
        assert json.loads(fichier.read_text(encoding='utf-8'))[champ] == 'Résultat'
        lanceur.assert_not_called()
        verrou.acquerir.assert_awaited_once()
        assert verrou.acquerir.call_args.kwargs['gb'] == 3
        contexte.moteurs[moteur].start.assert_awaited_once()
