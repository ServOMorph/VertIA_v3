from vertia.chemins import resoudre_chemins
from vertia.engines.voix import TRAVAILLEURS, TRAVAILLEURS_CPU, PiperEngine, VoixEngine, python_travailleur
from vertia.modules.contrat import Module

from .outil import OutilSynthese, OutilTranscription

POIDS = [
    'hf/hub/models--ResembleAI--chatterbox',
    'hf/hub/models--hexgrad--Kokoro-82M',
    'whisper/large-v3-turbo.pt',
    'voix/references/kokoro_ff_siwis.wav',
    'voix/piper/fr_FR-siwis-medium.onnx',
    'voix/piper/fr_FR-siwis-medium.onnx.json',
    'voix/piper/fr_FR-upmc-medium.onnx',
    'voix/piper/fr_FR-upmc-medium.onnx.json',
]


def fabrique(settings, chemins):
    return VoixEngine(chemins)


def fabrique_piper(settings, chemins):
    return PiperEngine(chemins)


def sante():
    chemins = resoudre_chemins()
    venvs = [nom for nom in TRAVAILLEURS + TRAVAILLEURS_CPU if not python_travailleur(chemins, nom).is_file()]
    poids = [nom for nom in POIDS if not (chemins.models_dir / nom).exists()]
    return dict(pret=not venvs and not poids, venvs_manquants=venvs, poids_manquants=poids)


MODULE = Module(nom='voix', activite='voix', titre='Voix', version='0.2.0',
                capacites=['voix.generer', 'voix.transcrire'],
                outils={'generer': OutilSynthese, 'transcrire': OutilTranscription},
                moteurs={'voix': fabrique, 'voix_piper': fabrique_piper}, besoins={}, poids=POIDS, sante=sante, lien='/voix')
