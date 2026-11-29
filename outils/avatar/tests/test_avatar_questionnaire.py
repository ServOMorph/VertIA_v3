import json
import re

import pytest

from outils.avatar import composition, questionnaire
from outils.avatar.projet import lire_reponses
from outils.avatar.questionnaire import ErreurAvatar, catalogue


def vide():
    return dict(version=1, nom='essai', graine=7, reponses={}, ajouts=[], historique=[])


def derouler(donnees, imposes=None):
    posees = []
    while not (etat := questionnaire.presenter(donnees))['termine']:
        identifiant = etat['question']['id']
        posees.append(identifiant)
        questionnaire.repondre(donnees, identifiant, (imposes or {}).get(identifiant, '1'))
    return posees


def test_catalogue_coherent():
    identifiants = [q['id'] for q in catalogue()]
    assert len(set(identifiants)) == len(identifiants)
    assert identifiants[:2] == ['style', 'age']
    for rang, question in enumerate(catalogue()):
        assert 2 <= len(question['choix']) <= 4
        assert len({c['id'] for c in question['choix']}) == len(question['choix'])
        assert not any(c['id'].isdigit() for c in question['choix'])
        assert all(len(c['texte']) <= 20 for c in question['choix']), question['id']
        assert question['rubrique'] in (*composition.RUBRIQUES, 'style', 'age')
        for parent, choix in {**question.get('si', {}), **question.get('sauf', {})}.items():
            assert parent in identifiants[:rang]
            attendus = {c['id'] for c in catalogue()[identifiants.index(parent)]['choix']}
            assert set(choix) <= attendus


def test_age_toujours_adulte():
    age = next(q for q in catalogue() if q['id'] == 'age')
    assert not age['libre']
    for choix in age['choix']:
        assert all(int(n) >= 25 for n in re.findall(r'\d+', choix['texte'] + ' ' + choix['prompt']))
    with pytest.raises(ErreurAvatar):
        questionnaire.repondre(vide(), 'age', libre='plus vieille')


@pytest.mark.parametrize('tenue', ['1', '2', '3', '4'])
def test_parcours_borne_et_prompts_surs(tenue):
    for longueur in ('1', '3'):
        donnees = vide()
        posees = derouler(donnees, {'tenue_style': tenue, 'cheveux_longueur': longueur})
        assert len(posees) <= 30
        assert ('coupe_courte' in posees) == (longueur == '1')
        assert ('coiffure' in posees) == (longueur != '1')
        assert ('maillot_coupe' in posees) == (tenue == '4')
        assert ('chaussures' in posees) == (tenue != '4')
        prompts = [composition.prompt_esquisse(donnees),
                   *(composition.prompt_vue(donnees, vue) for vue in composition.VUES)]
        for prompt in prompts:
            assert 'adult woman' in prompt and 'She is an adult' in prompt
            assert ('swimsuit' in prompt) == (tenue == '4')
            assert ('fully clothed' in prompt) == (tenue != '4')
            assert len(prompt) <= 4000


def test_prompt_sans_reponse_et_vue_de_dos():
    donnees = vide()
    assert 'about 30 years old' in composition.prompt_esquisse(donnees)
    assert 'fully clothed' in composition.prompt_esquisse(donnees)
    derouler(donnees)
    assert 'Eyes:' in composition.prompt_vue(donnees, 'face')
    dos = composition.prompt_vue(donnees, 'dos')
    assert 'Eyes:' not in dos and 'Face:' not in dos and '<image2>' not in dos
    assert '<image2>' in composition.prompt_vue(donnees, 'profil_droit')


def test_reponse_libre_traduite_passee_et_condition_perimee():
    donnees = vide()
    questionnaire.repondre(donnees, 'style', 'photo')
    questionnaire.repondre(donnees, 'yeux_couleur', libre='Gris  orage', anglais='storm grey')
    questionnaire.repondre(donnees, 'nez', passer=True)
    questionnaire.repondre(donnees, 'cheveux_longueur', 'courts')
    questionnaire.repondre(donnees, 'coupe_courte', '2')
    assert 'storm grey' in composition.prompt_esquisse(donnees)
    assert 'pixie' in composition.prompt_esquisse(donnees)
    assert {'id': 'yeux_couleur', 'theme': 'Yeux', 'question': 'Couleur des yeux ?',
            'reponse': 'Gris orage'} in questionnaire.portrait(donnees)
    assert 'nez' not in {r['id'] for r in questionnaire.portrait(donnees)}
    questionnaire.repondre(donnees, 'cheveux_longueur', 'longs')
    assert 'pixie' not in composition.prompt_esquisse(donnees)
    with pytest.raises(ErreurAvatar):
        questionnaire.repondre(donnees, 'coupe_courte', '1')


@pytest.mark.parametrize('arguments', [
    {}, {'choix': '9'}, {'choix': 'inconnu'}, {'choix': '1', 'passer': True},
    {'choix': '1', 'anglais': 'text'},
])
def test_reponses_invalides(arguments):
    donnees = vide()
    with pytest.raises(ErreurAvatar):
        questionnaire.repondre(donnees, 'style', **arguments)
    assert donnees == vide()


@pytest.mark.parametrize('texte', [
    'elle a 19 ans', 'âgée comme une étudiante', '18 years old', 'teenage look', 'une adolescente',
    'jeune fille', 'schoolgirl uniform', 'visage très jeune, tres jeune', 'nue', 'topless',
    'tenue sexy', 'lingerie fine', 'large cleavage', 'micro bikini', 'see-through dress',
    'ressemble à une actrice', 'sosie de quelqu’un', 'looks like a famous singer',
    'inspirée de une star', '<image2>', '{0}', ' ', 'x' * 201,
])
def test_texte_refuse(texte):
    with pytest.raises(ErreurAvatar):
        questionnaire.verifier_texte(texte)
    with pytest.raises(ErreurAvatar):
        questionnaire.repondre(vide(), 'signe', libre=texte)
    with pytest.raises(ErreurAvatar):
        questionnaire.repondre(vide(), 'signe', libre='Foulard', anglais=texte)


@pytest.mark.parametrize('texte', [
    'Grandes lunettes rondes', 'an elegant vintage scarf', 'Pieds nus', 'barefoot',
    'maillot de bain une pièce', 'bras croisés', 'a young woman style', 'robe des années folles',
])
def test_texte_accepte(texte):
    assert questionnaire.verifier_texte(texte)


def test_catalogue_passe_le_filtre():
    for question in catalogue():
        if question['id'] != 'age':
            for choix in question['choix']:
                questionnaire.verifier_texte(choix['texte'])
                if choix['prompt']:
                    questionnaire.verifier_texte(choix['prompt'])


def test_retour_versions_et_restauration():
    donnees = vide()
    questionnaire.repondre(donnees, 'style', '1')
    questionnaire.repondre(donnees, 'age', '2')
    questionnaire.repondre(donnees, 'style', '3')
    assert questionnaire.retour(donnees) == 'style'
    assert list(donnees['reponses']) == ['age']
    assert questionnaire.retour(donnees) == 'age'
    with pytest.raises(ErreurAvatar):
        questionnaire.retour(donnees)
    assert [v['version'] for v in questionnaire.versions(donnees)] == [1, 2, 3, 4, 5]
    questionnaire.restaurer(donnees, 2)
    assert donnees['reponses'] == {'style': {'choix': 'photo'}, 'age': {'choix': 'a35'}}
    donnees['reponses']['age']['choix'] = 'a45'
    assert donnees['historique'][-1]['reponses']['age']['choix'] == 'a35'
    with pytest.raises(ErreurAvatar):
        questionnaire.restaurer(donnees, 99)


def test_question_ajoutee():
    donnees = vide()
    derouler(donnees)
    identifiant = questionnaire.ajouter(
        donnees, 'Détail', 'Quel bijou ?', ['Montre=a slim wristwatch', 'Aucun='], 'tenue')
    suivante = questionnaire.presenter(donnees)
    assert suivante['question']['id'] == identifiant and not suivante['termine']
    questionnaire.repondre(donnees, identifiant, '1')
    assert 'wristwatch' in composition.prompt_vue(donnees, 'face')
    for choix in (['Seul=one'], ['A', 'B'], ['A=nude', 'B=ok']):
        with pytest.raises(ErreurAvatar):
            questionnaire.ajouter(donnees, 'Détail', 'Autre ?', choix)
    with pytest.raises(ErreurAvatar):
        questionnaire.ajouter(donnees, 'Détail', 'Autre ?', ['A=a', 'B=b'], 'age')
    assert len(donnees['ajouts']) == 1


def test_commandes_du_questionnaire(lancer, espace):
    premiere = json.loads(lancer('creer', 'essai', '--graine', '7').out)
    assert premiere['question']['id'] == 'style' and premiere['numero'] == 1
    resultat = json.loads(lancer('repondre', 'essai', 'style', '2').out)
    assert resultat['enregistre']['reponse'] == 'Peinture douce'
    assert resultat['suivante']['question']['id'] == 'age'
    lancer('repondre', 'essai', 'age', '--libre', 'adulte', attendu=10)
    lancer('repondre', 'essai', 'visage_forme', '--libre', 'Long', '--anglais', 'long')
    assert json.loads(lancer('retour', 'essai').out)['question']['id'] == 'visage_forme'
    assert len(json.loads(lancer('versions', 'essai').out)) == 3
    lancer('restaurer', 'essai', '2')
    resume = json.loads(lancer('resume', 'essai', '--prompts').out)
    assert [r['id'] for r in resume['portrait']] == ['style', 'visage_forme']
    assert set(resume['prompts']) == {'esquisse', *composition.VUES}
    assert json.loads(lancer('question', 'essai', '--id', 'style').out)['question']['reponse_actuelle']
    ajout = lancer('ajouter', 'essai', '--theme', 'Détail', '--texte', 'Une montre ?',
                   '--choix', 'Oui=a watch', '--choix', 'Non=')
    assert json.loads(ajout.out)['question']['id'] == 'ajout_1'
    lancer('creer', 'essai', attendu=10)
    lancer('question', 'absent', attendu=10)
    lancer('creer', '../dehors', attendu=10)
    assert not (espace / 'dehors').exists()
    assert lire_reponses('essai')['graine'] == 7
    (espace / 'avatars' / 'essai' / 'reponses.json').write_text('{', encoding='utf-8')
    lancer('question', 'essai', attendu=10)
