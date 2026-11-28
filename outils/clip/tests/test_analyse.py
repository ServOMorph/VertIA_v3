import math

import numpy as np
import pytest
import soundfile as sf

from outils.clip.analyse import analyser_audio, graphique


SR = 16000


def analyser(espace, y, sr=SR):
    chemin = espace / 'signal.wav'
    sf.write(chemin, y, sr)
    return analyser_audio(chemin)


@pytest.mark.parametrize('premier', [0, 0.25])
def test_clics_120_bpm(espace, premier):
    clics = np.arange(premier, 12, 0.5)
    signal = np.zeros(12 * SR)
    clic = np.hanning(80)
    for temps in clics:
        debut = round(temps * SR)
        signal[debut:debut + len(clic)] = clic
    resultat = analyser(espace, signal)
    assert resultat['methode'] == 'temps'
    assert resultat['tempo_bpm'] == pytest.approx(120, abs=3)
    assert [point['t'] for point in resultat['temps']] == pytest.approx(clics.tolist(), abs=0.06)
    assert resultat == analyser_audio(espace / 'signal.wav')
    assert graphique(resultat).size == (1600, 500)


def test_ruptures_energie(espace):
    temps = np.arange(16 * SR) / SR
    amplitude = np.where((temps >= 5) & (temps < 11), 0.7, 0.07)
    resultat = analyser(espace, amplitude * np.sin(2 * np.pi * 440 * temps))
    sections = resultat['sections']
    assert [section['debut'] for section in sections] == pytest.approx([0, 5, 11], abs=0.5)
    assert [section['fin'] for section in sections] == [sections[1]['debut'], sections[2]['debut'], 16]
    assert sections[1]['energie'] > sections[0]['energie']
    evenements = resultat['evenements']
    assert [evenement['type'] for evenement in evenements] == ['montee', 'chute']
    assert [evenement['t'] for evenement in evenements] == pytest.approx([5, 11], abs=0.5)


def test_rupture_timbre_sans_variation_energie(espace):
    temps = np.arange(10 * SR) / SR
    frequence = np.where(temps < 5, 220, 1200)
    resultat = analyser(espace, 0.3 * np.sin(2 * np.pi * frequence * temps))
    assert [section['debut'] for section in resultat['sections']] == pytest.approx([0, 5], abs=0.5)
    assert resultat['evenements'] == []


def test_repli_sur_attaques_irregulieres(espace):
    signal = np.zeros(8 * SR)
    clics = [0.3, 0.6, 1.8, 3.5, 4.1, 6.2]
    for temps in clics:
        debut = round(temps * SR)
        signal[debut:debut + 80] = np.hanning(80)
    resultat = analyser(espace, signal)
    assert resultat['methode'] == 'attaques'
    assert [point['t'] for point in resultat['temps']] == pytest.approx(clics, abs=0.06)


@pytest.mark.parametrize('signal', [np.zeros(3 * SR), np.hanning(SR), np.zeros(1)])
def test_silence_et_sons_courts(espace, signal):
    resultat = analyser(espace, signal)
    assert resultat['duree_s'] == len(signal) / SR
    assert resultat['methode'] == 'attaques'
    assert len(resultat['sections']) == 1
    assert resultat['sections'][0]['fin'] == resultat['duree_s']
    energie = resultat['energie']
    assert energie['pas_s'] == 0.1
    assert len(energie['valeurs']) == math.ceil(resultat['duree_s'] / 0.1)
    assert all(0 <= valeur <= 1 for valeur in energie['valeurs'])


def test_couverture_energie_avec_frequence_non_divisible(espace):
    resultat = analyser(espace, np.zeros(11038), sr=11039)
    assert resultat['duree_s'] == 11038 / 11039
    assert len(resultat['energie']['valeurs']) == 10
