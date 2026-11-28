"""Soumission, reprise et livraison des demandes du portail."""

from contextlib import contextmanager
from hashlib import file_digest
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from threading import current_thread, main_thread
import time

from .projet import (ROOT, ErreurClip, copier_atomiquement, ecriture_atomique, empreinte,
                     empreinte_fichier)


ID_DEMANDE = r'[0-9a-fA-F]{32}'
ECHECS = {1, 4, 6, 7, 11}


@contextmanager
def differer_interruption():
    if current_thread() is not main_thread():
        yield
        return
    interrompu = False

    def noter_interruption(*_):
        nonlocal interrompu
        interrompu = True

    ancien = signal.signal(signal.SIGINT, noter_interruption)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, ancien)
    if interrompu:
        raise KeyboardInterrupt


def preparer_inbox(source):
    source = Path(source)
    extension = source.suffix.lower()
    if not re.fullmatch(r'\.[a-z0-9]{1,16}', extension):
        raise ErreurClip('Extension du fichier à transmettre invalide.')
    inbox = Path(os.environ.get('VERTIA_INBOX_DIR', ROOT / 'inbox'))
    digest = empreinte_fichier(source)
    destination = inbox / f'clip_{digest[:12]}{extension}'
    if not destination.is_file() or empreinte_fichier(destination) != digest:
        with source.open('rb') as fichier, ecriture_atomique(destination) as copie:
            shutil.copyfileobj(fichier, copie)
            copie.seek(0)
            if file_digest(copie, 'sha256').hexdigest() != digest:
                raise ErreurClip('Le fichier à transmettre a changé pendant sa copie.')
    return destination.name


class Portail:
    def __init__(self, *, intervalle=2, delai=1800, executer=subprocess.run, avertir=None):
        if not math.isfinite(intervalle) or intervalle < 0 or not math.isfinite(delai) or delai <= 0:
            raise ErreurClip('Intervalle ou délai de suivi invalide.')
        self.intervalle = intervalle
        self.delai = delai
        self.executer = executer
        self.avertir = avertir if avertir is not None else self._avertir

    @staticmethod
    def _avertir(message):
        print(message, file=sys.stderr)

    def appeler(self, arguments, delai):
        options = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt'
                   else {'start_new_session': True})
        try:
            return self.executer(
                [sys.executable, '-X', 'utf8', str(ROOT / 'vertia_gen.py'), *arguments],
                cwd=ROOT, env=dict(os.environ, PYTHONUNBUFFERED='1'),
                stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8',
                errors='replace', timeout=delai, **options,
            )
        except OSError:
            raise ErreurClip('Impossible d’exécuter le client du portail.', 9) from None

    def soumettre(self, projet, cle, signature, capacite, params, relatif, essais, delai):
        arguments = [capacite, '--session', 'vertia', '--sans-attente', '--essais', str(essais),
                     '--timeout', str(delai)]
        for nom, valeur in params.items():
            arguments.extend(('--param', f'{nom}={json.dumps(valeur, ensure_ascii=False, allow_nan=False)}'))
        with differer_interruption():
            projet.demandes[cle] = {'empreinte': signature, 'id': None, 'destination': relatif,
                                    'soumis_a': time.time()}
            projet.sauver()
            try:
                resultat = self.appeler(arguments, delai)
                code, stderr = resultat.returncode, resultat.stderr
            except subprocess.TimeoutExpired as exc:
                code = 5
                stderr = exc.stderr or b''
                if isinstance(stderr, bytes):
                    stderr = stderr.decode('utf-8', errors='replace')
            identifiant = re.search(rf'^id=({ID_DEMANDE})\r?$', stderr, re.MULTILINE)
            if identifiant:
                projet.demandes[cle]['id'] = identifiant[1]
                projet.sauver()
            elif code in {8, 10}:
                del projet.demandes[cle]
                projet.sauver()
            if code in ECHECS and identifiant:
                self.echec(projet, cle, code)
            if not identifiant:
                raise ErreurClip('Soumission sans identifiant. Vérifiez la demande avant de la relancer.',
                                 code if code not in (0, 2) else 1)
            if code not in (0, 2):
                self.echec(projet, cle, code)
        return identifiant[1]

    @staticmethod
    def echec(projet, cle, code):
        if code in ECHECS:
            del projet.demandes[cle]
            projet.sauver()
        raise ErreurClip(f'La demande du portail s’est arrêtée (code {code}).', code)

    def attendre(self, projet, cle, identifiant, limite):
        while (reste := limite - time.monotonic()) > 0:
            try:
                resultat = self.appeler(['etat', identifiant], reste)
            except subprocess.TimeoutExpired:
                break
            if resultat.returncode == 0:
                return [Path(ligne) for ligne in resultat.stdout.splitlines() if ligne.strip()]
            pause = self.intervalle
            if resultat.returncode == 1 and 'Demande annul' not in (resultat.stderr or ''):
                # Serveur occupé ou injoignable un instant : la demande existe toujours.
                pause = self.intervalle * 15
            elif resultat.returncode != 2:
                self.echec(projet, cle, resultat.returncode)
            time.sleep(min(pause, max(0, limite - time.monotonic())))
        self.echec(projet, cle, 5)

    def produire(self, projet, cle, capacite, params, relatif, *, essais=3, apres_copie=None, delai=None):
        delai = self.delai if delai is None else delai
        if type(delai) not in (int, float) or not 0 < delai <= sys.float_info.max:
            raise ErreurClip('Le délai de suivi doit être positif.')
        limite = time.monotonic() + delai
        signature = empreinte([capacite, params])
        demande = projet.demandes.get(cle)
        if demande and demande['empreinte'] == signature:
            identifiant = demande['id']
            if identifiant is None:
                raise ErreurClip('Soumission précédente sans identifiant. Vérifiez la demande, puis abandonnez-la avec « oublier ».', 1)
            if not isinstance(identifiant, str) or not re.fullmatch(ID_DEMANDE, identifiant):
                raise ErreurClip('Identifiant de demande enregistré invalide.')
        else:
            identifiant = self.soumettre(projet, cle, signature, capacite, params, relatif, essais, delai)
        sources = self.attendre(projet, cle, identifiant, limite)
        destination = projet.chemin(relatif)
        principale = next((source for source in sources if source.suffix.lower() == destination.suffix), None)
        if principale is None or any(not source.is_absolute() or not source.is_file() for source in sources):
            raise ErreurClip('Les fichiers livrés par le portail sont incomplets ou introuvables.', 1)
        demande = projet.demandes[cle]
        if 'soumis_a' in demande:
            observe = time.time()
            depose = max(source.stat().st_mtime for source in sources)
            demande['livre_a'] = depose if demande['soumis_a'] <= depose <= observe else observe
        destinations = {destination}
        copier_atomiquement(principale, destination)
        annexes = list(sources)
        annexes.remove(principale)
        for numero, source in enumerate(annexes, 1):
            cible = projet.chemin(Path(relatif).with_suffix(source.suffix.lower()))
            if cible in destinations or not source.suffix:
                cible = projet.chemin(f'.livraisons/{identifiant}/{numero}.bin')
            destinations.add(cible)
            copier_atomiquement(source, cible)
        if apres_copie is not None:
            apres_copie(destination)
        self.valider(identifiant, limite)
        del projet.demandes[cle]
        projet.sauver()
        return destination

    def valider(self, identifiant, limite):
        try:
            reste = limite - time.monotonic()
            if reste > 0:
                resultat = self.appeler(['retour', identifiant, 'valide', '--timeout', str(reste)], reste)
                if resultat.returncode == 0:
                    return
                code = resultat.returncode
            else:
                code = 5
        except subprocess.TimeoutExpired:
            code = 5
        except ErreurClip as exc:
            code = exc.code
        self.avertir(f'Retour au portail impossible pour {identifiant} (code {code}).')
