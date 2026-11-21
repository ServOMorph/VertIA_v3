import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from vertia.engines.comfy_qwen import ComfyQwenEngine
from vertia.gpu.reservation import ReservationUi
from vertia.jobs.arbiter import GpuArbiter


class Horloge:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def reservation(clients=0):
    events = SimpleNamespace(subscriber_count=clients)
    arbiter = SimpleNamespace(lock=asyncio.Lock(), free=AsyncMock(), reserver=AsyncMock())
    preload = SimpleNamespace(start=MagicMock(), close=AsyncMock())
    horloge = Horloge()
    return ReservationUi(events, arbiter, preload, delai_fermeture_s=30, horloge=horloge), horloge


@pytest.mark.asyncio
async def test_sans_interface_la_liberation_sur_inactivite_reste_autorisee():
    res, _ = reservation()
    assert await res.tick() is True
    res.arbiter.reserver.assert_not_called()
    res.arbiter.free.assert_not_awaited()


@pytest.mark.asyncio
async def test_ouverture_reserve_le_jeton_sans_charger_de_modele():
    res, _ = reservation(clients=1)
    assert await res.tick() is False
    assert await res.tick() is False
    await asyncio.sleep(0)
    res.arbiter.reserver.assert_awaited_once()
    res.preload.start.assert_not_called()


@pytest.mark.asyncio
async def test_fermeture_rend_le_gpu_apres_le_delai():
    res, horloge = reservation(clients=1)
    await res.tick()
    res.events.subscriber_count = 0
    assert await res.tick() is False
    horloge.t = 29
    assert await res.tick() is False
    res.arbiter.free.assert_not_awaited()
    horloge.t = 30
    assert await res.tick() is True
    res.preload.close.assert_awaited_once()
    res.arbiter.free.assert_awaited_once()
    assert await res.tick() is True
    res.arbiter.free.assert_awaited_once()


@pytest.mark.asyncio
async def test_rechargement_de_page_dans_le_delai_garde_le_gpu():
    res, horloge = reservation(clients=1)
    await res.tick()
    await asyncio.sleep(0)
    res.events.subscriber_count = 0
    await res.tick()
    horloge.t = 10
    res.events.subscriber_count = 1
    assert await res.tick() is False
    res.events.subscriber_count = 0
    horloge.t = 35
    assert await res.tick() is False
    res.arbiter.free.assert_not_awaited()
    res.arbiter.reserver.assert_called_once()
    res.preload.start.assert_not_called()


@pytest.mark.asyncio
async def test_fermeture_attend_la_fin_du_travail_en_cours():
    res, horloge = reservation(clients=1)
    await res.tick()
    await asyncio.sleep(0)
    res.events.subscriber_count = 0
    await res.tick()
    horloge.t = 60
    async with res.arbiter.lock:
        assert await res.tick() is False
    res.arbiter.free.assert_not_awaited()
    assert await res.tick() is True
    res.arbiter.free.assert_awaited_once()


@pytest.mark.asyncio
async def test_reouverture_reserve_de_nouveau():
    res, horloge = reservation(clients=1)
    await res.tick()
    await asyncio.sleep(0)
    res.events.subscriber_count = 0
    await res.tick()
    horloge.t = 30
    await res.tick()
    res.events.subscriber_count = 1
    await res.tick()
    await asyncio.sleep(0)
    assert res.arbiter.reserver.call_count == 2
    res.preload.start.assert_not_called()


@pytest.mark.asyncio
async def test_qwen_demande_le_jeton_du_gpu_entier():
    assert ComfyQwenEngine.memory.jeton_gb == 8
    verrou = SimpleNamespace(detenu=False, acquerir=AsyncMock(), liberer=AsyncMock(), prolonger=AsyncMock())
    engine = SimpleNamespace(memory=ComfyQwenEngine.memory, start=AsyncMock(), free=AsyncMock(), reserver=AsyncMock())
    arbiter = GpuArbiter({'comfy': engine}, SimpleNamespace(check=AsyncMock()), verrou=verrou)
    await arbiter.execute('comfy', AsyncMock(return_value='ok'))
    assert verrou.acquerir.await_args.kwargs['gb'] == 8
    if arbiter._prolongation:
        arbiter._prolongation.cancel()


@pytest.mark.asyncio
async def test_fermeture_pendant_l_attente_du_jeton_annule_la_reservation():
    res, horloge = reservation(clients=1)
    async def attente(note):
        async with res.arbiter.lock:
            await asyncio.sleep(3600)
    res.arbiter.reserver = attente
    await res.tick()
    await asyncio.sleep(0)
    res.events.subscriber_count = 0
    await res.tick()
    horloge.t = 30
    assert await res.tick() is True
    res.arbiter.free.assert_awaited_once()


@pytest.mark.asyncio
async def test_arbitre_reserver_prend_le_jeton_et_le_garde_pour_la_demande_suivante():
    verrou = SimpleNamespace(detenu=False, acquerir=AsyncMock(), liberer=AsyncMock(), prolonger=AsyncMock())
    async def acquerir(note, gb):
        verrou.detenu = True
    verrou.acquerir = AsyncMock(side_effect=acquerir)
    engine = SimpleNamespace(memory=ComfyQwenEngine.memory, start=AsyncMock(), free=AsyncMock())
    arbiter = GpuArbiter({'comfy': engine}, SimpleNamespace(check=AsyncMock()), verrou=verrou)
    await arbiter.reserver('portail : interface ouverte')
    assert verrou.detenu and arbiter.active is None and arbiter._prolongation is not None
    await arbiter.reserver('portail : interface ouverte')
    assert verrou.acquerir.await_count == 1
    await arbiter.free()
    verrou.liberer.assert_awaited_once()
