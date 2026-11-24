"""Veilleur : relance un entraînement mis en pause dès que le portail VertIA a terminé sa file.

python veilleur_reprise.py [--intervalle S] [--stabilite N] [--une-fois] [--dry-run]

Conditions de relance d'une session déclarée dans reprise.json, toutes vérifiées
pendant N contrôles consécutifs :
- aucune demande du portail en attente, active ou à refaire (data/vertia.db) ;
- jeton GPU libre (pas de lock.json valide) et pas de pause utilisateur (hold) ;
- aucun processus de la session en cours ;
- son etat.json indique une pause subie (pause_demandee ou renouvellement_jeton),
  jamais un arrêt volontaire ou une fin d'entraînement.
La relance passe par reprise_auto.reprendre (--apres-pause), puis verif_reprise.py.
Au plus 3 relances par 6 h et par session ; au-delà, alerte dans alertes.log.
Une seule instance à la fois (state/veilleur.pid).
"""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reprise_auto  # noqa: E402

STATE = reprise_auto.STATE
DB = HERE.parent / "data" / "vertia.db"
PID = STATE / "veilleur.pid"
RAISONS_REPRISE = {"pause_demandee", "renouvellement_jeton"}
ETATS_OCCUPES = ("attente", "actif", "a_refaire")
MAX_RELANCES = 3
FENETRE_S = 6 * 3600
DETACHED = 0x00000008 | 0x00000200


def portail_occupe(db=DB):
    if not Path(db).exists():
        return False
    try:
        conn = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            marques = ",".join("?" * len(ETATS_OCCUPES))
            (n,) = conn.execute(f"SELECT COUNT(*) FROM demandes WHERE etat IN ({marques})", ETATS_OCCUPES).fetchone()
        finally:
            conn.close()
        return n > 0
    except sqlite3.Error:
        return True


def jeton_libre(state=STATE, maintenant=time.time):
    if (Path(state) / "hold.json").exists():
        return False
    verrou = reprise_auto.lire(Path(state) / "lock.json", None)
    if not verrou:
        return True
    return float(verrou.get("expires", 0)) < maintenant()


def raison_pause(conf):
    progression = conf.get("progression")
    if not progression:
        return None
    etat = reprise_auto.lire(Path(conf["cwd"]) / Path(progression).parent / "etat.json", {})
    return etat.get("raison")


def a_relancer(conf, actif):
    return raison_pause(conf) in RAISONS_REPRISE and not actif(conf["match"])


def lancer_verification(session):
    script = HERE / "verif_reprise.py"
    if script.exists():
        subprocess.Popen([sys.executable, str(script), session], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=DETACHED if os.name == "nt" else 0)


def alerte(texte):
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "alertes.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {texte}\n")


class Veilleur:
    def __init__(self, config, stabilite=3, dry_run=False, occupe=portail_occupe, libre=jeton_libre,
                 actif=reprise_auto.processus_actif, reprendre=reprise_auto.reprendre,
                 verifier=lancer_verification, horloge=time.time, journal=reprise_auto.journal):
        self.config, self.stabilite, self.dry_run = config, stabilite, dry_run
        self.occupe, self.libre, self.actif = occupe, libre, actif
        self.reprendre, self.verifier, self.horloge, self.journal = reprendre, verifier, horloge, journal
        self.consecutifs = 0
        self.relances = {}
        self.alertees = set()

    def controle(self):
        candidates = {s: c for s, c in self.config.items() if raison_pause(c) in RAISONS_REPRISE}
        if not candidates or self.occupe() or not self.libre():
            self.consecutifs = 0
            return []
        candidates = {s: c for s, c in candidates.items() if not self.actif(c["match"])}
        if not candidates:
            self.consecutifs = 0
            return []
        self.consecutifs += 1
        if self.consecutifs < self.stabilite:
            return []
        self.consecutifs = 0
        maintenant = self.horloge()
        permises = {}
        for session, conf in candidates.items():
            recentes = [t for t in self.relances.get(session, []) if maintenant - t < FENETRE_S]
            self.relances[session] = recentes
            if len(recentes) >= MAX_RELANCES:
                if session not in self.alertees:
                    alerte(f"VEILLEUR_STOP {session} : {MAX_RELANCES} relances en 6 h sans entraînement durable ; relance manuelle requise")
                    self.alertees.add(session)
                continue
            permises[session] = conf
        if not permises:
            return []
        self.journal(f"veilleur : portail inactif et jeton libre, relance de {', '.join(permises)}")
        relancees = self.reprendre(permises, actif=self.actif, dry_run=self.dry_run, apres_pause=True)
        for session in relancees:
            self.relances[session].append(maintenant)
            if not self.dry_run:
                self.verifier(session)
        return relancees


def instance_active(pid_path=PID):
    try:
        pid = int(Path(pid_path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if pid == os.getpid():
        return False
    r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True)
    return "veilleur" in r.stdout.lower() or (str(pid) in r.stdout and "python" in r.stdout.lower())


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--intervalle", type=int, default=60)
    p.add_argument("--stabilite", type=int, default=3)
    p.add_argument("--une-fois", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    config = reprise_auto.lire(reprise_auto.CONFIG, {})
    veilleur = Veilleur(config, stabilite=1 if a.une_fois else a.stabilite, dry_run=a.dry_run)
    if a.une_fois:
        relancees = veilleur.controle()
        print("relances :", ", ".join(relancees) if relancees else "aucune")
        return 0
    if instance_active():
        print("veilleur deja actif")
        return 0
    STATE.mkdir(parents=True, exist_ok=True)
    PID.write_text(str(os.getpid()), encoding="utf-8")
    reprise_auto.journal(f"veilleur : demarrage pid={os.getpid()}")
    try:
        while True:
            try:
                veilleur.controle()
            except Exception as exc:
                reprise_auto.journal(f"veilleur : erreur {exc!r}")
            time.sleep(a.intervalle)
    finally:
        if PID.exists() and PID.read_text(encoding="utf-8").strip() == str(os.getpid()):
            PID.unlink()


if __name__ == "__main__":
    sys.exit(main())
