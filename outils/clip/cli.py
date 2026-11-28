"""Interface en ligne de commande de l'outil clip."""

import argparse
from pathlib import Path
import sys

from .analyse import analyser_musique
from .etapes import choisir_script, choisir_style, proposer_script, proposer_styles, produire_planches
from .musique import choisir_musique, generer_prises, proposer_musique, registre_prises, retoucher_prise
from .plans import choisir_plans, proposer_plans
from .portail import Portail
from .projet import MODELES_IMAGES, ErreurClip, Projet, regler
from .prompts import choisir_prompts, proposer_prompts
from .visuels import DELAI_VIDEO, etat_videos, produire_images, produire_videos, valider_images


class Parseur(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = 'arguments'
        self._optionals.title = 'options'
        self.add_argument('-h', '--help', action='help', help='afficher l’aide et quitter')

    def error(self, message):
        raise ErreurClip(f'Arguments invalides pour « {self.prog} ». Consultez --help.')


def arguments_visuels(commandes):
    for nom, aide in (('plans', 'proposer ou choisir le découpage musical'),
                      ('prompts', 'proposer ou choisir les prompts de génération')):
        commande = commandes.add_parser(nom, help=aide)
        commande.add_argument('nom')
        actions = commande.add_subparsers(dest='action', required=True, metavar='action')
        proposer = actions.add_parser('proposer', help='écrire une proposition')
        if nom == 'plans':
            proposer.add_argument('--nombre', type=int, help='nombre de plans souhaité')
        choisir = actions.add_parser('choisir', help='valider et enregistrer un document JSON')
        choisir.add_argument('--fichier', type=Path, required=True, help='chemin du document JSON')

    images = commandes.add_parser('images', help='produire et valider les images de départ')
    images.add_argument('nom')
    actions = images.add_subparsers(dest='action', required=True, metavar='action')
    produire = actions.add_parser('produire', help='produire les images et leur planche')
    produire.add_argument('--plans', type=numeros_plans, help='numéros séparés par des virgules')
    produire.add_argument('--graine', type=int, help='graine à utiliser pour les plans sélectionnés')
    produire.add_argument('--reference', type=int, help='numéro du plan dont l’image sert de référence')
    actions.add_parser('valider', help='valider les images des plans')

    videos = commandes.add_parser('videos', help='produire les vidéos à partir des images validées')
    videos.add_argument('nom')
    actions = videos.add_subparsers(dest='action', required=True, metavar='action')
    produire = actions.add_parser('produire', help='produire ou reprendre des vidéos')
    groupe = produire.add_mutually_exclusive_group()
    groupe.add_argument('--plans', type=numeros_plans, help='numéros séparés par des virgules')
    groupe.add_argument('--refaire', type=int, help='numéro du plan à refaire avec une nouvelle graine')
    produire.add_argument('--delai', type=float, default=DELAI_VIDEO, help='délai par vidéo en secondes')
    actions.add_parser('etat', help='afficher l’état de la vidéo de chaque plan')


def numeros_plans(valeur):
    return [int(partie) for partie in valeur.split(',')]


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
    creer.add_argument('--modele-images', choices=MODELES_IMAGES, default='qwen',
                       help='modèle d’images ; z_image pour un usage commercial')
    modele = commandes.add_parser('modele', help='changer le modèle d’images du projet')
    modele.add_argument('nom')
    modele.add_argument('--images', choices=MODELES_IMAGES, required=True, help='modèle d’images')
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
    arguments_visuels(commandes)
    montage = commandes.add_parser('montage', help='préparer les sources et les coupes')
    montage.add_argument('nom')
    for commande, aide in (('effets', 'préparer les effets réactifs à la musique'),
                           ('titrage', 'préparer le titre et les crédits')):
        action = commandes.add_parser(commande, help=aide)
        action.add_argument('nom')
        action.add_argument('--fichier', type=Path, help='chemin du document JSON')
    export = commandes.add_parser('export', help='rendre et contrôler le MP4 vertical')
    export.add_argument('nom')
    export.add_argument('--brouillon', action='store_true', help='rendre les plans sans vidéo depuis leur image')
    export.add_argument('--interpolation', choices=('repetition', 'mouvement'), default='repetition')
    export.add_argument('--sans-effets', action='store_true', help='désactiver les effets décoratifs')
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


def executer_visuels(args, projet, portail):
    if args.commande == 'plans':
        print(proposer_plans(projet, args.nombre) if args.action == 'proposer'
              else choisir_plans(projet, args.fichier))
    elif args.commande == 'prompts':
        print(proposer_prompts(projet, portail) if args.action == 'proposer'
              else choisir_prompts(projet, args.fichier))
    elif args.commande == 'images':
        if args.action == 'valider':
            valider_images(projet)
            print('Images validées.')
        else:
            print(produire_images(projet, portail, args.plans, graine=args.graine, reference=args.reference))
    elif args.action == 'etat':
        for n, etat in etat_videos(projet):
            print(f'Plan {n:02d} : {etat}')
    else:
        for chemin in produire_videos(projet, portail, args.plans, delai=args.delai, refaire=args.refaire):
            print(chemin)


def executer(args, portail):
    if args.commande == 'creer':
        titre = args.nom if args.titre is None else args.titre
        reglages = regler(titre, args.theme, args.duree, args.mode, args.graine)
        with Projet.ouvrir(args.nom, reglages=reglages) as projet:
            if args.modele_images != 'qwen':
                projet.choisir_modele_images(args.modele_images)
            print(f'Projet « {args.nom} » créé.')
        return

    brouillon = args.commande == 'export' and args.brouillon
    with Projet.ouvrir(args.nom, actualiser=not brouillon) as projet:
        if args.commande in ('montage', 'effets', 'titrage', 'export'):
            executer_rendu(args, projet)
            return
        if args.commande == 'etat':
            for etape, fiche in projet.etapes.items():
                print(f'{etape} : {fiche["etat"]}')
            return
        if args.commande == 'musique':
            executer_musique(args, projet, portail)
            return
        if args.commande == 'modele':
            projet.choisir_modele_images(args.images)
            print(f'Modèle d’images : {args.images}.')
            return
        if args.commande == 'analyse':
            print(analyser_musique(projet))
            return
        if args.commande in ('plans', 'prompts', 'images', 'videos'):
            executer_visuels(args, projet, portail)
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


def executer_rendu(args, projet):
    if args.commande == 'montage':
        from .montage import monter

        print(monter(projet))
    elif args.commande == 'effets':
        from .effets import regler_effets

        print(regler_effets(projet, args.fichier))
    elif args.commande == 'titrage':
        from .titrage import titrer

        print(titrer(projet, args.fichier))
    else:
        from .rendu import exporter

        print(exporter(projet, brouillon=args.brouillon, interpolation=args.interpolation,
                       sans_effets=args.sans_effets))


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
