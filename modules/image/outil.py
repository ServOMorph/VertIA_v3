from pathlib import Path

from PIL import Image

from vertia.tools.base import ParameterError
from vertia.tools.image import ImageTool

from .outil_retouche import ouvrir_image_inbox, png, taille_travail


class OutilImage:
    capacite = 'image.generer'
    moteur = 'comfy'
    parameters = dict(ImageTool.parameters, mode='t2i ou edit (image à partir de références)',
                      references='0 en t2i ; 1..3 noms d’images PNG, JPEG ou WebP dans inbox en edit',
                      masque='aucun masque')

    def __init__(self, settings, chemins, moteurs):
        self.adapter = moteurs[self.moteur]
        self.validation = ImageTool(self.adapter)
        self.inbox = chemins.inbox_dir

    def valider(self, params):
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
