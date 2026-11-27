from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import subprocess
import time

import httpx

from vertia.engines.base import EngineError, MemoryNeeds
from vertia.engines.process import ProcessOwner


def nettoyer(texte: str) -> str:
    texte = re.sub(r'<think>.*?</think>', '', texte, flags=re.DOTALL)
    return texte.rsplit('</think>', 1)[-1].strip()


class LlamaCppEngine(ProcessOwner):
    def __init__(self, executable: Path, modele: Path, port: int, mmproj: Path | None = None,
                 ctx: int = 8192, label: str = 'LFM3', vram_mb: int = 3072,
                 client=None, launcher=subprocess.Popen):
        super().__init__(label)
        self.executable, self.modele, self.port = executable, modele, port
        self.mmproj, self.ctx = mmproj, ctx
        self.memory = MemoryNeeds(vram_mb=vram_mb, jeton_gb=3, note='LFM3 par llama.cpp')
        self.client = client if client is not None else httpx.AsyncClient(
            base_url=f'http://127.0.0.1:{port}', timeout=15, trust_env=False)
        self.launcher = launcher

    async def _statut_sante(self):
        try:
            response = await self.client.get('/health', timeout=httpx.Timeout(2, connect=0.2))
            if response.status_code == 503 or (response.status_code == 200 and response.json().get('status') == 'ok'):
                return response.status_code
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        return None

    async def health(self):
        return await self._statut_sante() == 200

    async def start(self):
        if self.stopping:
            await self.stop()
        statut = await self._statut_sante()
        if statut is not None and not self.owned():
            raise EngineError(f'{self.label} est déjà lancé hors de VertIA. Arrêtez cette instance pour réserver le GPU à VertIA.')
        if statut == 200:
            return
        if self.process is not None:
            await self.stop()
        for fichier in (self.executable, self.modele, self.mmproj):
            if fichier is not None and not fichier.is_file():
                raise EngineError(f'Fichier {self.label} manquant : {fichier.name}.')
        commande = [str(self.executable), '-m', str(self.modele), '-ngl', '99', '-c', str(self.ctx),
                    '--host', '127.0.0.1', '--port', str(self.port)]
        if self.mmproj is not None:
            commande.extend(['--mmproj', str(self.mmproj)])
        try:
            self.process = self.launcher(
                commande, cwd=self.executable.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        except OSError:
            raise EngineError(f'Démarrage de {self.label} impossible.') from None
        try:
            async with asyncio.timeout(180):
                while True:
                    pret = await self.health()
                    if not self.owned():
                        raise EngineError(f'{self.label} s’est arrêté au démarrage.')
                    if pret:
                        return
                    await asyncio.sleep(1)
        except BaseException as exc:
            await self.stop()
            if isinstance(exc, TimeoutError):
                raise EngineError(f'{self.label} indisponible après 180 secondes de démarrage.') from None
            raise

    async def free(self):
        if self.process is not None or self.stopping:
            await self.stop()
        elif await self._statut_sante() is not None:
            raise EngineError(f'{self.label} externe ne peut pas être déchargé par API. Arrêtez cette instance avant de changer de moteur.')

    async def completer(self, messages: list[dict], max_tokens: int, reflexion: bool = False,
                        temperature: float = 0.1) -> dict:
        if not self.owned():
            raise EngineError('LFM3 doit être démarré par VertIA avant la complétion.')
        corps = dict(messages=messages, temperature=temperature, max_tokens=max_tokens)
        if not reflexion:
            corps['chat_template_kwargs'] = {'enable_thinking': False}
        debut = time.monotonic()
        try:
            response = await self.client.post('/v1/chat/completions', json=corps,
                                              timeout=httpx.Timeout(15, read=300))
            response.raise_for_status()
            data = response.json()
            message = data['choices'][0]['message']
            texte = message['content']
            reflexion = message.get('reasoning_content')
            jetons = data['usage']['completion_tokens']
            if (texte is not None and not isinstance(texte, str)
                    or reflexion is not None and not isinstance(reflexion, str)
                    or type(jetons) is not int or jetons < 0):
                raise ValueError
            return dict(texte=nettoyer(texte or ''), reflexion=bool(reflexion),
                        jetons=jetons, duree_s=round(time.monotonic() - debut, 2))
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise EngineError('LFM3 indisponible ou réponse incompatible.') from None
        except asyncio.CancelledError:
            await self.stop()
            raise

    async def close(self):
        await self.stop()
        await self.client.aclose()
