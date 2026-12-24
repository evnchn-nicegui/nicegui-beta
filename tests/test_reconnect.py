import asyncio
import threading

import pytest
from fastapi.responses import HTMLResponse
from selenium.webdriver.common.by import By

from nicegui import Client, app, core, ui
from nicegui.testing import Screen


def test_reconnecting_without_page_reload(screen: Screen):
    @ui.page('/', reconnect_timeout=3.0)
    def page():
        ui.input('Input').props('autofocus')
        ui.button('drop connection', on_click=lambda: ui.run_javascript('socket.io.engine.close()'))

    screen.open('/')
    screen.type('hello')
    initial_doc_id = screen.selenium.execute_script('return window.documentId;')

    screen.click('drop connection')
    screen.wait(2.0)

    assert screen.selenium.execute_script('return window.documentId;') == initial_doc_id
    element = screen.selenium.find_element(By.XPATH, '//*[@aria-label="Input"]')
    assert element.get_attribute('value') == 'hello', 'input should be preserved after reconnect (i.e. no page reload)'


def test_reload_when_auth_proxy_redirects(screen: Screen):
    screen.allowed_js_errors.extend([
        'WebSocket connection to', 'blocked by CORS policy', '/login - Failed to load resource',
    ])
    login_url = f'http://127.0.0.1:{screen.PORT}/login'.encode()  # different origin, like a real identity provider
    armed = threading.Event()

    class AuthProxy:
        def __init__(self, app_):
            self.app = app_

        async def __call__(self, scope, receive, send):
            if armed.is_set() and not scope.get('path', '').startswith('/login'):
                if scope['type'] == 'http':
                    await send({'type': 'http.response.start', 'status': 302, 'headers': [(b'location', login_url)]})
                    await send({'type': 'http.response.body', 'body': b''})
                    return
                if scope['type'] == 'websocket':
                    await send({'type': 'websocket.close', 'code': 1008})
                    return
            await self.app(scope, receive, send)

    app.add_middleware(AuthProxy)

    @app.get('/login')
    def login():
        return HTMLResponse('<h1>Sign in</h1>')

    @ui.page('/')
    def page():
        ui.label('Hello Page')

    screen.open('/')
    screen.should_contain('Hello Page')
    armed.set()
    screen.selenium.execute_script('window.socket.io.engine.close();')
    screen.should_contain('Sign in')


def test_reconnecting_after_ack_does_not_reload(screen: Screen):
    @ui.page('/', reconnect_timeout=3.0)
    def page():
        ui.input('Input').props('autofocus')
        label = ui.label('0')
        ui.timer(0.2, lambda: label.set_text(str(int(label.text) + 1)))

    screen.open('/')
    screen.type('hello')
    initial_document_id = screen.selenium.execute_script('return window.documentId;')

    screen.wait(4.0)  # > 3s for the periodic ack to fire and prune message 0 server-side
    assert screen.selenium.execute_script('return Number(window.nextMessageId);') > 0

    screen.selenium.execute_script('window.socket.io.engine.transport.onClose("transport close");')  # drop connection
    screen.wait(4.0)
    assert screen.selenium.execute_script('return window.socket.connected;')
    assert screen.selenium.execute_script('return window.documentId;') == initial_document_id
    assert screen.selenium.find_element(By.XPATH, '//*[@aria-label="Input"]').get_attribute('value') == 'hello'


def test_reconnect_attempt_refreshes_query_next_message_id(screen: Screen):
    @ui.page('/', reconnect_timeout=3.0)
    def page():
        label = ui.label('0')
        ui.timer(0.2, lambda: label.set_text(str(int(label.text) + 1)))

    screen.open('/')
    screen.wait(1.5)
    assert screen.selenium.execute_script('return Number(window.socket.io.opts.query.next_message_id);') == 0
    assert screen.selenium.execute_script('return Number(window.nextMessageId);') > 0

    screen.selenium.execute_script('window.socket.io.engine.transport.onClose("transport close");')
    screen.wait_for(lambda: screen.selenium.execute_script(
        'return Number(window.socket.io.opts.query.next_message_id);') > 0)


def test_stale_socket_disconnect_does_not_wedge_a_reconnected_browser(screen: Screen):
    """The server reaps the old socket only on its ping timeout, i.e. after the browser reconnected."""
    events = {'clicks': 0, 'disconnects': 0}

    @ui.page('/')
    def page():
        ui.context.client.on_disconnect(lambda: events.update(disconnects=events['disconnects'] + 1))
        ui.button('Click me', on_click=lambda: events.update(clicks=events['clicks'] + 1))

    screen.open('/')
    document_id = screen.selenium.execute_script('return window.documentId;')

    # let the browser consider the socket dead without actually closing it, so the server does not notice the disconnect
    screen.selenium.execute_script('window.staleWs = window.socket.io.engine.transport.ws;'
                                   'window.socket.io.engine.transport.onClose("transport close");')
    screen.wait_for_js('window.socket.connected', True)
    assert screen.selenium.execute_script('return window.documentId;') == document_id
    assert events['disconnects'] == 0, 'the server reaped the old socket before the browser reconnected'

    screen.selenium.execute_script('window.staleWs.close();')  # now the server reaps the stale socket
    screen.wait_for(lambda: events['disconnects'] == 1)
    screen.click('Click me')
    screen.wait_for(lambda: events['clicks'] == 1)  # the click of a reconnected browser must still reach the server


@pytest.mark.parametrize('connected', [True, False])
def test_left_page_is_dropped_despite_long_reconnect_timeout(screen: Screen, connected: bool):
    @ui.page('/', reconnect_timeout=60)
    def page():
        ui.label('Hello')

    screen.open('/')
    client_id = screen.selenium.execute_script('return window.clientId;')
    if not connected:
        screen.selenium.execute_script('window.socket.disconnect();')
        screen.wait_for(lambda: not Client.instances[client_id].has_socket_connection)
    screen.selenium.get('about:blank')
    screen.wait_for(lambda: client_id not in Client.instances)


def test_page_survives_long_outage(screen: Screen):
    @ui.page('/', reconnect_timeout=60)
    def page():
        ui.input('Input')
        ui.button('Click me', on_click=lambda: ui.notify('Still here'))

    screen.open('/')
    screen.find_by_tag('input').send_keys('hello')
    client_id = screen.selenium.execute_script('return window.clientId;')

    # entering the back/forward cache is no goodbye, because the page might come back
    screen.selenium.execute_script('''
        window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
        window.socket.disconnect();
    ''')
    screen.wait(4.0)  # longer than the 3 seconds a page is kept after the browser has left it
    assert client_id in Client.instances

    screen.selenium.execute_script('window.socket.connect();')
    screen.click('Click me')
    screen.should_contain('Still here')
    assert screen.selenium.execute_script('return window.clientId;') == client_id
    assert screen.find_by_tag('input').get_attribute('value') == 'hello'


@pytest.mark.parametrize('silent', ['server', 'socket'])
def test_connection_timeouts_reload_only_if_page_answers(screen: Screen, silent: str):
    outage = threading.Event()

    class Outage:
        def __init__(self, app_):
            self.app = app_

        async def __call__(self, scope, receive, send):
            while outage.is_set() and (silent == 'server' or 'socket.io' in scope.get('path', '')):
                await asyncio.sleep(0.1)
            await self.app(scope, receive, send)

    app.add_middleware(Outage)

    @ui.page('/', reconnect_timeout=60)
    def page():
        ui.input('Input')

    screen.open('/')
    screen.find_by_tag('input').send_keys('hello')
    document_id = screen.selenium.execute_script('return window.documentId;')
    outage.set()
    screen.selenium.execute_script('''
        window.timeouts = 0;
        window.socket.on("connect_error", (error) => (window.timeouts += error.message === "timeout"));
        window.socket.io.timeout(500).reconnectionDelay(100).reconnectionDelayMax(100);
        window.socket.io.engine.close();
    ''')

    try:
        if silent == 'server':
            screen.wait_for(lambda: screen.selenium.execute_script('return window.timeouts;') >= 4)
        else:
            screen.wait_for(lambda: screen.selenium.execute_script('return window.documentId;') != document_id)
    finally:
        outage.clear()  # otherwise the hanging requests would block the shutdown of the server
    screen.wait_for_js('window.socket?.connected', True)
    if silent == 'server':
        assert screen.selenium.execute_script('return window.documentId;') == document_id
        assert screen.find_by_tag('input').get_attribute('value') == 'hello'


def test_browser_notices_dead_connection_despite_long_reconnect_timeout(screen: Screen):
    screen.ui_run_kwargs['reconnect_timeout'] = 300

    @ui.page('/')
    def page():
        ui.label('Hello')

    screen.open('/')
    assert core.sio.eio.ping_interval + core.sio.eio.ping_timeout <= 20
