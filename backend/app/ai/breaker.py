"""Circuit breaker: após N falhas seguidas, pausa as chamadas por um tempo."""

from __future__ import annotations

from collections.abc import Callable


class Breaker:
    def __init__(self, clock: Callable[[], float], threshold: int = 3, cooldown_s: float = 60.0) -> None:
        self._clock, self._threshold, self._cooldown = clock, threshold, cooldown_s
        self.failures = 0
        self._open_until = 0.0

    @property
    def is_open(self) -> bool:
        return self._clock() < self._open_until

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self._threshold:
            self._open_until = self._clock() + self._cooldown

    def record_success(self) -> None:
        self.failures = 0
