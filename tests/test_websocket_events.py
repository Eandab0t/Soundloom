"""The event stream releases idle sessions promptly when a tab closes."""
import asyncio
import json

from starlette.websockets import WebSocket

from backend import events


async def test_websocket_unsubscribes_after_idle_disconnect():
    from backend.main import ws_events

    incoming = asyncio.Queue()
    outgoing = asyncio.Queue()
    socket = WebSocket({"type": "websocket"}, incoming.get, outgoing.put)
    await incoming.put({"type": "websocket.connect"})
    subscribers = list(events._subscribers)
    connection = asyncio.create_task(ws_events(socket))
    try:
        assert (await asyncio.wait_for(outgoing.get(), 1))["type"] == "websocket.accept"
        await events.emit("verification")
        assert json.loads((await asyncio.wait_for(outgoing.get(), 1))["text"])["type"] == "verification"
        await incoming.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(connection, 1)
        assert events._subscribers == subscribers
    finally:
        connection.cancel()
        await asyncio.gather(connection, return_exceptions=True)
