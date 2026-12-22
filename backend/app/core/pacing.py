import time


class WorkerPace:
    """Let the event loop breathe while a thread does long Python work.

    Threads share the GIL: without short pauses a long calculation slows every
    request of the Cassa, even when it runs outside the event loop.
    """

    PAUSE_SECONDS = 0.001

    def __init__(self, every: int):
        self._every = every
        self._steps = 0

    def step(self) -> None:
        self._steps += 1
        if self._steps % self._every == 0:
            time.sleep(self.PAUSE_SECONDS)
