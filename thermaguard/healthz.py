"""Tiny HTTP status endpoint for containers (no extra dependencies)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable


async def serve_health(body: Callable[[], bytes], port: int) -> asyncio.Server:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(Exception):
            await reader.readline()
            data = body()
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                + f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n".encode()
                + data
            )
            await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "0.0.0.0", port)
