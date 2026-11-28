"""Interface en ligne de commande de l'outil clip."""

import argparse
from pathlib import Path
import sys

from .analyse import analyser_musique
from .etapes import choisir_script, choisir_style, proposer_script, proposer_styles, produire_planches
from .musique import choisir_musique, generer_prises, proposer_musique, registre_prises, retoucher_prise
from .portail import Portail
from .projet import ErreurClip, Projet, regler


class Parseur(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = 'arguments'
        self._optionals.title = 'options'
        self.add_argument('-h', '--help', action='help', help='afficher l’aide et quitter')

    def error(self, message):
        raise ErreurClip(f'Arguments invalides pour « {self.prog} ». Consultez --help.')


def arguments(argv):
    parseur = Parseur(description='Créer et préparer un clip musical avec VertIA.')
    commandes = parseur.add_subparsers(dest='commande', required=True, metavar='commande')
    creer = commandes.add_parser('creer', help='créer un projet et enregistrer son brief')
    creer.add_argument('nom')
    creer.add_argument('--theme', required=True, help='thème du clip')
    creer.add_argument('--titre', help='titre du clip, par défaut le nom du projet')
    creer.add_argument('--duree', type=int, default=30, help='durée en secondes, de 10 à 600')
    creer.add_argument('--mode', choices=('auto', 'accompagne'), default='auto', help='mode de travail')
    creer.add_argument('--graine', type=int, default=0, help='graine des générations')
    etat = commandes.add_parser('etat', help='afficher l’état des étapes')
    etat.add_argument('nom')

    script = commandes.add_parser('script', help='proposer ou choisir un script')
    script.add_argument('nom')
    actions = script.add_subparsers(dest='action', required=True, metavar='action')
    proposer = actions.add_parser('proposer', help='générer une proposition Markdown')
    proposer.add_argument('--consigne', default='', help='consigne supplémentaire')
    choisir = actions.add_parser('choisir', help='retenir un script Markdown')
    choisir.add_argument('--fichier', type=Path, required=True, help='chemin du script')

    style = commandes.add_parser('style', help='proposer, illustrer ou choisir un style')
    style.add_argument('nom')
    actions = style.add_subparsers(dest='action', required=True, metavar='action')
    proposer = actions.add_parser('proposer', help='générer ou importer des propositions JSON')
    proposer.add_argument('--fichier', type=Path, help='chemin du document JSON de styles')
    planches = actions.add_parser('planches', help='générer les planches de styles')
    planches.add_argument('--ids', help='identifiants de styles séparés par des virgules')
    choisir = actions.add_parser('choisir', help='retenir un style')
    choisir.add_argument('--id', required=True, help='identifiant du style')

    musique = commandes.add_parser('musique', help='proposer, produire ou choisir une musique')
    musique.add_argument('nom')
    actions = musique.add_subparsers(dest='action', required=True, metavar='action')
    proposer = actions.add_parser('proposer', help='générer ou importer des propositions musicales')
    proposer.add_argument('--fichier', type=Path, help='chemin du document JSON de propositions')
    proposer.add_argument('--consigne', default='', help='consigne supplémentaire pour le chat')
    generer = actions.add_parser('generer', help='générer les prises de propositions musicales')
    generer.add_argument('--ids', required=True, help='identifiants séparés par des virgules')
    generer.add_argument('--graine', type=int, help='graine de génération, par défaut celle du projet')
    retoucher = actions.add_parser('retoucher', help='générer une variante d’une prise musicale')
    retoucher.add_argument('--prise', required=True, help='identifiant de la prise source')
    retoucher.add_argument('--prompt', help='nouveau prompt musical')
    retoucher.add_argument('--bpm', type=int, help='nouveau tempo de 30 à 300 BPM')
    retoucher.add_argument('--graine', type=int, help='graine de génération, par défaut celle de la prise source')
    retoucher.add_argument('--force-cover', type=float, help='force de reprise audio de 0 à 1')
    actions.add_parser('prises', help='lister les prises musicales enregistrées')
    choisir = actions.add_parser('choisir', help='retenir une prise musicale')
    choisir.add_argument('--prise', required=True, help='identifiant de la prise retenue')

    analyse = commandes.add_parser('analyse', help='analyser le rythme et la structure de la musique choisie')
    analyse.add_argument('nom')
    oublier = commandes.add_parser('oublier', help='abandonner le suivi d’une demande bloquée')
    oublier.add_argument('nom')
    oublier.add_argument('cle', nargs='?', help='clé de la demande ; sans clé, liste les demandes suivies')
    return parseur.parse_args(argv)


def executer_musique(args, projet, portail):
    if args.action == 'proposer':
        print(proposer_musique(projet, portail, args.fichier, args.consigne))
    elif args.action == 'generer':
        for chemin in generer_prises(projet, portail, [partie.strip() for partie in args.ids.split(',')], args.graine):
            print(chemin)
    elif args.action == 'retoucher':
        print(retoucher_prise(projet, portail, args.prise, prompt=args.prompt, bpm=args.bpm,
                             graine=args.graine, force_cover=args.force_cover))
    elif args.action == 'prises':
        for identifiant in registre_prises(projet):
            print(identifiant)
    else:
        print(choisir_musique(projet, args.prise))


def executer(args, portail):
    if args.commande == 'creer':
        titre = args.nom if args.titre is None else args.titre
        reglages = regler(titre, args.theme, args.duree, args.mode, args.graine)
        with Projet.ouvrir(args.nom, reglages=reglages):
            print(f'Projet « {args.nom} » créé.')
        return

    with Projet.ouvrir(args.nom) as projet:
        if args.commande == 'etat':
            for etape, fiche in projet.etapes.items():
                print(f'{etape} : {fiche["etat"]}')
            return
        if args.commande == 'musique':
            executer_musique(args, projet, portail)
            return
        if args.commande == 'analyse':
            print(analyser_musique(projet))
            return
        if args.commande == 'oublier':
            if args.cle is None:
                for cle, demande in projet.demandes.items():
                    print(f'{cle} : {demande["id"] or "sans identifiant"}')
                return
            if projet.demandes.pop(args.cle, None) is None:
                raise ErreurClip('Aucune demande suivie sous cette clé.')
            projet.sauver()
            print(f'Suivi de « {args.cle} » abandonné.')
            return
        if args.commande == 'script':
            if args.action == 'proposer':
                resultat = proposer_script(projet, portail, args.consigne)
            else:
                resultat = choisir_script(projet, args.fichier)
        elif args.action == 'proposer':
            resultat = proposer_styles(projet, portail, args.fichier)
        elif args.action == 'planches':
            ids = None if args.ids is None else [valeur.strip() for valeur in args.ids.split(',')]
            resultat = produire_planches(projet, portail, ids)
        else:
            resultat = choisir_style(projet, args.id)
        print(resultat)


def main(argv=None, *, portail=None):
    try:
        args = arguments(argv)
        executer(args, Portail() if portail is None else portail)
        return 0
    except ErreurClip as exc:
        print(exc, file=sys.stderr)
        return exc.code
    except (OSError, ValueError, TypeError, KeyError):
        print('Les données du clip sont invalides ou un fichier est inaccessible.', file=sys.stderr)
        return 10
    except KeyboardInterrupt:
        print('Exécution interrompue. Relancez la commande pour reprendre la demande.', file=sys.stderr)
        return 130
