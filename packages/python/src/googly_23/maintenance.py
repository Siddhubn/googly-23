"""Opt-in background session recovery and event resubscription."""
import asyncio
import inspect
import secrets


class MaintainedSession:
    def __init__(self, mesh, peer, topics, on_event, endpoint):
        self.mesh, self.peer, self.topics = mesh, peer, tuple(topics)
        self.on_event, self.endpoint = on_event, endpoint
        self.ready = asyncio.Event()
        self.stopped = False
        self.error = None
        self._task = asyncio.create_task(self._run())

    async def wait_ready(self, timeout=10):
        from .mesh import MeshError
        async with asyncio.timeout(timeout):
            await self.ready.wait()
        if self.stopped:
            raise self.error or MeshError("UNAVAILABLE")
        session = self.mesh.sessions.get(self.peer)
        if not session or session.closed:
            raise MeshError("UNAVAILABLE")
        return session

    async def close(self):
        self.stopped = True
        self.ready.set()
        self._task.cancel()
        await asyncio.gather(self._task, return_exceptions=True)
        session = self.mesh.sessions.get(self.peer)
        if session:
            await session.close()

    async def _pump(self, subscription):
        try:
            async for event in subscription:
                result = self.on_event(event)
                if inspect.isawaitable(result):
                    await result
        except Exception as exc:
            self.error = exc
            self.stopped = True
            await subscription.session._abort()

    async def _run(self):
        from .mesh import MeshError
        reconnect = False
        failures = 0
        try:
            while not self.stopped and not self.mesh._closed.is_set():
                subscriptions = []
                pumps = []
                failed = False
                try:
                    session = (await self.mesh.reconnect(self.peer, endpoint=self.endpoint, timeout=10)
                        if reconnect else await self.mesh.connect(self.peer, endpoint=self.endpoint))
                    reconnect = True
                    failures = 0
                    for topic in self.topics:
                        subscriptions.append(await session.subscribe(topic))
                    pumps = [asyncio.create_task(self._pump(sub)) for sub in subscriptions]
                    self.ready.set()
                    await session.closed_event.wait()
                    self.ready.clear()
                except asyncio.CancelledError:
                    raise
                except MeshError as exc:
                    self.ready.clear()
                    if exc.code not in ("UNAVAILABLE", "TIMEOUT"):
                        self.error = exc
                        break
                    failed = True
                except (OSError, TimeoutError):
                    self.ready.clear()
                    failed = True
                except Exception as exc:
                    self.error = exc
                    break
                finally:
                    for pump in pumps:
                        pump.cancel()
                    await asyncio.gather(*pumps, return_exceptions=True)
                    await asyncio.gather(*(subscription.close() for subscription in subscriptions),
                        return_exceptions=True)
                if not self.stopped and not self.mesh._closed.is_set():
                    if failed:
                        failures += 1
                    base = min(10, .25 * 2 ** min(max(0, failures - 1), 6)) if failed else .25
                    await asyncio.sleep(base * (.75 + secrets.randbelow(501) / 1000))
        except asyncio.CancelledError:
            pass
        finally:
            self.stopped = True
            self.ready.set()
            if self.error:
                session = self.mesh.sessions.get(self.peer)
                if session:
                    await session.close()
            if self.mesh.maintained.get(self.peer) is self:
                del self.mesh.maintained[self.peer]
