"""Hub WebSocket: difunde ticks, eventos de sinais e bloqueios aos clientes conectados."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    @property
    def count(self) -> int:
        return len(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, messages: list[dict[str, Any]]) -> None:
        for ws in list(self._clients):
            try:
                for m in messages:
                    await ws.send_json(m)
            except Exception:  # cliente caiu: remove sem derrubar o laço
                await self.disconnect(ws)
