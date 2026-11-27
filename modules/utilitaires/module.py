from vertia.chemins import resoudre_chemins
from vertia.engines.base import MemoryNeeds
from vertia.engines.llamacpp import LlamaCppEngine
from vertia.modules.contrat import Module

from .outil import MODELE_TEXTE, MODELE_VISION, OutilDescription, OutilLecture, OutilTexte

EXECUTABLE = 'llamacpp/llama-server.exe'
POIDS_TEXTE = f'llamacpp/lfm3/LFM3-1.7B/{MODELE_TEXTE}.gguf'
POIDS_VISION = f'llamacpp/lfm3/LFM3-VL-2B/{MODELE_VISION}.gguf'
MMPROJ = 'llamacpp/lfm3/LFM3-VL-2B/mmproj-LFM3-VL-2B-Q8_0.gguf'
POIDS = [POIDS_TEXTE, POIDS_VISION, MMPROJ]
BESOINS = {
    'lfm3_texte': MemoryNeeds(vram_mb=2560, jeton_gb=3, note='LFM3 par llama.cpp'),
    'lfm3_vision': MemoryNeeds(vram_mb=3072, jeton_gb=3, note='LFM3 par llama.cpp'),
}


def fabrique_texte(settings, chemins):
    return LlamaCppEngine(chemins.engines_dir / EXECUTABLE, chemins.models_dir / POIDS_TEXTE,
                          settings.llamacpp_port, vram_mb=BESOINS['lfm3_texte'].vram_mb)


def fabrique_vision(settings, chemins):
    return LlamaCppEngine(chemins.engines_dir / EXECUTABLE, chemins.models_dir / POIDS_VISION,
                          settings.llamacpp_port + 1, mmproj=chemins.models_dir / MMPROJ,
                          vram_mb=BESOINS['lfm3_vision'].vram_mb)


def sante():
    chemins = resoudre_chemins()
    executable_present = (chemins.engines_dir / EXECUTABLE).is_file()
    poids_manquants = [nom for nom in POIDS if not (chemins.models_dir / nom).is_file()]
    return dict(pret=executable_present and not poids_manquants, executable_present=executable_present,
                poids_manquants=poids_manquants)


MODULE = Module(nom='utilitaires', activite='llm', titre='Utilitaires LFM3', version='0.1.0',
                capacites=['texte.utilitaire', 'vision.lire', 'vision.decrire'],
                outils={'utilitaire': OutilTexte, 'lire': OutilLecture, 'decrire': OutilDescription},
                moteurs={'lfm3_texte': fabrique_texte, 'lfm3_vision': fabrique_vision},
                besoins=BESOINS, poids=POIDS, sante=sante, lien=None)
