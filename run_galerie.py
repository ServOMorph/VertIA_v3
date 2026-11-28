"""Lance la galerie locale ou affiche son lien d’accès."""
from __future__ import annotations

import argparse
import os
import re
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from outils.galerie_serveur.serveur import creer_serveur


ROOT = Path(__file__).resolve().parent
DONNEES = ROOT / 'data' / 'galerie'


def charger_cle(chemin: Path) -> str:
    try:
        cle = chemin.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        cle = secrets.token_urlsafe(24)
        with NamedTemporaryFile(mode='w', encoding='ascii', dir=chemin.parent, delete=False) as fichier:
            provisoire = Path(fichier.name)
            fichier.write(cle + '\n')
        try:
            os.link(provisoire, chemin)
        except FileExistsError:
            cle = chemin.read_text(encoding='ascii').strip()
        finally:
            provisoire.unlink()
    if not re.fullmatch(r'[A-Za-z0-9_-]{32}', cle):
        raise ValueError('Format de clé invalide.')
    return cle


def main() -> None:
    parser = argparse.ArgumentParser(description='Lance la galerie locale et permet de trier les médias.')
    parser.add_argument('--port', type=int, default=5000, help='port local (5000 par défaut)')
    parser.add_argument('--dossier', action='append', type=Path, help='dossier de médias, option répétable')
    parser.add_argument('--lien', action='store_true', help='affiche le lien contenant la clé puis quitte')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Le port doit être compris entre 1 et 65535.')
    chemin_cle = DONNEES / 'cle.txt'
    try:
        cle = charger_cle(chemin_cle)
    except (OSError, ValueError):
        parser.exit(1, 'Impossible de charger ou de créer le fichier de clé.\n')
    adresse = f'http://127.0.0.1:{args.port}'
    if args.lien:
        print(f'{adresse}/?cle={cle}')
        return
    dossiers = args.dossier or [Path(r'D:\Schumfl'), ROOT / 'outbox']
    try:
        with creer_serveur(dossiers, cle, DONNEES / 'vignettes', args.port) as serveur:
            nombre = len(serveur.inventaire.obtenir())
            print(f'{adresse}/\nMédias : {nombre}\nFichier de clé : {chemin_cle}', flush=True)
            serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    except OSError:
        parser.exit(1, 'Impossible de démarrer le serveur de galerie.\n')


if __name__ == '__main__':
    main()
