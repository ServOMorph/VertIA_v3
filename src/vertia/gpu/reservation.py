from __future__ import annotations

import asyncio
import logging
import time

logger = logging.getLogger(__name__)


class ReservationUi:
    """Réserve le jeton GPU tant qu'une interface est ouverte, sans charger de modèle ; le rend à sa fermeture."""

    def __init__(self, events, arbiter, preload, delai_fermeture_s=30.0, horloge=time.monotonic):
        self.events, self.arbiter, self.preload = events, arbiter, preload
        self.delai_fermeture_s = delai_fermeture_s
        self.horloge = horloge
        self.ouverte = False
        self._fermee_depuis = None
        self._reservation = None

    async def _reserver(self):
        try:
            await self.arbiter.reserver('portail : interface ouverte')
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Réservation du GPU à l'ouverture impossible ; le jeton sera pris à la première demande.")

    async def tick(self) -> bool:
        """Retourne True si la libération sur inactivité reste autorisée."""
        if self.events.subscriber_count > 0:
            self._fermee_depuis = None
            if not self.ouverte:
                self.ouverte = True
                self._reservation = asyncio.create_task(self._reserver())
            return False
        if not self.ouverte:
            return True
        if self._fermee_depuis is None:
            self._fermee_depuis = self.horloge()
        if self.horloge() - self._fermee_depuis < self.delai_fermeture_s:
            return False
        if self._reservation:
            self._reservation.cancel()
            await asyncio.gather(self._reservation, return_exceptions=True)
            self._reservation = None
        if self.arbiter.lock.locked():
            return False
        self.ouverte = False
        self._fermee_depuis = None
        await self.preload.close()
        await self.arbiter.free()
        return True
