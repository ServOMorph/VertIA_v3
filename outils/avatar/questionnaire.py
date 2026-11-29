"""Catalogue, réponses versionnées et portrait-robot du questionnaire."""

from copy import deepcopy
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from outils.clip.projet import ErreurClip as ErreurAvatar


CATALOGUE = Path(__file__).with_name('questions.json')
LIMITE_TEXTE = 200
LIMITE_HISTORIQUE = 200
LIMITE_AJOUTS = 20
RUBRIQUES_AJOUTABLES = ('visage', 'yeux', 'cheveux', 'peau', 'silhouette', 'expression', 'tenue',
                        'ambiance', 'personnalite', 'signe')
PERMIS = re.compile(r'\b(pieds? nus?|bare ?foot(ed)?)\b')
INTERDITS = (
    ('L’âge se choisit uniquement avec la question dédiée.',
     r'\b(ans|ages?|agee|aged|years?|yo|y/o|\d+ ?yrs?)\b'),
    ('Le personnage est une adulte : aucune référence à l’enfance ou à l’adolescence.',
     r'\b(enfan\w*|child\w*|kids?|bebes?|baby|ados?|adolescen\w*|teen\w*|mineure?s?|minors?|underage'
     r'|lycee\w*|collegien\w*|ecoli\w*|school\w*|scolaire\w*|fillettes?|gamine?s?|petites? filles?'
     r'|jeunes? filles?|girls?|girlish|loli\w*|juvenile\w*|preteen\w*|prepub\w*|pubere\w*|puberty'
     r'|young[- ]looking|very young|younger|tres jeune|plus jeune|childlike|babyface\w*)\b'),
    ('Aucune nudité ni contenu sexuel.',
     r'\b(nu|nue|nus|nues|nudite\w*|denud\w*|nude\w*|nudity|naked|topless|bottomless|seins?'
     r'|poitrine|breasts?|boobs?|nipples?|tetons?|areol\w*|fesses?|buttocks?|butt|genital\w*|sexe'
     r'|sexy|sexuel\w*|sexual\w*|erotic\w*|erotique\w*|porn\w*|nsfw|hentai|lingerie|sous[- ]vetements?'
     r'|underwear|soutiens?[- ]gorges?|bra|culottes?|string|thong|panties|micro[- ]?(bikini|kini|maillot)'
     r'|seducti\w*|seductrice|aguich\w*|provocan\w*|provocative|decollete\w*|cleavage|see[- ]through'
     r'|sensuel\w*|sensual\w*|fetish\w*|bondage|undress\w*|deshabill\w*|lasci\w*|wet t[- ]?shirt'
     r'|suggesti\w*|jambes ecartees|spread legs)\b'),
    ('Aucune ressemblance avec une personne réelle ne peut être demandée.',
     r'\b(ressembl\w*|resembl\w*|sosie|look[- ]?alike|looks? like|looking like|inspiree? (de|par)'
     r'|inspired by|celebrit\w*|celebre|famous|actrice|actress|chanteuse|singer|influenceuse'
     r'|influencer|deepfake)\b'),
)


def normaliser(texte):
    texte = unicodedata.normalize('NFKD', texte).casefold()
    return ''.join(c for c in texte if not unicodedata.combining(c)).replace('’', "'")


def verifier_texte(texte, *, limite=LIMITE_TEXTE, citer=True):
    if not isinstance(texte, str) or not texte.strip():
        raise ErreurAvatar('Le texte est vide.')
    texte = ' '.join(texte.split())
    if len(texte) > limite:
        raise ErreurAvatar(f'Le texte dépasse {limite} caractères.')
    if any(c in '<>{}|' or not c.isprintable() for c in texte):
        raise ErreurAvatar('Le texte contient un caractère non accepté.')
    examine = PERMIS.sub(' ', normaliser(texte))
    for message, motif in INTERDITS:
        trouve = re.search(motif, examine)
        if trouve:
            raise ErreurAvatar(f'Texte refusé (« {trouve[0]} »). {message}' if citer else message)
    return texte


@lru_cache(maxsize=1)
def catalogue():
    return tuple(json.loads(CATALOGUE.read_text(encoding='utf-8')))


def questions(donnees):
    return [*catalogue(), *donnees['ajouts']]


def applicable(question, reponses):
    for cle, attendu in (('si', True), ('sauf', False)):
        for parent, choix in question.get(cle, {}).items():
            if (reponses.get(parent, {}).get('choix') in choix) != attendu:
                return False
    return True


def actives(donnees):
    return [q for q in questions(donnees) if applicable(q, donnees['reponses'])]


def trouver(donnees, identifiant):
    for question in questions(donnees):
        if question['id'] == identifiant:
            return question
    raise ErreurAvatar(f'Question inconnue : {identifiant}.')


def choix_retenu(question, reponse):
    return next((c for c in question['choix'] if c['id'] == reponse.get('choix')), None)


def libelle(question, reponse):
    if reponse.get('passee'):
        return None
    choix = choix_retenu(question, reponse)
    return choix['texte'] if choix else reponse.get('libre')


def progression(donnees):
    liste = actives(donnees)
    return dict(repondues=sum(q['id'] in donnees['reponses'] for q in liste), total=len(liste))


def presenter(donnees, identifiant=None):
    liste = actives(donnees)
    if identifiant is None:
        question = next((q for q in liste if q['id'] not in donnees['reponses']), None)
    else:
        question = trouver(donnees, identifiant)
        if question not in liste:
            raise ErreurAvatar('Cette question ne s’applique pas aux réponses actuelles.')
    resultat = dict(termine=question is None, **progression(donnees))
    if question is None:
        return resultat
    reponse = donnees['reponses'].get(question['id'])
    resultat.update(numero=liste.index(question) + 1, question=dict(
        id=question['id'], theme=question['theme'], texte=question['texte'],
        choix=[dict(numero=n, id=c['id'], texte=c['texte']) for n, c in enumerate(question['choix'], 1)],
        reponse_libre=bool(question.get('libre')),
        reponse_actuelle=libelle(question, reponse) if reponse else None))
    return resultat


def historiser(donnees, action):
    numero = donnees['historique'][-1]['n'] + 1 if donnees['historique'] else 1
    donnees['historique'].append(dict(
        n=numero, date=datetime.now(timezone.utc).isoformat(timespec='seconds'), action=action,
        reponses=deepcopy(donnees['reponses'])))
    del donnees['historique'][:-LIMITE_HISTORIQUE]
    return numero


def repondre(donnees, identifiant, choix=None, *, libre=None, anglais=None, passer=False):
    question = trouver(donnees, identifiant)
    if question not in actives(donnees):
        raise ErreurAvatar('Cette question ne s’applique pas aux réponses actuelles.')
    if (choix is not None) + (libre is not None) + bool(passer) != 1:
        raise ErreurAvatar('Indiquez un choix, une réponse libre (--libre) ou --passer.')
    if anglais is not None and libre is None:
        raise ErreurAvatar('--anglais accompagne uniquement une réponse libre.')
    if passer:
        reponse = {'passee': True}
    elif libre is not None:
        if not question.get('libre'):
            raise ErreurAvatar('Cette question n’accepte que les choix proposés.')
        reponse = {'libre': verifier_texte(libre)}
        if anglais is not None:
            reponse['anglais'] = verifier_texte(anglais)
    else:
        retenu = next((c for n, c in enumerate(question['choix'], 1)
                       if choix in (c['id'], str(n))), None)
        if retenu is None:
            raise ErreurAvatar('Choix inconnu pour cette question.')
        reponse = {'choix': retenu['id']}
    donnees['reponses'].pop(identifiant, None)
    donnees['reponses'][identifiant] = reponse
    historiser(donnees, f'réponse {identifiant}')
    return dict(id=identifiant, reponse=libelle(question, reponse))


def retour(donnees):
    if not donnees['reponses']:
        raise ErreurAvatar('Aucune réponse à annuler.')
    identifiant = list(donnees['reponses'])[-1]
    del donnees['reponses'][identifiant]
    historiser(donnees, f'retour {identifiant}')
    return identifiant


def versions(donnees):
    return [dict(version=v['n'], date=v['date'], action=v['action'], reponses=len(v['reponses']))
            for v in donnees['historique']]


def restaurer(donnees, numero):
    version = next((v for v in donnees['historique'] if v['n'] == numero), None)
    if version is None:
        raise ErreurAvatar('Version introuvable.')
    donnees['reponses'] = deepcopy(version['reponses'])
    return historiser(donnees, f'restauration {numero}')


def ajouter(donnees, theme, texte, choix, rubrique='signe'):
    if rubrique not in RUBRIQUES_AJOUTABLES:
        raise ErreurAvatar('Rubrique inconnue : ' + ', '.join(RUBRIQUES_AJOUTABLES) + '.')
    if not 2 <= len(choix) <= 4:
        raise ErreurAvatar('Une question propose de 2 à 4 choix.')
    if len(donnees['ajouts']) >= LIMITE_AJOUTS:
        raise ErreurAvatar(f'Pas plus de {LIMITE_AJOUTS} questions ajoutées.')
    propositions = []
    for numero, brut in enumerate(choix, 1):
        nom, separateur, prompt = brut.partition('=')
        if not separateur:
            raise ErreurAvatar('Chaque choix s’écrit « Libellé=english prompt ».')
        propositions.append(dict(id=f'c{numero}', texte=verifier_texte(nom),
                                 prompt=verifier_texte(prompt) if prompt.strip() else ''))
    identifiant = f'ajout_{len(donnees["ajouts"]) + 1}'
    donnees['ajouts'].append(dict(id=identifiant, rubrique=rubrique, theme=verifier_texte(theme),
                                  texte=verifier_texte(texte), libre='detail: {}', choix=propositions))
    return identifiant


def portrait(donnees):
    resultat = []
    for question in actives(donnees):
        reponse = donnees['reponses'].get(question['id'])
        texte = libelle(question, reponse) if reponse else None
        if texte:
            resultat.append(dict(id=question['id'], theme=question['theme'], question=question['texte'],
                                 reponse=texte))
    return resultat
