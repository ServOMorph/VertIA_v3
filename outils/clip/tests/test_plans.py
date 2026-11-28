from copy import deepcopy
import math

import pytest

from outils.clip.plans import proposer_decoupage, valider_decoupage
from outils.clip.projet import ErreurClip


def bornes(document):
    return [p['fin'] for p in document['plans']]


def test_120_bpm_rupture_prioritaire():
    analyse = dict(
        duree_s=12, temps=[dict(t=i / 2, force=0.5) for i in range(24)],
        sections=[dict(debut=0), dict(debut=3.5), dict(debut=8)],
        evenements=[dict(t=3.5, type='chute', force=0.7), dict(t=8, type='montee', force=0.8)],
    )
    resultat = proposer_decoupage(analyse)
    assert bornes(resultat) == [3.5, 8.0, 12]
    assert [plan['transition']['type'] for plan in resultat['plans'][:-1]] == ['glissement', 'zoom']
    assert not any(p['hors_temps'] for p in resultat['plans'])
    assert proposer_decoupage(analyse) == resultat


def test_repli_attaques_puis_coupe_reguliere():
    analyse = dict(duree_s=12, temps=[], attaques=[dict(t=4.01, force=0.9)],
                   sections=[dict(debut=7.999)], evenements=[])
    document = proposer_decoupage(analyse)
    assert bornes(document) == [4.0, 8.0, 12]
    assert not any(p['hors_temps'] for p in document['plans'])
    analyse['sections'] = []
    document = proposer_decoupage(analyse)
    assert bornes(document) == [4.0, 8.0, 12]
    assert [p['hors_temps'] for p in document['plans']] == [False, True, False]
    assert bornes(proposer_decoupage(dict(duree_s=12))) == [4.0, 8.0, 12]


@pytest.mark.parametrize(('duree', 'nombre'), [
    (1.5, 1), (2.21, 1), (5, 1), (5.0000000005, 2), (5.017, 2), (9.03, 6),
    (15, 3), (17.001, 4), (48.9, 14), (60, 40),
])
def test_contraintes_synthetiques(duree, nombre):
    analyse = dict(duree_s=duree, temps=[dict(t=i * 0.67, force=(i % 4) / 4)
                                        for i in range(math.floor(duree / 0.67))],
                   energie=dict(pas_s=0.1, valeurs=[0.1] * math.ceil(duree * 10)))
    document = proposer_decoupage(analyse, nombre)
    plans = document['plans']
    assert len(plans) == nombre
    assert plans[0]['debut'] == 0 and plans[-1]['fin'] == duree
    transitions = [document['entree'], *(p['transition'] for p in plans[:-1]), document['sortie']]
    for i, (plan, entree, sortie) in enumerate(zip(plans, transitions, transitions[1:])):
        longueur = plan['fin'] - plan['debut']
        assert 1.5 <= longueur <= 5
        assert plan['debut'] * 32 == round(plan['debut'] * 32)
        if i:
            assert plan['debut'] == plans[i - 1]['fin']
        voisines = sum(tr['duree_s'] for tr in (entree, sortie) if tr['type'] != 'fondu_noir')
        requis = math.ceil((longueur + voisines / 2) * 16 - 1e-10) + 1
        assert requis <= plan['images'] <= 81 and plan['images'] % 4 == 1
    assert 'transition' not in plans[-1]


def test_priorites_energie():
    analyse = dict(duree_s=16, temps=[dict(t=t, force=1) for t in (4, 8, 12)],
                   evenements=[dict(t=4.25, type='montee', force=0.5)],
                   energie=dict(pas_s=0.1, valeurs=[0.8] * 80 + [0.4] * 80))
    document = proposer_decoupage(analyse, 4)
    assert [p['transition']['type'] for p in document['plans'][:-1]] == ['eclair', 'fondu', 'coupe']


def test_validation_normalise_les_bornes_et_recalcule_images():
    analyse = dict(duree_s=9.5, temps=[dict(t=4.5, force=1)])
    document = proposer_decoupage(analyse)
    document['plans'][0]['transition'] = dict(type='zoom', duree_s=0.75)
    document['plans'][0]['images'] = 4
    document['plans'][0]['effets'] = [dict(nom='grain_fin', intensite=0.5)]
    document['plans'][1]['debut'] += 0.025
    document['plans'][1]['fin'] += 0.025
    selection = valider_decoupage(document, analyse)
    assert bornes(selection) == [4.5, 9.5]
    assert selection['plans'][1]['debut'] == 4.5
    assert selection['plans'][0]['transition']['type'] == 'coupe'
    assert selection['plans'][1]['images'] == 81
    assert selection['plans'][0]['effets'] == document['plans'][0]['effets']


@pytest.mark.parametrize(('champ', 'valeur'), [
    ('n', True), ('debut', 0.04), ('fin', 5.5), ('description', ' '),
    ('transition', dict(type='coupe', duree_s=0.25)), ('transition', dict(type='zoom', duree_s=1.01)),
    ('effets', [dict(nom='Grain', intensite=0.5)]), ('effets', [dict(nom='grain', intensite=float('nan'))]),
])
def test_validation_refuse_plan_invalide(champ, valeur):
    analyse = dict(duree_s=8)
    document = deepcopy(proposer_decoupage(analyse))
    document['plans'][0][champ] = valeur
    with pytest.raises(ErreurClip):
        valider_decoupage(document, analyse)


@pytest.mark.parametrize(('duree', 'nombre'), [(1.49, None), (8, 1), (8, 6)])
def test_decoupage_impossible(duree, nombre):
    with pytest.raises(ErreurClip):
        proposer_decoupage(dict(duree_s=duree), nombre)
