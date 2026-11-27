import base64
import json
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

from modules.image.outil_retouche import ouvrir_image_inbox, png
from vertia.engines.base import EngineError
from vertia.tools.base import ParameterError

from . import taches

MODELE_TEXTE = 'LFM3-1.7B-Q4_K_M'
MODELE_VISION = 'LFM3-VL-2B-Q4_K_M'
Identifiant = Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9_]{0,39}$')]
Description = Annotated[str, StringConstraints(max_length=200)]

BUDGETS = dict(titre=32, choix_outil=16, reecriture_prompt=200, resume=400, extraction=512)


class ParametresTexte(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
    tache: Literal['titre', 'resume', 'extraction', 'choix_outil', 'reecriture_prompt']
    phrases: int | None = Field(default=None, ge=1, le=5)
    cles: list[Identifiant] | None = Field(default=None, min_length=1, max_length=20)
    outils: list[Identifiant] | None = Field(default=None, min_length=2, max_length=20)
    descriptions: dict[Identifiant, Description] | None = None

    @model_validator(mode='after')
    def coherence(self):
        reserves = dict(phrases='resume', cles='extraction', outils='choix_outil', descriptions='choix_outil')
        for champ, tache in reserves.items():
            if champ in self.model_fields_set:
                if self.tache != tache:
                    raise ValueError(f'{champ} est réservé à {tache}.')
                if getattr(self, champ) is None:
                    raise ValueError(f'{champ} ne peut pas être null.')
        for champ in ('cles', 'outils'):
            valeurs = getattr(self, champ)
            if self.tache == reserves[champ] and valeurs is None:
                raise ValueError(f'{champ} est obligatoire pour {self.tache}.')
            if valeurs is not None and len(set(valeurs)) != len(valeurs):
                raise ValueError(f'{champ} contient des doublons.')
        if self.descriptions and not self.descriptions.keys() <= set(self.outils):
            raise ValueError('Chaque description doit correspondre à un outil de la liste.')
        if self.tache == 'resume' and self.phrases is None:
            self.phrases = 2
        return self


class ParametresVision(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    source: str
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None


def _valider(params, modele):
    try:
        return modele.model_validate(params).model_dump(exclude_none=True)
    except ValidationError as exc:
        raise ParameterError(exc.json(include_url=False, include_context=False, include_input=False)) from None


def _ecrire(dossier, nom, contenu):
    fichier = dossier / nom
    fichier.write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding='utf-8')
    return [fichier]


async def _completer(adapter, messages, budget, valider, erreur):
    for essai, reflexion, max_tokens in ((1, False, budget), (2, True, 1500)):
        reponse = await adapter.completer(messages, max_tokens=max_tokens, reflexion=reflexion)
        try:
            resultat = valider(reponse['texte'])
        except taches.ReponseInvalide:
            continue
        return resultat, dict(essais=essai, reflexion=reponse['reflexion'], duree_s=reponse['duree_s'])
    raise EngineError(erreur)


class OutilTexte:
    capacite = 'texte.utilitaire'
    moteur = 'lfm3_texte'
    parameters = {
        'prompt': 'texte d’entrée, 1..20000 caractères',
        'tache': 'titre, resume, extraction, choix_outil ou reecriture_prompt',
        'phrases': 'resume seulement, 1..5, défaut 2',
        'cles': '1..20 identifiants distincts, obligatoire pour extraction',
        'outils': '2..20 noms distincts, obligatoire pour choix_outil',
        'descriptions': 'choix_outil seulement, objet nom -> description de 200 caractères maximum',
    }

    def __init__(self, settings, chemins, moteurs):
        self.adapter = moteurs[self.moteur]

    def valider(self, params):
        return _valider(params, ParametresTexte)

    async def executer(self, params, dossier: Path):
        options = self.valider(params)
        tache = options.pop('tache')
        prompt = options.pop('prompt')
        messages = getattr(taches, f'messages_{tache}')(prompt, **options)
        valider = getattr(taches, f'valider_{tache}')
        options_validation = {cle: options[cle] for cle in ('cles', 'outils') if cle in options}
        resultat, details = await _completer(
            self.adapter, messages, BUDGETS[tache], lambda texte: valider(texte, **options_validation),
            f'Réponse LFM3 invalide pour la tâche {tache}.')
        return _ecrire(dossier, 'resultat.json', dict(tache=tache, resultat=resultat, modele=MODELE_TEXTE, **details))


def _texte_vision(texte):
    texte = texte.strip()
    if not texte:
        raise taches.ReponseInvalide
    return texte


class OutilVision:
    moteur = 'lfm3_vision'
    parameters = {
        'source': 'nom obligatoire d’une image PNG, JPEG ou WebP dans inbox',
        'prompt': 'consigne facultative, 1..2000 caractères',
    }

    def __init__(self, settings, chemins, moteurs):
        self.adapter = moteurs[self.moteur]
        self.inbox = chemins.inbox_dir

    def _preparer(self, params):
        params = _valider(params, ParametresVision)
        return params, ouvrir_image_inbox(self.inbox, params['source'])

    def valider(self, params):
        params, _ = self._preparer(params)
        return params

    async def executer(self, params, dossier: Path):
        params, image = self._preparer(params)
        taille = image.size
        image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
        url = 'data:image/png;base64,' + base64.b64encode(png(image)).decode('ascii')
        messages = [dict(role='user', content=[
            dict(type='image_url', image_url=dict(url=url)),
            dict(type='text', text=params.get('prompt', self.consigne)),
        ])]
        texte, details = await _completer(self.adapter, messages, self.budget, _texte_vision,
                                          f'Réponse LFM3 vide pour {self.capacite}.')
        return _ecrire(dossier, 'vision.json', dict(
            capacite=self.capacite, texte=texte, modele=MODELE_VISION, taille=taille, **details))


class OutilLecture(OutilVision):
    capacite = 'vision.lire'
    consigne = 'Recopie fidèlement le texte de cette image, ligne par ligne, sans commentaire.'
    budget = 2048


class OutilDescription(OutilVision):
    capacite = 'vision.decrire'
    consigne = 'Décris cette image en français en deux phrases.'
    budget = 400
