import os
from pathlib import Path
import sys
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'src/vertia/engines/travailleurs_protocole'))
from protocole import initialiser, servir


def main():
    _, canal = initialiser()
    from piper import PiperVoice, SynthesisConfig

    dossier = Path(os.environ['VERTIA_PIPER_DIR'])
    voix = {}

    def traiter(p):
        if p['action'] != 'synthese':
            raise ValueError('Action inconnue.')
        nom = p['voix']
        if nom not in voix:
            voix[nom] = PiperVoice.load(dossier / f'{nom}.onnx')
        modele = voix[nom]
        config = SynthesisConfig(
            speaker_id=p['locuteur'] if modele.config.num_speakers > 1 else None,
            length_scale=modele.config.length_scale / p['vitesse'])
        with wave.open(str(Path(p['sortie']) / 'voix_1.wav'), 'wb') as audio:
            modele.synthesize_wav(p['texte'], audio, syn_config=config)
        return ['voix_1.wav']

    servir(canal, traiter)


if __name__ == '__main__':
    main()
