"""Benchmark verrouillé des tâches du module utilitaires."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import math
import re
import statistics
import sys
import tempfile
import time
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))

import httpx

from _orchestration import vram_lock
from modules.utilitaires import taches
from modules.utilitaires.module import fabrique_texte, fabrique_vision
from modules.utilitaires.outil import BUDGETS, MODELE_TEXTE, MODELE_VISION, OutilDescription, OutilLecture
from vertia.chemins import resoudre_chemins
from vertia.config import Settings
from vertia.engines.base import EngineError

CORPUS = ROOT / 'benchmarks/utilitaires_lfm3'
EMPREINTES = {1: '1f390cb47309e0093bbf0b9b1a11bc6eb42b0f16b98e352d645891c399dc381c'}
VISION = {'vision.lire': OutilLecture, 'vision.decrire': OutilDescription}
TACHES = (*BUDGETS, *VISION)
GROUPES = (
    (MODELE_TEXTE, tuple(BUDGETS), fabrique_texte),
    ('gemma4:12b', tuple(BUDGETS), None),
    (MODELE_VISION, tuple(VISION), fabrique_vision),
    ('qwen2.5vl:latest', tuple(VISION), None),
)
TEMPERATURE = 0.1
BUDGET_REFLEXION = 1500


def empreinte(document):
    canonique = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(canonique.encode('utf-8')).hexdigest()


def charger_corpus(dossier=CORPUS):
    document = json.loads((dossier / 'cas.json').read_text(encoding='utf-8'))
    version = document['version']
    declaree = document['empreinte']
    contenu = {cle: valeur for cle, valeur in document.items() if cle != 'empreinte'}
    if declaree != EMPREINTES.get(version) or empreinte(contenu) != declaree:
        raise ValueError('Corpus modifié ou version inconnue : verrouillez une nouvelle version.')
    images = {}
    for cas in document['cas']:
        if cas['tache'] in VISION:
            nom = cas['image']
            chemin = (dossier / nom).resolve()
            if chemin.parent != dossier.resolve() or chemin.suffix != '.png':
                raise ValueError(f'Chemin image invalide : {nom}')
            octets = chemin.read_bytes()
            if hashlib.sha256(octets).hexdigest() != cas['sha256']:
                raise ValueError(f'Image modifiée : {nom}')
            images[nom] = base64.b64encode(octets).decode('ascii')
    return document, images


def messages(cas, image, ollama=False):
    nom = cas['tache']
    if nom in VISION:
        consigne = VISION[nom].consigne
        if ollama:
            return [dict(role='user', content=consigne, images=[image])]
        url = 'data:image/png;base64,' + image
        return [dict(role='user', content=[
            dict(type='image_url', image_url=dict(url=url)), dict(type='text', text=consigne),
        ])]
    return getattr(taches, f'messages_{nom}')(cas['prompt'], **cas.get('options', {}))


def valider(cas, texte):
    nom = cas['tache']
    if nom in VISION:
        if not texte.strip():
            raise taches.ReponseInvalide
        return texte.strip()
    options = {cle: valeur for cle, valeur in cas.get('options', {}).items() if cle in ('cles', 'outils')}
    return getattr(taches, f'valider_{nom}')(texte, **options)


def normaliser(texte):
    return ' '.join(unicodedata.normalize('NFC', texte).split())


def contient(texte, expression):
    motif = rf'(?<!\w){re.escape(normaliser(expression).casefold())}(?!\w)'
    return re.search(motif, normaliser(texte).casefold()) is not None


def taux_caracteres(reference, texte):
    attendu, obtenu = normaliser(reference), normaliser(texte)
    precedent = list(range(len(attendu) + 1))
    for i, caractere in enumerate(obtenu, 1):
        courant = [i]
        for j, cible in enumerate(attendu, 1):
            courant.append(min(courant[-1] + 1, precedent[j] + 1, precedent[j - 1] + (caractere != cible)))
        precedent = courant
    return max(0, 1 - precedent[-1] / len(attendu))


def objet_sans_doublons(paires):
    objet = dict(paires)
    if len(objet) != len(paires):
        raise ValueError('Clé JSON répétée')
    return objet


def extraction_exacte(texte, attendu):
    try:
        objet = json.loads(texte, object_pairs_hook=objet_sans_doublons)
    except (ValueError, RecursionError):
        return False
    return (isinstance(objet, dict) and objet.keys() == attendu.keys()
            and all(type(objet[cle]) is type(cible) and objet[cle] == cible for cle, cible in attendu.items()))


def noter(cas, texte, resultat):
    if resultat is None:
        return {'reussite': False, 'controles': {'validateur_module': False}}
    attendu = cas['attendu']
    nom = cas['tache']
    controles = {'validateur_module': True}
    if nom == 'extraction':
        controles['json_exact'] = extraction_exacte(texte, attendu['valeur'])
    elif nom == 'choix_outil':
        controles['outil_exact'] = texte.strip() == attendu['valeur']
    else:
        if nom == 'titre':
            controles['titre_seul'] = texte.strip() == resultat
        if 'obligatoires' in attendu:
            controles['mots_obligatoires'] = all(
                any(contient(resultat, mot) for mot in groupe) for groupe in attendu['obligatoires'])
        if 'interdits' in attendu:
            controles['mots_interdits_absents'] = not any(contient(resultat, mot) for mot in attendu['interdits'])
        if 'mots' in attendu:
            minimum, maximum = attendu['mots']
            controles['longueur'] = minimum <= len(resultat.split()) <= maximum
        if 'phrases' in attendu:
            phrases = re.split(r'(?<!\d)[.!?]+|[.!?]+(?!\d)', resultat)
            controles['nombre_phrases'] = sum(bool(re.search(r'\w', p)) for p in phrases) == attendu['phrases']
    note = {'controles': controles}
    if nom == 'vision.lire':
        taux = taux_caracteres(attendu['transcription'], resultat)
        controles['seuil_ocr'] = taux >= attendu['taux_min']
        note['taux_caracteres'] = round(taux, 4)
    return dict(note, reussite=all(controles.values()))


def budget(cas):
    nom = cas['tache']
    return VISION[nom].budget if nom in VISION else BUDGETS[nom]


async def evaluer(modele, cas, image, lfm3, verifier):
    invites = messages(cas, image, ollama=not lfm3)
    essais = []
    texte, resultat = '', None
    passe = [(False, budget(cas))]
    if lfm3:
        passe.append((True, BUDGET_REFLEXION))
    for reflexion, max_tokens in passe:
        verifier()
        debut = time.perf_counter()
        reponse = await modele.completer(invites, max_tokens=max_tokens, reflexion=reflexion, temperature=TEMPERATURE)
        duree = time.perf_counter() - debut
        texte = reponse['texte']
        essais.append(dict(texte=texte, reflexion_demandee=reflexion, max_tokens=max_tokens,
                           reflexion=reponse.get('reflexion'), jetons=reponse.get('jetons'), duree_s=duree))
        try:
            resultat = valider(cas, texte)
        except taches.ReponseInvalide:
            continue
        break
    latence = sum(essai['duree_s'] for essai in essais)
    comptes = [essai['jetons'] for essai in essais]
    tps = sum(comptes) / latence if latence and all(type(n) is int and n >= 0 for n in comptes) else None
    return dict(id=cas['id'], tache=cas['tache'], resultat=resultat, essais=essais,
                latence_s=latence, jetons_s=tps, lecture_humaine=cas.get('lecture_humaine', []),
                **noter(cas, texte, resultat))


def verifier_jeton():
    lock = vram_lock.read_json('lock.json', None)
    if (not isinstance(lock, dict) or lock.get('holder') != 'vertia'
            or type(lock.get('expires')) not in (int, float)
            or not math.isfinite(lock['expires']) or lock['expires'] <= vram_lock.now()):
        raise RuntimeError('Jeton GPU vertia actif requis.')
    if vram_lock.pause_utilisateur() or vram_lock.pause_flag('vertia').exists():
        raise RuntimeError('Pause GPU demandée.')


async def attendre_protege(coroutine):
    """Laisse finir une requête ou un nettoyage déjà engagé avant de propager Ctrl+C."""
    tache = asyncio.create_task(coroutine)
    annule = False
    while not tache.done():
        try:
            await asyncio.shield(tache)
        except asyncio.CancelledError:
            annule = True
    resultat = tache.result()
    if annule:
        raise asyncio.CancelledError
    return resultat


class Ollama:
    def __init__(self, client, modele, ctx):
        self.client, self.modele, self.ctx = client, modele, ctx

    async def requete(self, chemin, corps=None):
        if corps is None:
            reponse = await self.client.get(chemin, timeout=5)
        else:
            reponse = await self.client.post(chemin, json=corps)
        reponse.raise_for_status()
        return reponse.json()

    async def verifier_vide(self):
        if self.modeles_charges(await self.requete('/api/ps')):
            raise RuntimeError('Ollama héberge déjà un modèle. Libérez-le avant le benchmark.')

    @staticmethod
    def modeles_charges(reponse):
        modeles = reponse['models']
        if not isinstance(modeles, list):
            raise ValueError('État des modèles Ollama invalide.')
        return modeles

    async def start(self):
        await attendre_protege(self.requete('/api/generate', dict(
            model=self.modele, stream=False, keep_alive=-1, options=dict(num_ctx=self.ctx))))

    async def completer(self, invites, max_tokens, reflexion, temperature):
        reponse = await attendre_protege(self.requete('/api/chat', dict(
            model=self.modele, messages=invites, stream=False, think=reflexion, keep_alive=-1,
            options=dict(temperature=temperature, num_predict=max_tokens, num_ctx=self.ctx))))
        message = reponse['message']
        return dict(texte=message['content'], jetons=reponse.get('eval_count'), reflexion=bool(message.get('thinking')))

    async def close(self):
        try:
            async with asyncio.timeout(60):
                await self.requete('/api/generate', dict(model=self.modele, stream=False, keep_alive=0))
                while self.modeles_charges(await self.requete('/api/ps')):
                    await asyncio.sleep(0.5)
        except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise RuntimeError(f'Déchargement Ollama non confirmé pour {self.modele}.') from exc


@asynccontextmanager
async def modele_actif(modele):
    try:
        await modele.start()
        yield modele
    finally:
        await attendre_protege(modele.close())


class FauxModele:
    def __init__(self, cas):
        self.texte = cas['exemple']

    async def completer(self, invites, max_tokens, reflexion, temperature):
        return dict(texte=self.texte)


async def execution_reelle(cas, images):
    verifier_jeton()
    settings = Settings.from_env()
    url = httpx.URL(settings.ollama_url)
    if url.scheme != 'http' or url.host not in ('127.0.0.1', 'localhost', '::1') or url.userinfo:
        raise ValueError('Une adresse Ollama HTTP locale est requise.')
    chemins = resoudre_chemins()
    resultats = {}
    async with httpx.AsyncClient(base_url=url, timeout=httpx.Timeout(15, read=300), trust_env=False) as client:
        for nom, taches_groupe, fabrique in GROUPES:
            selection = [c for c in cas if c['tache'] in taches_groupe]
            if not selection:
                continue
            verifier_jeton()
            ollama = Ollama(client, nom, ctx=8192)
            await ollama.verifier_vide()
            verifier_jeton()
            moteur = fabrique(settings, chemins) if fabrique else ollama
            async with modele_actif(moteur):
                resultats[nom] = [await evaluer(moteur, c, images.get(c.get('image')), bool(fabrique), verifier_jeton)
                                  for c in selection]
    return resultats


async def simulation(cas, images):
    resultats = {}
    for nom, taches_groupe, fabrique in GROUPES:
        selection = [c for c in cas if c['tache'] in taches_groupe]
        if selection:
            resultats[nom] = []
        for c in selection:
            note = await evaluer(FauxModele(c), c, images.get(c.get('image')), bool(fabrique), lambda: None)
            note['latence_s'] = None
            for essai in note['essais']:
                essai['duree_s'] = None
            resultats[nom].append(note)
    return resultats


def synthese(resultats, simule):
    lignes = []
    for modele, cas in resultats.items():
        for nom in TACHES:
            groupe = [c for c in cas if c['tache'] == nom]
            if not groupe:
                continue
            reussites = sum(c['reussite'] for c in groupe)
            latences = [c['latence_s'] for c in groupe]
            debits = [c['jetons_s'] for c in groupe if c['jetons_s'] is not None]
            lignes.append(dict(modele=modele, tache=nom, reussites=reussites, total=len(groupe),
                               taux_reussite=reussites / len(groupe),
                               mediane_s=None if simule else statistics.median(latences),
                               max_s=None if simule else max(latences),
                               mediane_jetons_s=statistics.median(debits) if debits else None))
    return lignes


def tableau(lignes):
    print(f'{"Modèle":25} {"Tâche":19} {"Réussite":>10} {"Méd. (s)":>10} {"Max (s)":>10} {"Méd. j/s":>10}')
    for ligne in lignes:
        mesures = [f'{ligne[c]:.3f}' if ligne[c] is not None else '—'
                   for c in ('mediane_s', 'max_s', 'mediane_jetons_s')]
        score = f"{ligne['reussites']}/{ligne['total']}"
        print(f"{ligne['modele']:25} {ligne['tache']:19} {score:>10} " + ' '.join(f'{m:>10}' for m in mesures))


def ecrire_resultats(sortie, document):
    sortie.parent.mkdir(parents=True, exist_ok=True)
    temporaire = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=sortie.parent, delete=False) as fichier:
            temporaire = Path(fichier.name)
            json.dump(document, fichier, ensure_ascii=False, indent=2, allow_nan=False)
            fichier.write('\n')
        temporaire.replace(sortie)
    finally:
        if temporaire is not None:
            temporaire.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--simulation', action='store_true', help='Utilise les exemples verrouillés comme réponses.')
    parser.add_argument('--filtre', choices=TACHES, action='append', help='Tâche à évaluer, option répétable.')
    parser.add_argument('--sortie', type=Path, help='Fichier JSON de résultats.')
    args = parser.parse_args(argv)
    fichier = 'resultats_simulation.json' if args.simulation else 'resultats.json'
    try:
        sortie = (args.sortie or CORPUS / fichier).resolve()
        if (not sortie.is_relative_to(ROOT) or sortie.suffix.lower() != '.json'
                or sortie == (CORPUS / 'cas.json').resolve()
                or sortie.relative_to(ROOT).parts[0].lower() in {'inbox', 'outbox', 'data', 'outputs'}):
            raise ValueError('La sortie JSON doit être dans le dépôt, hors des dossiers de données et du corpus verrouillé.')
        corpus, images = charger_corpus()
        selection = [c for c in corpus['cas'] if not args.filtre or c['tache'] in args.filtre]
        executer = simulation if args.simulation else execution_reelle
        resultats = asyncio.run(executer(selection, images))
        lignes = synthese(resultats, args.simulation)
        document = dict(version=corpus['version'], empreinte=corpus['empreinte'], simulation=args.simulation,
                        filtre=args.filtre, temperature=TEMPERATURE, synthese=lignes, modeles=resultats)
        ecrire_resultats(sortie, document)
        if args.simulation:
            print('Simulation — réponses fictives, aucune mesure moteur.')
        tableau(lignes)
        return 0
    except KeyboardInterrupt:
        print('Benchmark interrompu.', file=sys.stderr)
        return 130
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, EngineError, httpx.HTTPError) as exc:
        print(f'Benchmark arrêté : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
