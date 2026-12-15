"""Passo do simulador + laço automático. Difunde eventos pelo Hub."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import FastAPI

from app.data_providers.simulated import SimulatedProvider
from app.quant.aggregate import aggregate

log = logging.getLogger("dinho.ticker")


async def step(app: FastAPI, advance: bool = True, evaluate: bool = True) -> None:
    runner = app.state.runner
    hub = app.state.hub
    provider = runner.provider
    messages: list[dict[str, Any]] = []
    if advance and isinstance(provider, SimulatedProvider):
        provider.advance(1)
    for sym in provider.symbols():
        last = provider.candles_1m(sym)[-1:]
        if last and advance:
            prov = provider.provenance(sym)
            messages.append({"type": "tick", "symbol": sym, "candle": last[0],
                             "meta": {"source": prov.source, "mode": prov.mode.value,
                                      "quality": prov.quality.value, "asOf": prov.as_of.isoformat()} if prov else None})
        if evaluate:
            _, events = await asyncio.to_thread(runner.evaluate, sym)
            messages.extend(events)
    st = [
        {"symbol": s, "signalsAllowed": (d := runner.decision(s)).allowed, "reasons": d.reasons}
        for s in provider.symbols()
    ]
    messages.append({"type": "data_status", "status": st, "clock": provider.now().isoformat()})
    await hub.broadcast(messages)


async def run_forever(app: FastAPI) -> None:
    interval = app.state.runner.settings.sim_tick_seconds
    p = app.state.runner.provider
    while True:
        await asyncio.sleep(interval)
        try:
            if isinstance(p, SimulatedProvider) and p.exhausted:
                await step(app, advance=False, evaluate=True)  # dados param → relógio segue → bloqueio
                p.stall(int(interval))
                continue
            # avalia só no fechamento de barras de 5m (tick a cada barra de 1m)
            c1 = p.candles_1m(p.symbols()[0])[-10:]
            closes_bar = bool(aggregate(c1, 5)) and (c1[-1]["time"] + 60) % 300 == 0
            await step(app, advance=True, evaluate=closes_bar)
        except Exception:
            log.exception("falha no passo do simulador")


def start(app: FastAPI) -> asyncio.Task[None]:
    return asyncio.create_task(run_forever(app))


async def stop(task: asyncio.Task[None]) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
