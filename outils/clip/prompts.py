"""Proposition et composition des prompts de chaque plan."""

import json
import re

from .etapes import STYLE, lire_texte, texte_non_vide
from .plans import PLANS, lire_json
from .projet import ErreurClip, ecrire_json, empreinte, empreinte_fichier


PROMPTS = '07_prompts/prompts.json'
PROPOSITION = '07_prompts/proposition.json'
TAILLE_LOT = 12
SYSTEME = (
    'Rédige les prompts du clip en anglais. Réponds par du JSON avec « commun » '
    '(image et negatif facultatifs) et « plans » (exactement une fiche par numéro, '
    'avec n, image, mouvement et negatif facultatif). Si « commun » est déjà fourni, '
    'utilise-le en contexte sans le répéter. Le prompt image décrit la première image du plan, '
    'le mouvement décrit son animation. Le style sera ajouté automatiquement. '
    'Privilégie des descriptions concises.'
)


def champ(objet, nom, *, requis=False):
    valeur = objet.get(nom, '' if not requis else None)
    if (not isinstance(valeur, str) or '\0' in valeur
            or (requis and not texte_non_vide(valeur))):
        raise ErreurClip(f'Le champ « {nom} » des prompts est invalide.')
    return valeur.strip()


def composer(*parties, maximum):
    texte = '\n'.join(partie for partie in parties if partie)
    if len(texte) > maximum:
        raise ErreurClip(f'Un prompt composé dépasse {maximum} caractères.')
    return texte


def valider_prompts(document, plans, style):
    if not isinstance(document, dict):
        raise ErreurClip('Le document des prompts doit être un objet JSON.')
    commun, fiches = document.get('commun', {}), document.get('plans')
    if not isinstance(commun, dict) or not isinstance(fiches, list):
        raise ErreurClip('Le document doit contenir une liste de prompts et un objet commun facultatif.')
    attendus = {plan['n'] for plan in plans}
    image_commune, negatif_commun = champ(commun, 'image'), champ(commun, 'negatif')
    resultat = {}
    for fiche in fiches:
        n = fiche.get('n') if isinstance(fiche, dict) else None
        if type(n) is not int or n not in attendus or n in resultat:
            raise ErreurClip('Le document doit contenir un prompt par numéro de plan, sans doublon.')
        resultat[n] = dict(
            n=n, image=composer(champ(fiche, 'image', requis=True), image_commune,
                               champ(style, 'bloc_prompt', requis=True), maximum=4000),
            mouvement=composer(champ(fiche, 'mouvement', requis=True), maximum=4000),
            negatif=composer(champ(style, 'negatif'), negatif_commun, champ(fiche, 'negatif'), maximum=2000),
        )
    if resultat.keys() != attendus:
        raise ErreurClip('Il manque un ou plusieurs prompts de plan.')
    return {'plans': [resultat[plan['n']] for plan in plans]}


def extraire_proposition(texte):
    blocs = re.findall(r'```(?:json)?[^\S\r\n]*\r?\n([\s\S]*?)```', texte, re.IGNORECASE)
    decodeur = json.JSONDecoder()
    for bloc in [texte.strip(), *blocs]:
        try:
            document = json.loads(bloc)
        except ValueError:
            continue
        if isinstance(document, dict) and 'plans' in document:
            return document
    for debut in re.finditer(r'\{', texte):
        try:
            document, _ = decodeur.raw_decode(texte, debut.start())
        except ValueError:
            continue
        if isinstance(document, dict) and 'plans' in document:
            return document
    raise ErreurClip('Aucun document JSON de prompts trouvé dans la réponse.')


def choisir_prompts(projet, source):
    projet.exiger_parents('prompts')
    plans = lire_json(projet.chemin(PLANS))['plans']
    style = lire_json(projet.chemin(STYLE))
    document = lire_json(source)
    if isinstance(document, dict) and 'reponse' in document and 'json' in document:
        document = document['json']
    resultat = valider_prompts(document, plans, style)
    destination = projet.chemin(PROMPTS)
    ecrire_json(destination, resultat)
    projet.terminer('prompts', [PROMPTS])
    return destination


def proposer_lot(projet, portail, plans, style, commun, index, plusieurs_lots):
    contexte = dict(plans=[dict(n=p['n'], description=p['description'], debut=p['debut'], fin=p['fin'])
                           for p in plans], style=style)
    if commun is not None:
        contexte['commun'] = commun
    prompt = json.dumps(contexte, ensure_ascii=False)
    if len(prompt) > 32000:
        raise ErreurClip('Les descriptions et le style dépassent la longueur acceptée par le portail.')
    params = dict(prompt=prompt, seed=projet.reglages['graine'], systeme=SYSTEME)
    suffixe = f'.{index}' if plusieurs_lots else ''
    relatif = f'07_prompts/reponse{suffixe}.md'
    cle = f'prompts.proposer{suffixe}'
    signature = empreinte(params)
    cache = projet.apercus.get(cle, {})
    if (plusieurs_lots and cache.get('empreinte') == signature and cle not in projet.demandes
            and projet.fichier_intact(relatif, cache.get('sha256'))):
        chemin = projet.chemin(relatif)
    else:
        chemin = portail.produire(projet, cle, 'chat.generer', params, relatif)
    reponse = lire_texte(chemin)
    document = extraire_proposition(reponse)
    if commun is not None:
        document['commun'] = commun
    valider_prompts(document, plans, style)
    if plusieurs_lots:
        projet.apercus[cle] = dict(empreinte=signature, sha256=empreinte_fichier(chemin))
        projet.sauver()
    return reponse, document


def proposer_prompts(projet, portail):
    projet.exiger_parents('prompts')
    plans = lire_json(projet.chemin(PLANS))['plans']
    style = lire_json(projet.chemin(STYLE))
    lots = [plans[i:i + TAILLE_LOT] for i in range(0, len(plans), TAILLE_LOT)]
    commun = None
    reponses, fiches = [], []
    for index, lot in enumerate(lots, 1):
        reponse, document = proposer_lot(projet, portail, lot, style, commun, index, len(lots) > 1)
        commun = document.get('commun', {})
        reponses.append(reponse)
        fiches.extend(document['plans'])
    if len(lots) > 1:
        document = dict(commun=commun, plans=fiches)
    destination = projet.chemin(PROPOSITION)
    ecrire_json(destination, dict(reponse='\n\n'.join(reponses), json=document))
    if len(lots) > 1:
        for index in range(1, len(lots) + 1):
            projet.apercus.pop(f'prompts.proposer.{index}', None)
        projet.sauver()
    return destination
