from __future__ import annotations

import os
import subprocess

from vertia.chemins import ROOT
from vertia.engines.base import MemoryNeeds
from vertia.engines.travailleurs import MoteurTravailleurs

TRAVAILLEURS = ('chatterbox', 'kokoro', 'whisper')
TRAVAILLEURS_CPU = ('piper',)


def python_travailleur(chemins, nom):
    venv = chemins.engines_dir / 'voix' / nom / '.venv'
    return venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


class VoixEngine(MoteurTravailleurs):
    memory = MemoryNeeds(vram_mb=None, note='Besoins VRAM des travailleurs voix à mesurer.')

    def __init__(self, chemins, *, pythons=None, scripts=None, delai_pret=600,
                 delai_requete=1800, launcher=subprocess.Popen):
        interpretes = {nom: python_travailleur(chemins, nom) for nom in TRAVAILLEURS}
        interpretes.update(pythons or {})
        fichiers = {nom: ROOT / 'modules/voix/travailleurs' / f'travailleur_{nom}.py'
                    for nom in TRAVAILLEURS}
        fichiers.update(scripts or {})
        super().__init__(chemins, 'Voix', {nom: (interpretes[nom], fichiers[nom]) for nom in TRAVAILLEURS},
                         environnement=dict(HF_HOME=str(chemins.models_dir / 'hf'),
                                            HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
                                            VERTIA_WHISPER_DIR=str(chemins.models_dir / 'whisper'),
                                            PYTHONIOENCODING='utf-8'),
                         delai_pret=delai_pret, delai_requete=delai_requete, launcher=launcher)


def dossier_piper(chemins):
    return chemins.models_dir / 'voix/piper'


class PiperEngine(MoteurTravailleurs):
    memory = MemoryNeeds(vram_mb=0, note='Piper sur processeur, sans jeton GPU.')

    def __init__(self, chemins, *, python=None, script=None, delai_pret=120,
                 delai_requete=600, launcher=subprocess.Popen):
        super().__init__(chemins, 'Piper', {'piper': (
            python or python_travailleur(chemins, 'piper'),
            script or ROOT / 'modules/voix/travailleurs/travailleur_piper.py')},
            environnement=dict(VERTIA_PIPER_DIR=str(dossier_piper(chemins)), PYTHONIOENCODING='utf-8'),
            delai_pret=delai_pret, delai_requete=delai_requete, launcher=launcher)
