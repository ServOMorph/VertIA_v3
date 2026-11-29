"""Interface en ligne de commande de l'atelier avatar."""

import argparse
import json
import sys

from outils.clip.portail import Portail

from . import composition, generation, questionnaire
from .composition import DECORS, METHODES, VUES
from .projet import Generation, creer, lire_generation, lire_reponses, modifier_reponses
from .questionnaire import ErreurAvatar


class Parseur(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = 'arguments'
        self._optionals.title = 'options'
        self.add_argument('-h', '--help', action='help', help='afficher l’aide et quitter')

    def error(self, message):
        raise ErreurAvatar(f'Arguments invalides pour « {self.prog} » : {message}')


def liste_vues(valeur):
    noms = valeur.split(',')
    if any(nom not in VUES for nom in noms):
        raise argparse.ArgumentTypeError('vues possibles : ' + ', '.join(VUES))
    return noms


def arguments(argv):
    parseur = Parseur(description='Composer un avatar fictif adulte, question après question.')
    commandes = parseur.add_subparsers(dest='commande', required=True, metavar='commande')

    def commande(nom, aide):
        sous = commandes.add_parser(nom, help=aide, description=aide)
        sous.add_argument('nom', help='nom de l’avatar')
        return sous

    def suivi(sous):
        sous.add_argument('--essais', type=int, default=3, help='essais au portail, de 1 à 5')
        sous.add_argument('--delai', type=float, default=1800, help='attente par image en secondes')

    sous = commande('creer', 'créer un avatar')
    sous.add_argument('--graine', type=int, default=0, help='graine de départ des générations')
    sous = commande('question', 'afficher la prochaine question (JSON)')
    sous.add_argument('--id', help='afficher cette question précise')
    sous = commande('repondre', 'enregistrer une réponse et afficher la question suivante')
    sous.add_argument('question', help='identifiant de la question')
    sous.add_argument('choix', nargs='?', help='numéro ou identifiant du choix')
    sous.add_argument('--libre', help='réponse libre')
    sous.add_argument('--anglais', help='traduction anglaise de la réponse libre pour le prompt')
    sous.add_argument('--passer', action='store_true', help='laisser la question sans préférence')
    commande('retour', 'annuler la dernière réponse')
    commande('versions', 'lister les versions des réponses')
    sous = commande('restaurer', 'revenir aux réponses d’une version')
    sous.add_argument('version', type=int)
    sous = commande('ajouter', 'ajouter une question d’affinage')
    sous.add_argument('--theme', required=True)
    sous.add_argument('--texte', required=True, help='question en français')
    sous.add_argument('--choix', action='append', required=True, help='« Libellé=english prompt », 2 à 4 fois')
    sous.add_argument('--rubrique', default='signe', choices=questionnaire.RUBRIQUES_AJOUTABLES)
    sous = commande('resume', 'afficher le portrait-robot (JSON)')
    sous.add_argument('--prompts', action='store_true', help='ajouter les prompts composés')
    sous = commande('esquisses', 'produire ou reprendre des portraits d’essai')
    sous.add_argument('--nombre', type=int, default=generation.NOMBRE_ESQUISSES, help='de 1 à 8')
    sous.add_argument('--graine', type=int, help='graine de la première esquisse')
    suivi(sous)
    sous = commande('adopter', 'rattacher une demande déjà déposée au portail comme esquisse')
    sous.add_argument('demande', help='identifiant de la demande (32 caractères)')
    sous.add_argument('--graine', type=int, required=True, help='graine utilisée par cette demande')
    sous = commande('choisir', 'retenir une esquisse comme référence')
    sous.add_argument('esquisse', help='identifiant, par exemple e02')
    sous = commande('vues', 'produire ou reprendre les vues en pied')
    sous.add_argument('--vue', type=liste_vues, help='liste séparée par des virgules, toutes par défaut')
    sous.add_argument('--refaire', action='store_true', help='nouvel essai même si la vue est à jour')
    sous.add_argument('--graine', type=int)
    sous.add_argument('--methode', choices=METHODES, help='construction de la vue de face')
    sous.add_argument('--decor', choices=DECORS, help='fond neutre ou décor choisi (vue de face)')
    suivi(sous)
    sous = commande('retoucher', 'retoucher une vue à partir d’une consigne')
    sous.add_argument('vue', choices=VUES)
    sous.add_argument('--consigne', required=True, help='changement demandé')
    sous.add_argument('--anglais', help='traduction anglaise de la consigne')
    sous.add_argument('--graine', type=int)
    suivi(sous)
    commande('etat', 'afficher l’avancement (JSON)')
    sous = commande('oublier', 'abandonner les demandes en cours')
    sous.add_argument('cle', nargs='?', help='par exemple vue.face ou esquisse.e01')
    return parseur.parse_args(argv)


def afficher(donnees):
    print(json.dumps(donnees, ensure_ascii=False, indent=2))


def etat(nom):
    reponses, images = lire_reponses(nom), lire_generation(nom)
    afficher(dict(
        nom=nom, questionnaire=questionnaire.progression(reponses),
        esquisses=[dict(id=e['id'], graine=e['graine'], livree=bool(e.get('sha256')),
                        a_jour=composition.esquisse_a_jour(reponses, e))
                   for e in images['esquisses']],
        choix=images['choix'],
        vues={vue: composition.etat_vue(reponses, images, vue) for vue in VUES},
        demandes=sorted(images['demandes'])))


def executer(args, portail):
    nom, commande = args.nom, args.commande
    if commande == 'creer':
        creer(nom, args.graine)
        afficher(questionnaire.presenter(lire_reponses(nom)))
    elif commande == 'question':
        afficher(questionnaire.presenter(lire_reponses(nom), args.id))
    elif commande == 'repondre':
        with modifier_reponses(nom) as donnees:
            enregistre = questionnaire.repondre(
                donnees, args.question, args.choix, libre=args.libre, anglais=args.anglais,
                passer=args.passer)
        afficher(dict(enregistre=enregistre, suivante=questionnaire.presenter(donnees)))
    elif commande == 'retour':
        with modifier_reponses(nom) as donnees:
            annulee = questionnaire.retour(donnees)
        reouverte = questionnaire.trouver(donnees, annulee) in questionnaire.actives(donnees)
        afficher(questionnaire.presenter(donnees, annulee if reouverte else None))
    elif commande == 'versions':
        afficher(questionnaire.versions(lire_reponses(nom)))
    elif commande == 'restaurer':
        with modifier_reponses(nom) as donnees:
            questionnaire.restaurer(donnees, args.version)
        afficher(questionnaire.presenter(donnees))
    elif commande == 'ajouter':
        with modifier_reponses(nom) as donnees:
            identifiant = questionnaire.ajouter(donnees, args.theme, args.texte, args.choix, args.rubrique)
        afficher(questionnaire.presenter(donnees, identifiant))
    elif commande == 'resume':
        donnees = lire_reponses(nom)
        resultat = dict(nom=nom, **questionnaire.progression(donnees),
                        portrait=questionnaire.portrait(donnees))
        if args.prompts:
            resultat['prompts'] = dict(
                esquisse=composition.prompt_esquisse(donnees),
                **{vue: composition.prompt_vue(donnees, vue) for vue in VUES})
        afficher(resultat)
    elif commande == 'etat':
        etat(nom)
    else:
        if hasattr(args, 'essais') and not 1 <= args.essais <= 5:
            raise ErreurAvatar('Le nombre d’essais va de 1 à 5.')
        with Generation.ouvrir(nom) as images:
            reponses = lire_reponses(nom)
            if commande == 'choisir':
                chemins = [generation.choisir(images, args.esquisse)]
            elif commande == 'adopter':
                afficher(dict(esquisse=generation.adopter(images, args.demande, args.graine)))
                return
            elif commande == 'oublier':
                afficher(dict(oubliees=generation.oublier(images, args.cle)))
                return
            elif commande == 'esquisses':
                chemins = generation.esquisses(
                    images, portail or Portail(), reponses, nombre=args.nombre, graine=args.graine,
                    essais=args.essais, delai=args.delai)
            elif commande == 'vues':
                chemins = generation.vues(
                    images, portail or Portail(), reponses, args.vue, refaire=args.refaire,
                    graine=args.graine, methode=args.methode, decor=args.decor, essais=args.essais,
                    delai=args.delai)
            else:
                chemins = generation.retoucher(
                    images, portail or Portail(), reponses, args.vue, args.consigne,
                    anglais=args.anglais, graine=args.graine, essais=args.essais, delai=args.delai)
        for chemin in chemins:
            if chemin is not None:
                print(chemin)


def main(argv=None, *, portail=None):
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, 'reconfigure'):
            flux.reconfigure(encoding='utf-8')
    try:
        executer(arguments(argv), portail)
        return 0
    except ErreurAvatar as exc:
        print(exc, file=sys.stderr)
        return exc.code
    except KeyboardInterrupt:
        print('Interrompu. Relancez la même commande pour reprendre.', file=sys.stderr)
        return 130
    except OSError as exc:
        print(f'Fichier inaccessible : {exc.strerror or exc}', file=sys.stderr)
        return 1
