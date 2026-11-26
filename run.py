"""Lance VertIA : serveur puis ouverture de l'interface (--reload pour le développement)."""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

import uvicorn  # noqa: E402

from vertia.config import Settings  # noqa: E402


def wait_port(host: str, port: int, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.3)
    return False


def port_in_use(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=.5):
            return True
    except OSError:
        return False


def open_when_ready(url: str, host: str, port: int) -> None:
    if wait_port(host, port):
        webbrowser.open(url)
    else:
        print(f"Le serveur ne répond pas sur {url}.")


def lancer_veilleur() -> None:
    """Démarre le veilleur de reprise des entraînements (une seule instance, il survit au portail)."""
    script = ROOT / "_orchestration" / "veilleur_reprise.py"
    if not script.exists() or os.environ.get("VERTIA_SANS_VEILLEUR"):
        return
    try:
        subprocess.Popen(
            [sys.executable, str(script)], cwd=str(script.parent),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=(0x00000008 | 0x00000200 | 0x08000000) if os.name == "nt" else 0,
        )
    except OSError as exc:
        print(f"Veilleur de reprise non démarré : {exc}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Lancer VertIA")
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    rechargement = parser.add_mutually_exclusive_group()
    rechargement.add_argument("--reload", action="store_true",
                              help="activer le rechargement auto (développement ; interrompt la file)")
    rechargement.add_argument("--no-reload", action="store_true",
                              help="sans effet : le rechargement auto est désactivé par défaut")
    parser.add_argument("--headless", action="store_true", help="sans navigateur ni rechargement auto")
    args = parser.parse_args()

    if args.headless:
        os.environ.setdefault("VERTIA_PRELOAD_OLLAMA", "0")
    settings = Settings.from_env()
    if port_in_use(settings.host, settings.port):
        print(
            f"Lancement annulé : le port {settings.port} est déjà utilisé. "
            "Une ancienne instance de VertIA peut encore servir une API obsolète. "
            "Arrêtez-la avec Ctrl+C dans son terminal, puis relancez cette commande. "
            "Aucun nouveau serveur ni navigateur n’a été ouvert.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not (args.no_browser or args.headless):
        threading.Thread(
            target=open_when_ready, args=(settings.url, settings.host, settings.port), daemon=True
        ).start()
    lancer_veilleur()
    print(f"VertIA : {settings.url}  (Ctrl+C pour arrêter)")
    uvicorn.run(
        "vertia.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        reload=args.reload and not args.headless,
        reload_dirs=[str(SRC)],
        reload_includes=["*.py", "*.html", "*.css", "*.js"],
        app_dir=str(SRC),
        log_level="info",
    )


if __name__ == "__main__":
    main()
