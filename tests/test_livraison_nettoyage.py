from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

import pytest

from test_demandes import creer_service, terminer
from vertia.demandes.livraison import Livraison


async def produire(params, travail):
    fichiers = [travail / 'premier.txt', travail / 'second.txt']
    for fichier in fichiers:
        fichier.write_text(fichier.stem, encoding='utf-8')
    return fichiers


@pytest.mark.asyncio
@pytest.mark.parametrize('autre_essai', [False, True])
async def test_nettoyage_apres_enregistrement(tmp_path, monkeypatch, autre_essai):
    service, jobs, _ = creer_service(tmp_path)
    outil, _ = service.outils['test.echo']
    outil.executer = produire
    nettoyer = service.livraison.nettoyer
    appels = []

    def nettoyer_apres_livraison(travail):
        demande = service.get(travail.parent.name)
        assert demande['etat'] == demande['essais'][0]['etat'] == 'livre'
        assert [Path(p).read_text(encoding='utf-8') for p in demande['chemins']] == ['premier', 'second']
        metadata = Path(demande['chemins'][0]).with_name('essai_1.json')
        assert json.loads(metadata.read_text(encoding='utf-8'))['chemins'] == demande['chemins']
        assert (travail / 'premier.txt').is_file()
        appels.append(travail)
        nettoyer(travail)

    monkeypatch.setattr(service.livraison, 'nettoyer', nettoyer_apres_livraison)
    demande_id = service.creer('vertia', 'test.echo', {'texte': 'oui'})
    racine = service.livraison.outbox / '.travail'
    travail = racine / demande_id / '1'
    dossiers_conserves = [racine / 'autre_demande' / '1']
    if autre_essai:
        dossiers_conserves.append(travail.with_name('2'))
    for dossier in dossiers_conserves:
        dossier.mkdir(parents=True)
        (dossier / 'temoin.txt').write_text('a garder', encoding='utf-8')

    await terminer(service, jobs)
    assert appels == [travail]
    assert not travail.exists()
    assert travail.parent.exists() == autre_essai
    for dossier in dossiers_conserves:
        assert (dossier / 'temoin.txt').read_text(encoding='utf-8') == 'a garder'
    await jobs.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('panne', ['copie', 'copie_absente', 'copie_courte', 'metadata', 'essai', 'journal'])
async def test_echec_de_livraison_conserve_toutes_les_sources(tmp_path, monkeypatch, panne):
    service, jobs, _ = creer_service(tmp_path)
    outil, _ = service.outils['test.echo']
    outil.executer = produire
    copier, ecrire = shutil.copyfile, Path.write_text
    enregistrer, journal = service.repository.essai, service.livraison.journal

    def copier_avec_panne(source, cible):
        if source.name == 'second.txt':
            if panne == 'copie':
                raise OSError('Copie refusée.')
            if panne == 'copie_absente':
                return cible
            if panne == 'copie_courte':
                cible.write_bytes(b'x')
                return cible
        return copier(source, cible)

    def ecrire_avec_panne(fichier, *args, **kwargs):
        if panne == 'metadata' and fichier.name == 'essai_1.json':
            raise OSError('Écriture des métadonnées refusée.')
        return ecrire(fichier, *args, **kwargs)

    def enregistrer_avec_panne(*args, **kwargs):
        if panne == 'essai' and kwargs.get('etat') == 'livre':
            raise OSError('Enregistrement de l’essai refusé.')
        return enregistrer(*args, **kwargs)

    def journal_avec_panne(demande_id, evenement, **details):
        if panne == 'journal' and evenement == 'livre':
            raise OSError('Écriture de la livraison dans le journal refusée.')
        return journal(demande_id, evenement, **details)

    monkeypatch.setattr(shutil, 'copyfile', copier_avec_panne)
    monkeypatch.setattr(Path, 'write_text', ecrire_avec_panne)
    monkeypatch.setattr(service.repository, 'essai', enregistrer_avec_panne)
    monkeypatch.setattr(service.livraison, 'journal', journal_avec_panne)
    demande_id = service.creer('vertia', 'test.echo', {'texte': 'oui'})
    await terminer(service, jobs)

    demande = service.get(demande_id)
    assert demande['etat'] == demande['essais'][0]['etat'] == 'echec'
    travail = service.livraison.outbox / '.travail' / demande_id / '1'
    assert [(travail / f'{nom}.txt').read_text(encoding='utf-8')
            for nom in ('premier', 'second')] == ['premier', 'second']
    await jobs.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('arreter', ['annuler', 'interrompre'])
async def test_travail_conserve_si_generation_arretee(tmp_path, arreter):
    service, jobs, _ = creer_service(tmp_path)
    outil, _ = service.outils['test.echo']
    fichiers_produits = asyncio.Event()

    async def executer(params, travail):
        await produire(params, travail)
        fichiers_produits.set()
        await asyncio.Future()

    outil.executer = executer
    demande_id = service.creer('vertia', 'test.echo', {'texte': 'oui'})
    await asyncio.wait_for(fichiers_produits.wait(), 3)
    if arreter == 'annuler':
        await service.annuler(demande_id)
    await jobs.close()
    await terminer(service, jobs)
    travail = service.livraison.outbox / '.travail' / demande_id / '1'
    assert (travail / 'premier.txt').read_text(encoding='utf-8') == 'premier'
    assert (travail / 'second.txt').read_text(encoding='utf-8') == 'second'


def creer_lien(lien, cible):
    if os.name == 'nt':
        from _winapi import CreateJunction

        CreateJunction(str(cible), str(lien))
    else:
        lien.symlink_to(cible, target_is_directory=True)


@pytest.mark.parametrize('niveau', ['outbox', 'racine', 'demande', 'essai', 'contenu'])
def test_nettoyage_refuse_un_lien(tmp_path, caplog, niveau):
    outbox = tmp_path / 'outbox'
    travail = outbox / '.travail' / 'demande' / '1'
    liens = dict(outbox=outbox, racine=outbox / '.travail', demande=travail.parent,
                 essai=travail, contenu=travail / 'sous_dossier')
    lien = liens[niveau]
    cible = tmp_path / 'externe'
    temoin = cible / liens['contenu'].relative_to(lien) / 'temoin.txt'
    temoin.parent.mkdir(parents=True)
    temoin.write_text('a garder', encoding='utf-8')
    lien.parent.mkdir(parents=True, exist_ok=True)
    creer_lien(lien, cible)

    Livraison(outbox).nettoyer(travail)

    assert lien.exists()
    assert temoin.read_text(encoding='utf-8') == 'a garder'
    assert 'Nettoyage du dossier de travail après livraison impossible' in caplog.text


def test_nettoyage_refuse_un_dossier_hors_racine(tmp_path, caplog):
    travail = tmp_path / 'externe' / 'demande' / '1'
    travail.mkdir(parents=True)
    temoin = travail / 'temoin.txt'
    temoin.write_text('a garder', encoding='utf-8')

    Livraison(tmp_path / 'outbox').nettoyer(travail)

    assert temoin.read_text(encoding='utf-8') == 'a garder'
    assert 'Dossier d’essai hors de la racine de travail' in caplog.text


@pytest.mark.asyncio
async def test_echec_de_nettoyage_ne_change_pas_la_livraison(tmp_path, monkeypatch, caplog):
    service, jobs, _ = creer_service(tmp_path)

    def refuser_suppression(travail):
        raise PermissionError('Suppression refusée.')

    monkeypatch.setattr(shutil, 'rmtree', refuser_suppression)
    demande_id = service.creer('vertia', 'test.echo', {'texte': 'oui'})
    await terminer(service, jobs)

    demande = service.get(demande_id)
    assert demande['etat'] == demande['essais'][0]['etat'] == 'livre'
    assert Path(demande['chemins'][0]).read_text(encoding='utf-8') == 'oui'
    travail = service.livraison.outbox / '.travail' / demande_id / '1'
    assert (travail / 'echo.txt').read_text(encoding='utf-8') == 'oui'
    assert 'Nettoyage du dossier de travail après livraison impossible' in caplog.text
    journal = service.livraison.outbox / 'journal.jsonl'
    dernier = json.loads(journal.read_text(encoding='utf-8').splitlines()[-1])
    assert (dernier['evenement'], dernier['id'], dernier['numero']) == ('nettoyage_echec', demande_id, 1)
    await jobs.close()
