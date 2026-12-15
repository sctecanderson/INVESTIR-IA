"""Validação temporal: walk-forward com embargo (purge) para evitar vazamento de informação."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Fold:
    train: range
    test: range


def walk_forward(
    n: int, train_size: int, test_size: int, embargo: int = 0, expanding: bool = False
) -> Iterator[Fold]:
    """Janelas sempre no tempo: treino precede teste; `embargo` barras separam ambos.

    Nunca embaralha. Cada teste é posterior a todo o treino do mesmo fold.
    """
    if min(train_size, test_size) <= 0 or embargo < 0:
        raise ValueError("train_size/test_size devem ser > 0 e embargo >= 0")
    start = 0
    while True:
        train_end = start + train_size
        test_start = train_end + embargo
        test_end = test_start + test_size
        if test_end > n:
            return
        yield Fold(range(0 if expanding else start, train_end), range(test_start, test_end))
        start += test_size
