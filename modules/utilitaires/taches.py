import json
import math
import re
from unicodedata import category


class ReponseInvalide(ValueError):
    pass


def messages_texte(prompt, consigne):
    return [dict(role='system', content=consigne), dict(role='user', content=prompt)]


def messages_titre(prompt):
    return messages_texte(
        prompt, 'Donne un titre de 5 mots maximum, en français, sans guillemets ni ponctuation finale, '
                'pour ce texte. Réponds par le titre seul.')


def valider_titre(texte):
    titre = next((ligne.strip() for ligne in texte.splitlines() if ligne.strip()), '')
    if re.match(r'^[•●▪◦‣⁃]|^[-*+–—]\s|^(?:\(?\d+[.)]|\d+\s*[:\-–—])', titre):
        raise ReponseInvalide
    while titre and category(titre[0]).startswith('P'):
        titre = titre[1:].lstrip()
    while titre and category(titre[-1]).startswith('P'):
        titre = titre[:-1].rstrip()
    if not 1 <= len(titre.split()) <= 5 or len(titre) > 80:
        raise ReponseInvalide
    return titre


def messages_resume(prompt, phrases):
    return messages_texte(prompt, f'Résume ce texte en français en {phrases} phrase(s). Réponds par le résumé seul.')


def valider_resume(texte):
    texte = texte.strip()
    if not 1 <= len(texte) <= 2000:
        raise ReponseInvalide
    return texte


def messages_extraction(prompt, cles):
    return messages_texte(
        prompt, f'Extrais de ce texte les informations suivantes en JSON strict, avec exactement les clés '
                f'{json.dumps(cles)} ; valeur null si l’information est absente. Réponds par le JSON seul.')


def _constante_invalide(valeur):
    raise ReponseInvalide


def valider_extraction(texte, cles):
    bloc = re.fullmatch(r'```(?:json)?\s*(.*?)\s*```', texte.strip(), re.DOTALL | re.IGNORECASE)
    try:
        objet = json.loads(bloc[1] if bloc else texte, parse_constant=_constante_invalide)
    except (ValueError, RecursionError):
        raise ReponseInvalide from None
    if not isinstance(objet, dict):
        raise ReponseInvalide
    resultat = {cle: objet.get(cle) for cle in cles}
    for valeur in resultat.values():
        if isinstance(valeur, (dict, list)) or isinstance(valeur, float) and not math.isfinite(valeur):
            raise ReponseInvalide
    return resultat


def messages_choix_outil(prompt, outils, descriptions=None):
    descriptions = descriptions or {}
    liste = '\n'.join(f'- {nom} : {descriptions[nom]}' if nom in descriptions else f'- {nom}' for nom in outils)
    return messages_texte(prompt, f'Outils disponibles :\n{liste}\nRéponds uniquement par le nom de l’outil adapté à cette demande.')


def valider_choix_outil(texte, outils):
    choix = [nom for nom in outils if re.search(rf'\b{re.escape(nom)}\b', texte)]
    if len(choix) != 1:
        raise ReponseInvalide
    return choix[0]


def messages_reecriture_prompt(prompt):
    return messages_texte(
        prompt, 'Réécris en anglais, en une phrase descriptive détaillée pour un modèle de génération d’image. '
                'Réponds par la phrase seule.')


def valider_reecriture_prompt(texte):
    lignes = texte.strip().splitlines()
    if len(lignes) != 1:
        raise ReponseInvalide
    phrase = lignes[0].strip(' "\'«»“”‘’\t')
    if not 1 <= len(phrase) <= 1000:
        raise ReponseInvalide
    return phrase
