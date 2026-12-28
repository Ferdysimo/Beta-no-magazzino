import asyncio

from app.core.ws_manager import ConnectionManager


class FakeSocket:
    def __init__(self, on_send=None):
        self.received = []
        self.on_send = on_send

    async def accept(self):
        pass

    async def send_json(self, message):
        if self.on_send:
            self.on_send()
        self.received.append(message)


def test_device_leaving_during_broadcast_does_not_skip_the_next_one():
    async def scenario():
        manager = ConnectionManager()
        leaving = FakeSocket()
        leaving.on_send = lambda: manager.disconnect(leaving, "grazie")
        boiler, general = FakeSocket(), FakeSocket()
        for socket in (leaving, boiler, general):
            await manager.connect(socket, "grazie")
        await manager.broadcast_to_restaurant("grazie", {"type": "order_created"})
        return boiler.received, general.received, manager.active_connections["grazie"]

    boiler_received, general_received, active = asyncio.run(scenario())
    assert len(boiler_received) == 1
    assert len(general_received) == 1
    assert len(active) == 2


def test_broken_device_is_removed_and_others_are_served():
    def fail():
        raise RuntimeError("closed")

    async def scenario():
        manager = ConnectionManager()
        broken, boiler = FakeSocket(fail), FakeSocket()
        await manager.connect(broken, "grazie")
        await manager.connect(boiler, "grazie")
        await manager.broadcast_to_restaurant("grazie", {"type": "order_created"})
        return boiler.received, manager.active_connections["grazie"], boiler

    received, active, boiler = asyncio.run(scenario())
    assert len(received) == 1
    assert active == [boiler]
