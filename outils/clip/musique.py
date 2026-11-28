"""Propositions musicales, génération et sélection des prises."""

import json
import math
from pathlib import Path
import re

from .etapes import SCRIPT, STYLE, lire_texte, liste_bornee, texte_non_vide
from .portail import preparer_inbox
from .projet import ErreurClip, copier_atomiquement, ecrire_json, empreinte, empreinte_fichier


PROPOSITIONS = '04_musique/propositions.json'
MUSIQUE = '04_musique/musique.wav'
PRISES = '04_musique/prises'
CAPACITE = 'musique.generer'
CHAMPS_AUDIO = ('prompt', 'paroles', 'instrumental', 'langue', 'bpm', 'tonalite')


def valider_bpm(bpm):
    if type(bpm) is not int or not 30 <= bpm <= 300:
        raise ErreurClip('Le tempo doit être un entier entre 30 et 300 BPM.')
    return bpm


def valider_propositions(donnees):
    propositions = donnees.get('propositions') if isinstance(donnees, dict) else None
    if not liste_bornee(propositions, 1, 6):
        raise ErreurClip('Le document doit contenir de 1 à 6 propositions musicales.')
    identifiants = set()
    normalisees = []
    for proposition in propositions:
        if not isinstance(proposition, dict):
            raise ErreurClip('Chaque proposition musicale doit être un objet JSON.')
        identifiant, nom, description, prompt = (proposition.get(cle) for cle in
                                                 ('id', 'nom', 'description', 'prompt'))
        if not isinstance(identifiant, str) or not re.fullmatch(r'[a-z0-9-]{1,40}', identifiant):
            raise ErreurClip('Un identifiant de proposition musicale est invalide.')
        if identifiant in identifiants:
            raise ErreurClip('Les identifiants des propositions musicales doivent être uniques.')
        identifiants.add(identifiant)
        if not all(map(texte_non_vide, (nom, description, prompt))) or len(prompt) > 1000:
            raise ErreurClip('Le nom, la description ou le prompt musical est invalide.')
        paroles = proposition.get('paroles', '')
        if not isinstance(paroles, str) or len(paroles) > 8000 or '\0' in paroles:
            raise ErreurClip('Les paroles doivent contenir au plus 8000 caractères.')
        instrumental = proposition.get('instrumental', not paroles.strip())
        if type(instrumental) is not bool or (instrumental and paroles.strip()):
            raise ErreurClip('Le réglage instrumental doit être booléen et compatible avec les paroles.')
        langue = proposition.get('langue', 'en')
        if not isinstance(langue, str) or not re.fullmatch(r'[a-z]{2}|unknown', langue):
            raise ErreurClip('La langue doit être un code de deux lettres minuscules ou « unknown ».')
        fiche = dict(id=identifiant, nom=nom, description=description, prompt=prompt.strip(),
                     paroles=paroles, instrumental=instrumental, langue=langue)
        if 'bpm' in proposition:
            fiche['bpm'] = valider_bpm(proposition['bpm'])
        if 'tonalite' in proposition:
            tonalite = proposition['tonalite']
            if not isinstance(tonalite, str) or len(tonalite) > 20 or '\0' in tonalite:
                raise ErreurClip('La tonalité doit contenir au plus 20 caractères.')
            fiche['tonalite'] = tonalite
        normalisees.append(fiche)
    return {'propositions': normalisees}


def charger_propositions(chemin, *, reponse=False):
    texte = lire_texte(chemin).strip()
    if reponse and (bloc := re.fullmatch(r'```(?:json)?\s*\n([\s\S]*?)```', texte, re.IGNORECASE)):
        texte = bloc[1]
    try:
        donnees = json.loads(texte)
    except ValueError:
        raise ErreurClip('Le document des propositions musicales contient un JSON invalide.') from None
    return valider_propositions(donnees)


def proposer_musique(projet, portail, source=None, consigne=''):
    projet.exiger_parents('musique')
    destination = projet.chemin(PROPOSITIONS)
    if source is not None:
        ecrire_json(destination, charger_propositions(source))
        return destination

    prompt = f'Script :\n{lire_texte(projet.chemin(SCRIPT))}'
    if projet.etapes['style']['etat'] == 'fait':
        prompt += f'\nStyle visuel retenu :\n{lire_texte(projet.chemin(STYLE))}'
    if consigne:
        prompt += f'\nConsigne : {consigne}'
    if len(prompt) > 32000:
        raise ErreurClip('Le script, le style et la consigne dépassent la longueur acceptée par le portail.')
    params = dict(prompt=prompt, seed=projet.reglages['graine'], systeme=(
        'Propose trois musiques pour ce clip. Réponds uniquement par un objet JSON avec une liste '
        '« propositions ». Chaque objet contient id unique (1 à 40 caractères parmi a-z, 0-9 et tiret), '
        'nom, description en français, prompt de génération en anglais (1 à 1000 caractères), '
        'paroles (0 à 8000 caractères), instrumental (booléen), langue (code ISO à deux lettres '
        'minuscules ou unknown), éventuellement bpm (entier de 30 à 300) et tonalite (20 caractères maximum).'
    ))

    reponse = portail.produire(projet, 'musique.proposer', 'chat.generer', params,
                              '04_musique/reponse_musique.md')
    ecrire_json(destination, charger_propositions(reponse, reponse=True))
    return destination


def prendre_graine(projet, graine):
    if graine is None:
        return projet.reglages['graine']
    if type(graine) is not int or not 0 <= graine <= 2**32 - 1:
        raise ErreurClip('La graine doit être un entier entre 0 et 4294967295.')
    return graine


def registre_prises(projet):
    return projet.donnees.setdefault('prises', {})


def produire_prise(projet, portail, identifiant, proposition, params, parente=None):
    relatif = f'{PRISES}/{identifiant}.wav'
    registre = registre_prises(projet)
    fiche = registre.get(identifiant, {})
    signature = empreinte([CAPACITE, params])
    if (fiche.get('empreinte') == signature and identifiant not in projet.demandes
            and projet.fichier_intact(relatif, fiche.get('sha256'))):
        return projet.chemin(relatif)

    def enregistrer(chemin):
        meta = chemin.with_suffix('.json')
        try:
            with chemin.open('rb') as audio:
                entete = audio.read(12)
            if (entete[:4] != b'RIFF' or entete[8:] != b'WAVE'
                    or not isinstance(json.loads(meta.read_text(encoding='utf-8-sig')), dict)):
                raise ValueError
        except (OSError, ValueError):
            raise ErreurClip('Le portail n’a pas livré un WAV et des métadonnées JSON lisibles.', 1) from None
        registre[identifiant] = dict(id=identifiant, proposition=proposition, parametres=params,
                                    empreinte=signature, sha256=empreinte_fichier(chemin), parente=parente)

    return portail.produire(projet, identifiant, CAPACITE, params, relatif, essais=3, apres_copie=enregistrer)


def generer_prises(projet, portail, ids, graine=None):
    projet.exiger_parents('musique')
    seed = prendre_graine(projet, graine)
    propositions = charger_propositions(projet.chemin(PROPOSITIONS))['propositions']
    propositions = {proposition['id']: proposition for proposition in propositions}
    if not ids or any(identifiant not in propositions for identifiant in ids):
        raise ErreurClip('La liste contient un identifiant de proposition musicale inconnu ou vide.')
    chemins = []
    for identifiant in dict.fromkeys(ids):
        proposition = propositions[identifiant]
        params = {cle: proposition[cle] for cle in CHAMPS_AUDIO if cle in proposition}
        params.update(duree=projet.reglages['duree_s'], seed=seed)
        chemins.append(produire_prise(projet, portail, f'{identifiant}_s{seed}', identifiant, params))
    return chemins


def verifier_prise(projet, identifiant):
    fiche = registre_prises(projet).get(identifiant)
    if fiche is None:
        raise ErreurClip('Prise musicale inconnue.')
    relatif = f'{PRISES}/{identifiant}.wav'
    if not projet.fichier_intact(relatif, fiche['sha256']):
        raise ErreurClip('La prise musicale a été modifiée ou est introuvable.')
    return fiche, projet.chemin(relatif)


def retoucher_prise(projet, portail, identifiant, *, prompt=None, bpm=None, graine=None, force_cover=None):
    projet.exiger_parents('musique')
    fiche, source = verifier_prise(projet, identifiant)
    params = {cle: valeur for cle, valeur in fiche['parametres'].items()
              if cle in (*CHAMPS_AUDIO, 'duree', 'seed')}
    if graine is not None:
        params['seed'] = prendre_graine(projet, graine)
    if prompt is not None:
        if not texte_non_vide(prompt) or len(prompt) > 1000:
            raise ErreurClip('Le prompt musical doit contenir de 1 à 1000 caractères.')
        params['prompt'] = prompt.strip()
    if bpm is not None:
        params['bpm'] = valider_bpm(bpm)
    if force_cover is not None:
        if (type(force_cover) not in (int, float) or not math.isfinite(force_cover)
                or not 0 <= force_cover <= 1):
            raise ErreurClip('La force de reprise doit être comprise entre 0 et 1.')
        params.update(tache='cover', source=preparer_inbox(source), force_cover=force_cover)

    signature = empreinte([CAPACITE, params])
    prefixe = f'{identifiant}_r'
    motif = re.compile(re.escape(prefixe) + r'([1-9][0-9]*)')
    for cle, demande in projet.demandes.items():
        if motif.fullmatch(cle) and demande['empreinte'] == signature:
            return produire_prise(projet, portail, cle, fiche['proposition'], params, identifiant)
    numeros = (int(match[1]) for cle in registre_prises(projet).keys() | projet.demandes.keys()
               if (match := motif.fullmatch(cle)))
    numero = max(numeros, default=0) + 1
    return produire_prise(projet, portail, f'{prefixe}{numero}', fiche['proposition'], params, identifiant)


def choisir_musique(projet, identifiant):
    projet.exiger_parents('musique')
    _, source = verifier_prise(projet, identifiant)
    destination = projet.chemin(MUSIQUE)
    copier_atomiquement(source, destination)
    projet.choix['musique'] = identifiant
    projet.terminer('musique', [MUSIQUE])
    return destination
