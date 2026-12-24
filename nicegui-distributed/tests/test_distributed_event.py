"""These tests run real NiceGUI processes against a real Redis server (needs Docker)."""
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx2
import pytest

APP = Path(__file__).parent / 'app.py'


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def wait_until(condition: Callable[[], bool], timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    while not condition():
        assert time.time() < deadline, 'condition not met in time'
        time.sleep(0.05)


class Redis:

    def __init__(self) -> None:
        self.port = free_port()
        self.name = f'nicegui-distributed-test-{self.port}'

    def start(self) -> None:
        subprocess.run(['docker', 'run', '--detach', '--rm', '--name', self.name,
                        '--publish', f'127.0.0.1:{self.port}:6379', 'redis:alpine'], check=True, capture_output=True)
        wait_until(lambda: self.cli('ping') == 'PONG')

    def stop(self) -> None:
        subprocess.run(['docker', 'rm', '--force', self.name], check=False, capture_output=True)

    def cli(self, *args: str, stdin: bytes = b'') -> str:
        return subprocess.run(['docker', 'exec', '--interactive', self.name, 'redis-cli', *args],
                              check=False, capture_output=True, input=stdin).stdout.decode().strip()

    def wait_for_subscribers(self, channel: str, count: int) -> None:
        wait_until(lambda: self.cli('pubsub', 'numsub', channel).split() == [channel, str(count)])


class App:

    def __init__(self, redis: Redis, log_file: Path, **env: str) -> None:
        self.port = free_port()
        self.log_file = log_file
        inherited = {k: v for k, v in os.environ.items() if not k.startswith('PYTEST_')}  # NiceGUI looks for them
        with log_file.open('w') as f:
            self.process = subprocess.Popen(
                [sys.executable, str(APP), str(self.port)], stdout=f, stderr=f,
                env={**inherited, 'NICEGUI_REDIS_URL': f'redis://127.0.0.1:{redis.port}', **env})

    def is_up(self) -> bool:
        try:
            return self.get('/received') is not None
        except httpx2.TransportError:
            return False

    def get(self, path: str):
        return httpx2.get(f'http://127.0.0.1:{self.port}{path}', timeout=5).raise_for_status().json()

    @property
    def received(self) -> list:
        return [text for text, _ in self.get('/received')['news']]


@pytest.fixture
def redis() -> Iterator[Redis]:
    server = Redis()
    try:
        server.start()
        yield server
    finally:
        server.stop()


@pytest.fixture
def start_app(redis: Redis, tmp_path: Path) -> Iterator[Callable[..., App]]:
    apps: list[App] = []

    def start(**env: str) -> App:
        apps.append(App(redis, tmp_path / f'{len(apps)}.log', **env))
        wait_until(apps[-1].is_up)
        return apps[-1]

    try:
        yield start
    finally:
        for app in apps:
            app.process.terminate()
        for app in apps:
            app.process.wait(timeout=10)


def test_events_reach_other_processes_once_and_in_order(redis: Redis, start_app: Callable[..., App]):
    a, b, c = start_app(), start_app(), start_app()
    redis.wait_for_subscribers('nicegui:events:0', 3)

    a.get('/burst/500')
    for app in (a, b, c):
        wait_until(lambda app=app: len(app.received) >= 500)
        assert app.get('/received') == {'news': [[i, True] for i in range(500)], 'same_topic': list(range(500))}

    b.get('/emit/from a thread')
    wait_until(lambda: a.received[-1] == c.received[-1] == 'from a thread')
    assert b.received.count('from a thread') == 1


def test_call_and_emit_locally(redis: Redis, start_app: Callable[..., App]):
    a, b = start_app(), start_app()
    redis.wait_for_subscribers('nicegui:events:0', 2)

    a.get('/emit_locally/secret')
    assert a.get('/call/public') == [['secret', False], ['public', False]]
    wait_until(lambda: b.received != [])
    assert b.received == ['public']


@pytest.mark.parametrize('url_options', ['', '?decode_responses=true'])
def test_only_json_is_accepted(redis: Redis, start_app: Callable[..., App], url_options: str):
    a = start_app()
    b = start_app(NICEGUI_REDIS_URL=f'redis://127.0.0.1:{redis.port}{url_options}')
    redis.wait_for_subscribers('nicegui:events:0', 2)

    with pytest.raises(httpx2.HTTPStatusError, match='422'):
        a.get('/emit_object')
    a.get('/emit/before')
    wait_until(lambda: b.received == ['before'])
    for garbage in (b'garbage' * 10, b'\xff\xfe\x00', b'5', b'["sender", ["unhashable"], [], {}]'):
        redis.cli('-x', 'publish', 'nicegui:events:0', stdin=garbage)
    redis.wait_for_subscribers('nicegui:events:0', 2)
    a.get('/emit/after')
    wait_until(lambda: b.received == ['before', 'after'], timeout=10)
    assert 'Could not handle an event from another process' in b.log_file.read_text()


def test_apps_with_different_prefix_or_database_are_separated(redis: Redis, start_app: Callable[..., App]):
    a = start_app()
    b = start_app(NICEGUI_REDIS_KEY_PREFIX='other:')
    c = start_app(NICEGUI_REDIS_URL=f'redis://127.0.0.1:{redis.port}/1')
    for channel in ('nicegui:events:0', 'other:events:0', 'nicegui:events:1'):
        redis.wait_for_subscribers(channel, 1)

    a.get('/emit/hello')
    time.sleep(1)
    assert [a.received, b.received, c.received] == [['hello'], [], []]


def test_idle_connection_is_kept(redis: Redis, start_app: Callable[..., App]):
    start_app()
    redis.wait_for_subscribers('nicegui:events:0', 1)

    def subscriber_id() -> str:
        return redis.cli('client', 'list', 'type', 'pubsub').split(' ')[0]
    id_ = subscriber_id()
    assert id_.startswith('id=')
    time.sleep(8)  # longer than redis-py's default timeout
    assert subscriber_id() == id_


def test_unresponsive_redis_is_noticed(redis: Redis, start_app: Callable[..., App]):
    a, b = start_app(), start_app()
    redis.wait_for_subscribers('nicegui:events:0', 2)

    subprocess.run(['docker', 'pause', redis.name], check=True, capture_output=True)  # connections stay open
    wait_until(lambda: 'Redis is not reachable' in b.log_file.read_text(), timeout=20)
    subprocess.run(['docker', 'unpause', redis.name], check=True, capture_output=True)
    redis.wait_for_subscribers('nicegui:events:0', 2)
    a.get('/emit/hello')
    wait_until(lambda: b.received == ['hello'])


def test_redis_outage(redis: Redis, start_app: Callable[..., App]):
    redis.stop()
    a, b = start_app(), start_app()
    a.get('/emit/1')
    assert a.received == ['1']

    redis.start()
    redis.wait_for_subscribers('nicegui:events:0', 2)
    a.get('/emit/2')
    wait_until(lambda: b.received == ['2'])

    redis.stop()
    a.get('/emit/3')
    time.sleep(2)
    redis.start()
    redis.wait_for_subscribers('nicegui:events:0', 2)
    a.get('/emit/4')
    wait_until(lambda: b.received == ['2', '4'])
    assert a.received == ['1', '2', '3', '4']
    assert a.log_file.read_text().count('Redis is not reachable') == 2
