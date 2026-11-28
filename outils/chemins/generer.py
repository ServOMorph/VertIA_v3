import argparse
import json
import os
from datetime import datetime
from pathlib import Path

RACINE = 'D:'
COMPLET = 'servomorph'
SORTIE = Path(__file__).resolve().parents[2] / 'data' / 'chemins' / 'arbre.json'
LIMITE_FICHIERS = 100
NIVEAU_DOSSIERS = 4
NIVEAU_FICHIERS = 2
TECHNIQUES = {'.git', 'node_modules', '.venv', 'venv', '__pycache__', '.pytest_cache', 'site-packages',
              '.next', 'dist', 'build', '.cache', '.mypy_cache', '.ruff_cache', 'target', '.gradle', '.idea'}
LOCAUX = Path(__file__).resolve().parents[2] / 'data' / 'chemins' / 'fermes.txt'
COMMUNS = {f'{COMPLET}/{nom}' for nom in (
    'backups', '_sauvegardes', 'vertia_v3/data', 'vertia_v3/inbox', 'vertia_v3/outbox', 'vertia_v3/outputs')
} | {'$recycle.bin', 'system volume information', 'config.msi'}


def lire_fermes(chemin):
    try:
        lignes = chemin.read_text(encoding='utf-8').splitlines()
    except FileNotFoundError:
        raise SystemExit(f'Liste des dossiers à ne pas détailler absente : {chemin} '
                         '(un chemin relatif à D: par ligne, avec /). Rien n’est généré.') from None
    return COMMUNS | {ligne.strip().lower() for ligne in lignes if ligne.strip() and not ligne.startswith('#')}


def parcourir(racine, limite, fermes):
    lignes = [[-1, racine, 0, datetime.now().strftime('%d/%m/%Y %H:%M')]]
    pile = [(0, racine + os.sep, ())]
    while pile:
        parent, chemin, parties = pile.pop()
        try:
            with os.scandir(chemin) as entrees:
                elements = sorted(entrees, key=lambda e: e.name.lower())
        except OSError:
            lignes[parent][2] = -2
            continue
        complet = bool(parties) and parties[0] == COMPLET
        fichiers = []
        dossiers = []
        for element in elements:
            try:
                if element.is_dir(follow_symlinks=False) and not element.is_junction():
                    if element.name.lower() not in TECHNIQUES:
                        dossiers.append(element)
                elif element.is_file(follow_symlinks=False):
                    fichiers.append(element.name)
            except OSError:
                continue
        for element in dossiers:
            suite = parties + (element.name.lower(),)
            ouvert = '/'.join(suite) not in fermes and (
                suite[0] == COMPLET or len(suite) < NIVEAU_DOSSIERS)
            lignes.append([parent, element.name, 0 if ouvert else -2])
            if ouvert:
                pile.append((len(lignes) - 1, element.path, suite))
        maximum = limite if complet or len(parties) < NIVEAU_FICHIERS else 0
        for nom in fichiers[:maximum]:
            lignes.append([parent, nom, -1])
        if len(fichiers) > maximum:
            lignes[parent][2] = len(fichiers) - maximum
    return lignes


def main():
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument('--racine', default=RACINE)
    analyseur.add_argument('--sortie', type=Path, default=SORTIE)
    analyseur.add_argument('--limite', type=int, default=LIMITE_FICHIERS)
    options = analyseur.parse_args()
    lignes = parcourir(options.racine, options.limite, lire_fermes(LOCAUX))
    options.sortie.parent.mkdir(parents=True, exist_ok=True)
    corps = ',\n'.join(json.dumps(ligne, ensure_ascii=False, separators=(',', ':')) for ligne in lignes)
    options.sortie.write_text(f'[\n{corps}\n]\n', encoding='utf-8', errors='replace')
    fichiers = sum(1 for ligne in lignes if ligne[2] == -1)
    print(f'dossiers={len(lignes) - 1 - fichiers} fichiers={fichiers} '
          f'octets={options.sortie.stat().st_size} sortie={options.sortie}')


if __name__ == '__main__':
    main()
