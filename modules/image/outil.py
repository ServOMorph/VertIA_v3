from pathlib import Path

from PIL import Image

from vertia.tools.base import ParameterError
from vertia.tools.image import ImageTool

from .outil_retouche import ouvrir_image_inbox, png, taille_travail

MODELES = ('qwen', 'z_image')
POIDS_Z_IMAGE = [
    'comfy/unet/z_image_turbo-Q4_K_M.gguf',
    'comfy/text_encoders/qwen_3_4b_fp8_mixed.safetensors',
    'comfy/vae/z_image_ae.safetensors',
]


class OutilImage:
    capacite = 'image.generer'
    moteur = 'comfy'
    parameters = dict(ImageTool.parameters, mode='t2i ou edit (image à partir de références)',
                      references='0 en t2i ; 1..3 noms d’images PNG, JPEG ou WebP dans inbox en edit',
                      masque='aucun masque', etapes='1..30, défaut 25 (8 avec z_image)',
                      modele='qwen (défaut) ou z_image (texte vers image seul)')

    def __init__(self, settings, chemins, moteurs):
        self.adapter = moteurs[self.moteur]
        self.validation = ImageTool(self.adapter)
        self.inbox = chemins.inbox_dir
        self.models = chemins.models_dir

    def _preparer_z_image(self, params):
        if (params.get('mode', 't2i') != 't2i' or params.get('references')
                or params.get('masque') is not None):
            raise ParameterError('Le modèle z_image ne fait que du texte vers image : '
                                 'ni mode edit, ni référence, ni retouche ou masque.')
        manquants = [poids for poids in POIDS_Z_IMAGE if not (self.models / poids).is_file()]
        if manquants:
            raise ParameterError('Poids Z-Image absents de models/ : ' + ', '.join(manquants) + '.')
        params.setdefault('etapes', 8)

    def valider(self, params):
        modele = None
        if isinstance(params, dict) and 'modele' in params:
            params = dict(params)
            modele = params.pop('modele')
            if modele not in MODELES:
                raise ParameterError('Modèle inconnu : modele doit valoir qwen ou z_image.')
            if modele == 'z_image':
                self._preparer_z_image(params)
        try:
            references = params.get('references') if isinstance(params, dict) else None
            if isinstance(references, list) and references and params.get('mode') == 'edit':
                if len(references) > 3 or not all(isinstance(nom, str) for nom in references):
                    raise ValueError('Trois références au maximum, sous forme de noms.')
                bruts = dict(params, references=[])
                result = self.validation.validate(dict(bruts, mode='t2i'))
                result.update(mode='edit', references=list(references))
            else:
                result = self.validation.validate(params)
        except ValueError as exc:
            raise ParameterError(str(exc)) from exc
        if result['masque'] is not None:
            raise ParameterError('image.generer n’accepte aucun masque.')
        if result['mode'] == 'edit':
            if not result['references']:
                raise ParameterError('Le mode edit exige au moins une référence.')
            if len(set(result['references'])) != len(result['references']):
                raise ParameterError('Références en double.')
            for nom in result['references']:
                ouvrir_image_inbox(self.inbox, nom)
        elif result['references']:
            raise ParameterError('Le mode t2i ne prend aucune référence.')
        if modele is not None:
            result['modele'] = modele
        return result

    async def executer(self, params, dossier: Path) -> list[Path]:
        params = self.valider(params)
        envoyees = []
        for nom in params['references']:
            source = ouvrir_image_inbox(self.inbox, nom)
            reduite = source.resize(taille_travail(source.size), Image.Resampling.LANCZOS)
            envoyees.append(await self.adapter.upload_image(png(reduite), 'image/png'))
        result = await self.adapter.generate(dict(params, references=envoyees), lambda progression: None)
        fichiers = []
        for index, image in enumerate(result.get('images', []), 1):
            data, mime = await self.adapter.preview(image, formats={'.png': 'image/png'})
            if mime != 'image/png' or not data:
                raise ValueError('Le moteur doit produire une image PNG non vide.')
            fichier = dossier / f'image_{index}.png'
            fichier.write_bytes(data)
            fichiers.append(fichier)
        return fichiers
