import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

RACINE = Path(__file__).resolve().parents[1]
JOURNAL = RACINE / '_orchestration' / 'state' / 'journal.log'
VERROU = RACINE / '_orchestration' / 'vram_lock.py'
GEN = RACINE / 'vertia_gen.py'
PORTAIL = 'http://127.0.0.1:4310/api/v1'
OLLAMA = 'http://127.0.0.1:11434'
SESSION = 'vertia'

PROMPTS = [
    "Résume en une phrase : le chat dort sur le canapé pendant que la pluie tombe.",
    "Donne un titre de 4 mots maximum pour un article sur le vélo électrique.",
    "Extrais le prénom : « Bonjour, je m'appelle Camille et j'habite à Lyon. »",
    "Traduis en anglais : « Il fait beau aujourd'hui. »",
    "Quelle est la capitale de l'Italie ? Réponds en un mot.",
    "Réécris plus poliment : « Donne-moi le dossier maintenant. »",
    "Classe ce message en positif ou négatif : « Le service était lent et froid. »",
    "Donne trois mots-clés pour : « recette de tarte aux pommes maison ».",
    "Corrige : « Les enfant mange des pomme. »",
    "Écris une phrase d'accroche pour une boulangerie de quartier.",
    "Quel est le pluriel de « cheval » ?",
    "Donne un synonyme de « rapide ».",
    "Convertis 2 heures 30 en minutes.",
    "Choisis l'outil adapté parmi [calculatrice, météo, agenda] pour : « Quel temps demain ? »",
    "Résume en dix mots : la réunion est reportée à jeudi à cause d'un imprévu.",
    "Donne le contraire de « grand ».",
    "Écris un objet de courriel pour une demande de congé.",
    "Quel jour vient après le mardi ?",
    "Reformule : « Il est impératif de procéder à la vérification. »",
    "Donne un prénom féminin commençant par M.",
]


def journal_lignes():
    return JOURNAL.read_text(encoding='utf-8', errors='replace').splitlines() if JOURNAL.exists() else []


def evenements(avant):
    return [l[20:] for l in journal_lignes()[avant:] if re.search(r'JETON|LIBERE|PAUSE_DEMANDEE|REFUS', l)]


def detenteur():
    sortie = subprocess.run([sys.executable, str(VERROU), 'status'], cwd=RACINE,
                            capture_output=True, text=True).stdout
    m = re.search(r'Detenteur : (\S+)', sortie)
    return m.group(1) if m else None


def verrou(*args):
    return subprocess.run([sys.executable, str(VERROU), *args], cwd=RACINE, capture_output=True, text=True)


def acquerir(limite=1800):
    fin = time.monotonic() + limite
    while True:
        r = verrou('acquire', SESSION, '--gb', '4', '--minutes', '30', '--wait', '--timeout', '1800',
                   '--note', 'benchmark texte methodes')
        if r.returncode != 0:
            raise SystemExit('Jeton non obtenu : ' + r.stdout.strip())
        if 'DEJA_DETENU' not in r.stdout:
            return
        if time.monotonic() > fin:
            raise SystemExit('Jeton tenu par le portail trop longtemps.')
        time.sleep(10)


def attendre_liberation_portail(limite=900):
    debut = time.monotonic()
    while detenteur() == SESSION and time.monotonic() - debut < limite:
        time.sleep(5)
    return round(time.monotonic() - debut, 1)


def corps(modele, prompt, tokens):
    return dict(prompt=prompt, modele=modele, num_predict=tokens, temperature=0, seed=1)


def methode_cli(modele, prompts, tokens):
    sorties = []
    for p in prompts:
        r = subprocess.run([sys.executable, str(GEN), 'chat.generer', '--session', SESSION, '--prompt', p,
                            '--param', f'modele={modele}', f'num_predict={tokens}', 'temperature=0', 'seed=1',
                            '--timeout', '600'], cwd=RACINE, capture_output=True, text=True)
        sorties.append(r.returncode)
    return sorties


def poster(client, modele, prompt, tokens):
    r = client.post(f'{PORTAIL}/demandes', json=dict(session=SESSION, capacite='chat.generer',
                                                    params=corps(modele, prompt, tokens)))
    r.raise_for_status()
    return r.json()['id']


def attendre_demande(client, identifiant):
    while True:
        etat = client.get(f'{PORTAIL}/demandes/{identifiant}').json()
        if etat['etat'] in {'livre', 'valide', 'echec', 'plafond', 'annule'}:
            return etat['etat']
        time.sleep(0.1)


def methode_api_seq(modele, prompts, tokens):
    with httpx.Client(timeout=600) as client:
        return [attendre_demande(client, poster(client, modele, p, tokens)) for p in prompts]


def methode_api_lot(modele, prompts, tokens):
    with httpx.Client(timeout=600) as client:
        ids = [poster(client, modele, p, tokens) for p in prompts]
        return [attendre_demande(client, i) for i in ids]


def appel_ollama(client, modele, prompt, tokens):
    r = client.post(f'{OLLAMA}/api/chat', json=dict(
        model=modele, messages=[dict(role='user', content=prompt)], stream=False, keep_alive=300,
        options=dict(num_predict=tokens, temperature=0, seed=1)))
    r.raise_for_status()
    return r.json()


def methode_direct_un_jeton(modele, prompts, tokens):
    acquerir()
    try:
        with httpx.Client(timeout=600) as client:
            return [bool(appel_ollama(client, modele, p, tokens)['message']['content']) for p in prompts]
    finally:
        verrou('release', SESSION)


def methode_direct_jeton_par_appel(modele, prompts, tokens):
    sorties = []
    with httpx.Client(timeout=600) as client:
        for p in prompts:
            acquerir()
            try:
                sorties.append(bool(appel_ollama(client, modele, p, tokens)['message']['content']))
            finally:
                verrou('release', SESSION)
    return sorties


def mesurer(nom, fonction, modele, prompts, tokens, attendre_portail):
    avant = len(journal_lignes())
    debut = time.monotonic()
    sorties = fonction(modele, prompts, tokens)
    duree = time.monotonic() - debut
    resultat = dict(methode=nom, appels=len(prompts), duree_s=round(duree, 2),
                    par_appel_s=round(duree / len(prompts), 3), sorties=sorties)
    if attendre_portail:
        resultat['portail_tient_jeton_apres_s'] = attendre_liberation_portail()
    resultat['evenements_jeton'] = evenements(avant)
    print(json.dumps({k: v for k, v in resultat.items() if k not in ('sorties', 'evenements_jeton')},
                     ensure_ascii=False), 'evenements:', len(resultat['evenements_jeton']), flush=True)
    return resultat


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--modele', default='llama3.2:3b')
    p.add_argument('--tokens', type=int, default=48)
    p.add_argument('--n', type=int, default=20)
    args = p.parse_args()
    prompts = (PROMPTS * 3)[:args.n]
    resultats = []

    methode_api_seq(args.modele, prompts[:1], args.tokens)
    attendre_liberation_portail()

    for nom, fonction in (('portail_cli_un_par_un', methode_cli), ('portail_api_sequentiel', methode_api_seq),
                          ('portail_api_lot', methode_api_lot)):
        methode_api_seq(args.modele, prompts[:1], args.tokens)
        resultats.append(mesurer(nom, fonction, args.modele, prompts, args.tokens, True))

    acquerir()
    with httpx.Client(timeout=600) as client:
        appel_ollama(client, args.modele, prompts[0], args.tokens)
    verrou('release', SESSION)
    resultats.append(mesurer('direct_un_jeton', methode_direct_un_jeton, args.modele, prompts, args.tokens, False))
    resultats.append(mesurer('direct_jeton_par_appel', methode_direct_jeton_par_appel, args.modele,
                             prompts[:10], args.tokens, False))

    try:
        httpx.post(f'{OLLAMA}/api/generate', json=dict(model=args.modele, keep_alive=0), timeout=30)
    except httpx.HTTPError:
        pass
    sortie = RACINE / 'benchmarks' / 'texte_methodes'
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / 'resultats.json').write_text(json.dumps(dict(
        date=time.strftime('%Y-%m-%d %H:%M'), modele=args.modele, tokens=args.tokens, resultats=resultats),
        ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
