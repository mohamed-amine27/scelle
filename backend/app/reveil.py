"""Réveille les tâches de fond dès qu'un e-mail attend, au lieu d'attendre la minute suivante."""

import asyncio


class Reveil:
    def __init__(self) -> None:
        self.boucle: asyncio.AbstractEventLoop | None = None
        self.signal = asyncio.Event()

    def preparer(self) -> None:
        self.boucle, self.signal = asyncio.get_running_loop(), asyncio.Event()

    def sonner(self, *_: object) -> None:
        if self.boucle and self.boucle.is_running():
            self.boucle.call_soon_threadsafe(self.signal.set)

    async def attendre(self, secondes: float) -> None:
        try:
            await asyncio.wait_for(self.signal.wait(), secondes)
        except TimeoutError:
            pass
        self.signal.clear()


reveil = Reveil()
