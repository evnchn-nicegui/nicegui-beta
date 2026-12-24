import asyncio
import json
import logging
import uuid
from typing import Any

import redis.asyncio as redis
from nicegui import Event, app
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

log = logging.getLogger('nicegui.distributed')

DEFAULT_URL = 'redis://localhost:6379'
TIMEOUT = 5.0  # seconds after which an unresponsive Redis server counts as unreachable
RECONNECT_INTERVAL = 1.0  # seconds


class Bus:
    """Connects the events of this process with those of other processes through Redis pub/sub.

    It uses the Redis server and the key prefix of NiceGUI's Redis storage.
    So there is no additional port or secret to protect.
    Messages are plain JSON, but whoever has access to the Redis server can fire any event with any arguments.
    """

    def __init__(self) -> None:
        self.events: dict[str, Event] = {}  # one per topic, others with the same topic share its subscribers
        self._id: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._is_reachable = True

    def start(self) -> None:
        """Start exchanging events. (Runs on app startup, i.e. only in processes which serve the app.)"""
        self._id = uuid.uuid4().hex  # not in __init__, because forked workers would share it
        self._loop = asyncio.get_running_loop()
        self._outbox: asyncio.Queue[str] = asyncio.Queue()
        self._redis = redis.from_url(app.storage.redis_url or DEFAULT_URL, socket_connect_timeout=TIMEOUT,
                                     retry=Retry(NoBackoff(), 1))  # Redis may have closed an idle connection
        db = self._redis.connection_pool.connection_kwargs.get('db', 0)  # Redis channels are shared by all databases
        self._channel = f'{app.storage.redis_key_prefix}events:{db}'
        self._tasks = [self._loop.create_task(self._send()), self._loop.create_task(self._receive())]

    async def stop(self) -> None:
        """Stop exchanging events."""
        self._loop = None
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._redis.aclose()

    def publish(self, topic: str, args: tuple, kwargs: dict[str, Any]) -> None:
        """Send an event to the other processes (a no-op while the app is not running)."""
        data = json.dumps([self._id, topic, args, kwargs])  # always, so that unsupported arguments don't go unnoticed
        if self._loop is not None:
            self._loop.call_soon_threadsafe(lambda: self._outbox.put_nowait(data))

    async def _send(self) -> None:
        while True:
            message = await self._outbox.get()
            try:
                await asyncio.wait_for(self._redis.publish(self._channel, message), TIMEOUT)
                self._is_reachable = True
            except Exception as e:
                self._report_outage(e)
                self._outbox = asyncio.Queue()  # events are about now, so don't deliver them late

    async def _receive(self) -> None:
        while True:
            try:
                async with self._redis.pubsub() as pubsub:
                    await pubsub.subscribe(self._channel)
                    while True:
                        message = await pubsub.get_message(timeout=TIMEOUT)
                        if message is None:  # nothing happened for a while, so check that Redis is still there
                            await pubsub.ping()
                            message = await pubsub.get_message(timeout=TIMEOUT)
                        if message is None:
                            raise TimeoutError('no answer')
                        if message['type'] == 'subscribe':
                            log.info('Connected to Redis')
                            self._is_reachable = True
                        elif message['type'] == 'message':
                            self._handle(message['data'])
            except Exception as e:
                self._report_outage(e)
            await asyncio.sleep(RECONNECT_INTERVAL)

    def _handle(self, data: bytes | str) -> None:
        try:
            sender, topic, args, kwargs = json.loads(data)
            if sender != self._id and topic in self.events:
                self.events[topic].emit_locally(*args, **kwargs)
        except Exception:
            log.exception('Could not handle an event from another process')

    def _report_outage(self, error: Exception) -> None:
        if self._is_reachable:
            log.warning('Redis is not reachable, so events stay within this process until it is back: %s',
                        str(error) or type(error).__name__)
        self._is_reachable = False


bus = Bus()
app.on_startup(bus.start)
app.on_shutdown(bus.stop)
