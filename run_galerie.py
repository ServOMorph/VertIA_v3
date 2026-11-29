"""Lance la galerie locale ou affiche son lien d’accès."""
from __future__ import annotations

import argparse
import os
import re
import secrets
from contextlib import suppress
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile

from outils.galerie_serveur import serveur


ROOT = Path(__file__).resolve().parent
DONNEES = ROOT / 'data' / 'galerie'
creer_serveur = partial(serveur.creer_serveur, dossier_clips=ROOT / 'outputs' / 'clips',
                        dossier_avatars=ROOT / 'outputs' / 'avatar')


def creer_cle(chemin: Path, *, remplacer: bool = False) -> str:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    cle = secrets.token_urlsafe(24)
    provisoire = None
    try:
        with NamedTemporaryFile(mode='w', encoding='ascii', dir=chemin.parent, delete=False) as fichier:
            provisoire = Path(fichier.name)
            fichier.write(cle + '\n')
            fichier.flush()
            os.fsync(fichier.fileno())
        if remplacer:
            provisoire.replace(chemin)
        else:
            os.link(provisoire, chemin)
    finally:
        if provisoire is not None:
            with suppress(OSError):
                provisoire.unlink(missing_ok=True)
    return cle


def charger_cle(chemin: Path) -> str:
    try:
        cle = chemin.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        try:
            cle = creer_cle(chemin)
        except FileExistsError:
            cle = chemin.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{32}', cle):
        raise ValueError('Format de clé invalide.')
    return cle


def main() -> None:
    parser = argparse.ArgumentParser(description='Lance la galerie locale et permet de trier les médias.')
    parser.add_argument('--port', type=int, default=5000, help='port local (5000 par défaut)')
    parser.add_argument('--dossier', action='append', type=Path, help='dossier de médias, option répétable')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--lien', action='store_true', help='affiche le lien contenant la clé puis quitte')
    actions.add_argument('--nouvelle-cle', action='store_true', help='change la clé et affiche le nouveau lien')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Le port doit être compris entre 1 et 65535.')
    chemin_cle = DONNEES / 'cle.txt'
    try:
        cle = creer_cle(chemin_cle, remplacer=True) if args.nouvelle_cle else charger_cle(chemin_cle)
    except (OSError, ValueError):
        parser.exit(1, 'Impossible de charger, créer ou remplacer le fichier de clé.\n')
    adresse = f'http://127.0.0.1:{args.port}'
    if args.lien or args.nouvelle_cle:
        print(f'{adresse}/#cle={cle}')
        if args.nouvelle_cle:
            print('Relancez la galerie pour appliquer la nouvelle clé.')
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
