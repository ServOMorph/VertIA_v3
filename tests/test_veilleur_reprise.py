import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

ORCH = Path(__file__).resolve().parent.parent / "_orchestration"
sys.path.insert(0, str(ORCH))
SPEC = importlib.util.spec_from_file_location("veilleur_reprise", ORCH / "veilleur_reprise.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def config(tmp_path, raison="pause_demandee"):
    ck = tmp_path / "projet" / "checkpoints"
    ck.mkdir(parents=True)
    (ck / "etat.json").write_text(json.dumps({"step": 10, "raison": raison}), encoding="utf-8")
    return {"creation_llm": {"cwd": str(tmp_path / "projet"), "cmd": ["y"], "match": "run_369m.py",
                             "progression": "checkpoints/log.csv"}}


def veilleur(conf, occupe=False, libre=True, actif=False, stabilite=2, horloge=lambda: 1000.0):
    appels = []

    def reprendre(c, actif, dry_run, apres_pause):
        appels.append((sorted(c), apres_pause))
        return list(c)

    v = mod.Veilleur(conf, stabilite=stabilite, occupe=lambda: occupe, libre=lambda: libre,
                     actif=lambda motif: actif, reprendre=reprendre, verifier=lambda s: appels.append(("verif", s)),
                     horloge=horloge, journal=lambda t: None)
    return v, appels


def test_relance_apres_controles_stables(tmp_path):
    v, appels = veilleur(config(tmp_path))
    assert v.controle() == []
    assert v.controle() == ["creation_llm"]
    assert appels == [(["creation_llm"], True), ("verif", "creation_llm")]


def test_aucune_relance_si_portail_occupe(tmp_path):
    v, appels = veilleur(config(tmp_path), occupe=True)
    for _ in range(5):
        assert v.controle() == []
    assert appels == []


def test_aucune_relance_si_jeton_pris(tmp_path):
    v, appels = veilleur(config(tmp_path), libre=False)
    for _ in range(5):
        v.controle()
    assert appels == []


def test_aucune_relance_si_processus_actif(tmp_path):
    v, appels = veilleur(config(tmp_path), actif=True)
    for _ in range(5):
        v.controle()
    assert appels == []


def test_aucune_relance_apres_arret_volontaire_ou_fin(tmp_path):
    for raison in ("termine", "en_cours", None):
        dossier = tmp_path / str(raison)
        v, appels = veilleur(config(dossier, raison))
        for _ in range(5):
            v.controle()
        assert appels == []


def test_renouvellement_jeton_relance(tmp_path):
    v, appels = veilleur(config(tmp_path, "renouvellement_jeton"), stabilite=1)
    assert v.controle() == ["creation_llm"]


def test_occupation_remet_le_compteur_a_zero(tmp_path):
    etat = {"occupe": False}
    conf = config(tmp_path)
    v, appels = veilleur(conf)
    v.occupe = lambda: etat["occupe"]
    v.controle()
    etat["occupe"] = True
    v.controle()
    etat["occupe"] = False
    assert v.controle() == []
    assert v.controle() == ["creation_llm"]


def test_plafond_de_relances_et_alerte(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "STATE", tmp_path / "state")
    v, appels = veilleur(config(tmp_path), stabilite=1)
    for _ in range(5):
        v.controle()
    assert sum(1 for a in appels if a[0] == "verif") == 3
    assert "VEILLEUR_STOP" in (tmp_path / "state" / "alertes.log").read_text(encoding="utf-8")


def test_plafond_libere_apres_six_heures(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "STATE", tmp_path / "state")
    t = {"v": 0.0}
    v, appels = veilleur(config(tmp_path), stabilite=1, horloge=lambda: t["v"])
    for _ in range(4):
        v.controle()
    t["v"] = 6 * 3600 + 1
    assert v.controle() == ["creation_llm"]


def test_portail_occupe_lit_la_base(tmp_path):
    db = tmp_path / "v.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE demandes (id TEXT, etat TEXT)")
    conn.execute("INSERT INTO demandes VALUES ('a', 'livre'), ('b', 'echec')")
    conn.commit()
    assert mod.portail_occupe(db) is False
    conn.execute("INSERT INTO demandes VALUES ('c', 'attente')")
    conn.commit()
    conn.close()
    assert mod.portail_occupe(db) is True
    assert mod.portail_occupe(tmp_path / "absente.db") is False


def test_base_illisible_compte_comme_occupee(tmp_path):
    db = tmp_path / "v.db"
    db.write_text("pas une base", encoding="utf-8")
    assert mod.portail_occupe(db) is True


def test_jeton_libre(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    assert mod.jeton_libre(state, lambda: 100) is True
    (state / "lock.json").write_text(json.dumps({"holder": "vertia", "expires": 200}), encoding="utf-8")
    assert mod.jeton_libre(state, lambda: 100) is False
    assert mod.jeton_libre(state, lambda: 300) is True
    (state / "hold.json").write_text("{}", encoding="utf-8")
    assert mod.jeton_libre(state, lambda: 300) is False
