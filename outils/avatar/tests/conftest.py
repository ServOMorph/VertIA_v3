import itertools
import json
import subprocess

from PIL import Image
import pytest

from outils.avatar import cli
from outils.clip.portail import Portail


class PortailSimule:
    """Remplace le processus vertia_gen.py : aucune génération réelle."""

    def __init__(self, dossier):
        self.dossier = dossier
        self.soumissions = []
        self.actions = []
        self.codes_etat = []
        self.livraisons = itertools.count(1)
        self.fichiers = {}
        self.client = Portail(intervalle=0, delai=30, executer=self.executer, avertir=lambda _: None)

    def executer(self, commande, **options):
        action, *arguments = commande[4:]
        self.actions.append(action)
        if action == 'etat':
            code = self.codes_etat.pop(0) if self.codes_etat else 0
            sortie = '\n'.join(map(str, self.livrer(arguments[0]))) if code == 0 else ''
            return subprocess.CompletedProcess(commande, code, sortie, '')
        if action == 'retour':
            return subprocess.CompletedProcess(commande, 0, '', '')
        assert action == 'image.generer'
        assert arguments[:3] == ['--session', 'vertia', '--sans-attente']
        params = {}
        for index, argument in enumerate(arguments):
            if argument == '--param':
                nom, valeur = arguments[index + 1].split('=', 1)
                params[nom] = json.loads(valeur)
        for nom in params.get('references', []):
            assert (self.dossier / 'inbox' / nom).is_file()
        self.soumissions.append(params)
        return subprocess.CompletedProcess(commande, 2, '', f'id={len(self.soumissions):032x}\n')

    def livrer(self, identifiant):
        if identifiant not in self.fichiers:
            numero = next(self.livraisons)
            image = self.dossier / f'livraison_{numero}.png'
            Image.new('RGB', (96, 168), (numero * 37 % 256, numero * 91 % 256, 120)).save(image)
            annexe = image.with_suffix('.json')
            annexe.write_text('{}', encoding='utf-8')
            self.fichiers[identifiant] = [image, annexe]
        return self.fichiers[identifiant]


@pytest.fixture
def espace(tmp_path, monkeypatch):
    monkeypatch.setenv('VERTIA_AVATARS_DIR', str(tmp_path / 'avatars'))
    monkeypatch.setenv('VERTIA_INBOX_DIR', str(tmp_path / 'inbox'))
    return tmp_path


@pytest.fixture
def simulation(espace):
    return PortailSimule(espace)


@pytest.fixture
def lancer(espace, simulation, capsys):
    def executer(*arguments, attendu=0):
        code = cli.main(list(arguments), portail=simulation.client)
        sortie = capsys.readouterr()
        assert code == attendu, sortie.err
        return sortie

    return executer
