"""Composition des prompts et empreintes de fraîcheur des images."""

from outils.clip.projet import empreinte

from .questionnaire import ErreurAvatar, actives, choix_retenu


LIMITE_PROMPT = 4000
VUES = ('face', 'dos', 'profil_gauche', 'profil_droit')
NOMS_VUES = {'face': 'Face', 'dos': 'Dos', 'profil_gauche': 'Profil gauche', 'profil_droit': 'Profil droit'}
METHODES = ('fond', 'toile')
DECORS = ('studio', 'ambiance')
RUBRIQUES = {
    'visage': 'Face', 'yeux': 'Eyes', 'cheveux': 'Hair', 'peau': 'Skin', 'silhouette': 'Body',
    'expression': 'Expression', 'tenue': 'Outfit', 'signe': 'Distinctive detail',
    'ambiance': 'Setting and light', 'personnalite': 'Presence',
}
PORTRAIT = ('visage', 'yeux', 'cheveux', 'peau', 'expression', 'tenue', 'signe', 'ambiance',
            'personnalite')
DETAILS_VUES = {
    'face': ('visage', 'yeux', 'cheveux', 'peau', 'silhouette', 'expression', 'tenue', 'signe',
             'personnalite'),
    'dos': ('cheveux', 'peau', 'silhouette', 'tenue'),
    'profil_gauche': ('visage', 'cheveux', 'peau', 'silhouette', 'expression', 'tenue', 'signe'),
    'profil_droit': ('visage', 'cheveux', 'peau', 'silhouette', 'expression', 'tenue', 'signe'),
}
ANGLES = {
    'dos': 'Back view: she is turned 180 degrees and seen from directly behind. We see the back of '
           'her head, her back and her heels. Her face is not visible.',
    'profil_gauche': 'Strict left side profile: she is turned 90 degrees and faces the left edge of '
                     'the picture, so that only the left side of her face and body is visible.',
    'profil_droit': 'Strict right side profile: she is turned 90 degrees and faces the right edge of '
                    'the picture, so that only the right side of her face and body is visible.',
}
RENDU = 'photorealistic photograph, natural skin texture, sharp focus, high detail'
AGE = 'about 30 years old'
EXTERNE = 'externe'
STUDIO = 'Plain light grey seamless studio background, soft even lighting.'


def fragments(donnees):
    resultat = {}
    for question in actives(donnees):
        reponse = donnees['reponses'].get(question['id'])
        if not reponse or reponse.get('passee'):
            continue
        choix = choix_retenu(question, reponse)
        if choix:
            texte = choix['prompt']
        else:
            libre = reponse.get('anglais') or reponse.get('libre')
            texte = question['libre'].format(libre) if libre and question.get('libre') else ''
        if texte:
            resultat.setdefault(question['rubrique'], []).append(texte)
    return resultat


def en_maillot(donnees):
    reponse = donnees['reponses'].get('tenue_style', {})
    libre = f'{reponse.get("libre", "")} {reponse.get("anglais", "")}'.casefold()
    return reponse.get('choix') == 'maillot' or any(
        mot in libre for mot in ('maillot', 'bikini', 'swim'))


def sujet(parties):
    age = ', '.join(parties.get('age', [AGE]))
    return f'a single fictional adult woman, {age}, original character'


def rendu(parties):
    return ', '.join(parties.get('style', [RENDU]))


def details(parties, rubriques):
    phrases = []
    for rubrique in rubriques:
        valeurs = parties.get(rubrique)
        if rubrique == 'tenue' and not valeurs:
            valeurs = ['simple modest casual clothes']
        if valeurs:
            phrases.append(f'{RUBRIQUES[rubrique]}: {", ".join(valeurs)}.')
    return ' '.join(phrases)


def garde(donnees):
    tenue = ('She is an adult wearing the described opaque swimsuit, natural upright relaxed pose, '
             'tasteful neutral catalogue presentation.' if en_maillot(donnees)
             else 'She is an adult, fully clothed.')
    return f'{tenue} Exactly one person, no text, no watermark.'


def borner(prompt):
    if len(prompt) > LIMITE_PROMPT:
        raise ErreurAvatar('Le prompt dépasse 4000 caractères : raccourcissez des réponses libres.')
    return prompt


def prompt_esquisse(donnees):
    parties = fragments(donnees)
    return borner(
        f'{rendu(parties)}. Head-and-shoulders portrait of {sujet(parties)}, looking at the camera. '
        f'{details(parties, PORTRAIT)} {garde(donnees)}')


def prompt_vue(donnees, vue, *, methode='fond', decor='studio'):
    parties = fragments(donnees)
    fond = STUDIO
    if decor == 'ambiance' and parties.get('ambiance'):
        fond = f'Background and light: {", ".join(parties["ambiance"])}.'
    cadre = ('Full body entirely visible from the top of the head to the feet, centered, with a small '
             'margin above and below.')
    if vue == 'face':
        base = ('<image1> is an empty studio backdrop that sets the framing. Create on it a full-body '
                'picture of the woman shown in <image2>.' if methode == 'fond' else
                '<image1> shows a small portrait of a woman placed on a tall backdrop. Replace the whole '
                'picture with a full-body picture of this same woman.')
        action = (f'{base} Keep exactly the same face, hairstyle, hair color and skin. Front view: '
                  'standing straight, facing the camera, arms relaxed at her sides.')
    else:
        reference = ' <image2> is a close-up of her face.' if vue != 'dos' else ''
        action = (f'<image1> is the full-body front view of a fictional adult woman.{reference} Show this '
                  f'exact same woman from another angle. {ANGLES[vue]} Standing straight, arms relaxed. '
                  'Keep identical outfit, colors, footwear, accessories, hairstyle, hair length and '
                  'color, skin tone, body proportions, scale and position in the frame, background and '
                  'lighting.')
    return borner(f'{action} {cadre} {rendu(parties)}. Subject: {sujet(parties)}. '
                  f'{details(parties, DETAILS_VUES[vue])} {fond} {garde(donnees)}')


def prompt_retouche(donnees, consigne):
    parties = fragments(donnees)
    return borner(
        f'Edit <image1>. Requested change: {consigne}. Keep everything else identical: the same woman, '
        f'same face, same pose, same viewing angle, same framing, same background. '
        f'Subject: {sujet(parties)}. {garde(donnees)}')


def esquisse_a_jour(donnees, fiche):
    return fiche['base'] in (EXTERNE, empreinte(prompt_esquisse(donnees)))


def esquisse_choisie(generation):
    return next((e for e in generation['esquisses']
                 if e['id'] == generation['choix'] and e.get('sha256')), None)


def base_vue(donnees, generation, vue, *, methode='fond', decor='studio'):
    """Empreinte des entrées d'une vue, ou None si ses sources manquent."""
    esquisse = esquisse_choisie(generation)
    if esquisse is None:
        return None
    if vue == 'face':
        return empreinte([prompt_vue(donnees, vue, methode=methode, decor=decor), esquisse['sha256']])
    face = generation['vues'].get('face')
    if face is None or etat_vue(donnees, generation, 'face') != 'prete':
        return None
    sources = [face['sha256']] if vue == 'dos' else [face['sha256'], esquisse['sha256']]
    return empreinte([prompt_vue(donnees, vue, decor=face['decor']), *sources])


def etat_vue(donnees, generation, vue):
    fiche = generation['vues'].get(vue)
    if fiche is None:
        return 'absente'
    base = base_vue(donnees, generation, vue, methode=fiche['methode'], decor=fiche['decor'])
    return 'prete' if base == fiche['base'] else 'a_refaire'
