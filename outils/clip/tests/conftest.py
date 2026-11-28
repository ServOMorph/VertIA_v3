import itertools
import json
import subprocess
import sys
import wave

from PIL import Image
import pytest

from outils.clip.portail import Portail
from outils.clip.projet import ROOT


class PortailSimule:
    def __init__(self, dossier):
        self.dossier = dossier
        self.fichiers = []
        self.actions = []
        self.soumissions = []
        self.codes_etat = iter(())
        self.code_retour = 0
        self.avec_identifiant = True
        self.identifiants = itertools.count(1)
        self.avertissements = []
        self.client = Portail(intervalle=0, delai=30, executer=self.executer, avertir=self.avertissements.append)

    def livrer_texte(self, texte):
        reponse = self.dossier / 'livraison.md'
        reponse.write_text(texte, encoding='utf-8')
        meta = self.dossier / 'livraison.json'
        meta.write_text('{}', encoding='utf-8')
        self.fichiers = [reponse, meta]

    def livrer_image(self):
        chemin = self.dossier / 'livraison.png'
        Image.new('RGB', (480, 832), '#426789').save(chemin)
        self.fichiers = [chemin]

    def livrer_video(self, contenu=b'video'):
        chemin = self.dossier / 'livraison.mp4'
        chemin.write_bytes(b'\x00\x00\x00\x18ftypmp42' + contenu)
        self.fichiers = [chemin]

    def livrer_musique(self):
        chemin = self.dossier / 'musique_1.wav'
        with wave.open(str(chemin), 'wb') as audio:
            audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            audio.writeframes(bytes(16000))
        meta = self.dossier / 'musique_1.json'
        meta.write_text(json.dumps({'seed': 42}), encoding='utf-8')
        self.fichiers = [chemin, meta]

    def executer(self, commande, **options):
        assert commande[:4] == [sys.executable, '-X', 'utf8', str(ROOT / 'vertia_gen.py')]
        assert options['cwd'] == ROOT
        assert options['timeout'] > 0
        action, *arguments = commande[4:]
        self.actions.append((action, *arguments))
        if action == 'etat':
            code = next(self.codes_etat, 0)
            if isinstance(code, BaseException):
                raise code
            stdout = '\n'.join(map(str, self.fichiers)) if code == 0 else ''
            stderr = 'Consigne confidentielle' + (' Demande annulée.' if code == 1 else '')
            return subprocess.CompletedProcess(commande, code, stdout, stderr)
        if action == 'retour':
            assert arguments[1] == 'valide'
            return subprocess.CompletedProcess(commande, self.code_retour, '', '')
        assert action in {'chat.generer', 'image.generer', 'musique.generer', 'video.generer'}
        assert arguments[:3] == ['--session', 'vertia', '--sans-attente']
        self.soumissions.append(arguments)
        identifiant = f'{next(self.identifiants):032x}' if self.avec_identifiant else ''
        return subprocess.CompletedProcess(commande, 2, '', f'id={identifiant}\n')


@pytest.fixture
def espace(tmp_path, monkeypatch):
    monkeypatch.setenv('VERTIA_CLIPS_DIR', str(tmp_path / 'clips'))
    monkeypatch.setenv('VERTIA_INBOX_DIR', str(tmp_path / 'inbox'))
    return tmp_path


@pytest.fixture
def simulation(espace):
    return PortailSimule(espace)
