import sys
from html.parser import HTMLParser
from uuid import uuid4

import httpx2
import pytest

from nicegui import app, ui
from nicegui.ssr import MAX_RETAINED_MEMORY, _get_engine
from nicegui.testing import Screen, User

VOID_TAGS = {'br', 'hr', 'img', 'input'}


class AppParser(HTMLParser):
    """Collect what is inside of ``<div id="app">`` as well as all scripts of the page."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.depth = 0
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.text = ''
        self.scripts: list[str] = []
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.depth:
            self.tags.append((tag, dict(attrs)))
        if tag not in VOID_TAGS and (self.depth or ('id', 'app') in attrs):
            self.depth += 1

    def handle_endtag(self, tag: str) -> None:
        if self.depth:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.depth:
            self.text += data
        if self.lasttag == 'script':
            self.scripts.append(data)


@pytest.mark.parametrize('ssr', [True, False, None])
async def test_content_without_javascript(user: User, ssr: bool | None):
    @ui.page('/', ssr=ssr)
    def page():
        with ui.header():
            ui.label('My header')
        ui.markdown('Some **bold** text')
        ui.button('Click me')
        ui.link('More', '/more')
        ui.input('Name', value='Alice')
        ui.table(rows=[{'city': 'Paris'}])

    content = AppParser((await user.http_client.get('/')).text)
    if not ssr:
        assert not content.tags
        assert not content.text
        return
    for text in ['My header', 'bold', 'Click me', 'Name', 'Paris']:
        assert text in content.text
    tags = [tag for tag, _ in content.tags]
    assert {'header', 'main', 'strong', 'button', 'table'} <= set(tags)
    assert any(tag == 'a' and attrs['href'] == '/more' for tag, attrs in content.tags)
    assert any(tag == 'input' and attrs.get('value') == 'Alice' and 'inert' in attrs for tag, attrs in content.tags)


async def test_user_content_is_escaped(user: User):
    evil = '</textarea></style></script>"\'><img/src=x/onerror=evil()><script>evil()</script>'
    evil_html = '</div></main><b>bold</b><img src="x" onerror="evil()"><a href="javascript:evil()">link</a><script>evil()'

    @ui.page('/', ssr=True)
    def page():
        ui.colors(brand=evil)
        ui.query('body').classes(evil).style(f'color: {evil}')
        ui.label(evil)
        ui.label('class').classes(f"content-['{evil}']")
        ui.label('prop').props['title'] = evil
        ui.label('attribute').props[f'x{evil}'] = 'x'
        ui.label('style')._style['color'] = evil
        ui.button(evil)
        ui.input(evil, value=evil)
        ui.textarea(evil, value=evil)
        ui.link(evil, evil)
        ui.html(evil_html)
        ui.html(evil_html, sanitize=False)
        ui.markdown(evil)
        ui.editor(value=evil)
        ui.table(rows=[{'name': evil}]).add_slot('body-cell-name', '<q-td><b v-html="props.value"></b></q-td>')

    content = AppParser((await user.http_client.get('/')).text)
    assert not [script for script in content.scripts if script.startswith('evil')]
    assert 'script' not in [tag for tag, _ in content.tags]
    assert not [name for _, attrs in content.tags for name in attrs if name.startswith('on')]
    assert not [attrs for _, attrs in content.tags if (attrs.get('href') or '').startswith('javascript')]
    assert [attrs['title'] for _, attrs in content.tags if 'title' in attrs] == [evil]
    assert content.text.count(evil) >= 2, 'label and button should show the text literally'
    assert content.text.count('bold') == 2


async def test_pages_are_independent(user: User):
    app.colors(primary='#111111')

    @ui.page('/dark', ssr=True, dark=True)
    def dark():
        ui.colors(primary='#222222')
        ui.card().classes('p-7')

    @ui.page('/light', ssr=True)
    def light():
        ui.card().classes('p-9')

    for _ in range(2):
        html = (await user.http_client.get('/dark')).text
        assert '<body class="body--dark" style="--q-primary:#222222;' in html
        assert 'q-card--dark' in html
        assert '.p-7 {' in html and '.p-9 {' not in html

        html = (await user.http_client.get('/light')).text
        assert '<body class="body--light" style="--q-primary:#111111;' in html
        assert 'q-card--dark' not in html
        assert '.p-9 {' in html and '.p-7 {' not in html


async def test_memory_is_bounded(user: User):
    @ui.page('/', ssr=True)
    def page():
        content = f'{uuid4()}' + '<i>{{ props.value }}</i>' * 5000
        ui.table(rows=[{'name': 'Alice'}]).add_slot('body-cell-name', f'<q-td>{content}</q-td>')

    for _ in range(160):  # more than the limit in total because every request has a new template
        assert 'Alice' in AppParser((await user.http_client.get('/')).text).text
    v8 = _get_engine().v8
    v8.low_memory_notification()
    assert v8.heap_stats()['used_heap_size'] < MAX_RETAINED_MEMORY


@pytest.mark.parametrize('expression', [
    '(() => { const a = []; while (true) a.push(new Array(1e5).fill(Math.random())); })()',
    '(() => { const f = () => f(); f(); })()',
])
async def test_runaway_expression(user: User, caplog: pytest.LogCaptureFixture, expression: str):
    @ui.page('/', ssr=True)
    def page():
        ui.label().props[':title'] = expression

    @ui.page('/other', ssr=True)
    def other():
        ui.label('Hello')

    response = await user.http_client.get('/')
    assert response.status_code == 200
    caplog.clear()  # V8 stops the first expression with an error, which is logged
    assert AppParser((await user.http_client.get('/other')).text).text == 'Hello'


async def test_media_is_loaded_only_once(user: User):
    @ui.page('/', ssr=True)
    def page():
        ui.audio('/audio.mp3', autoplay=True)
        ui.video('/video.mp4', autoplay=True)
        ui.element('iframe').props('src=/frame')

    content = AppParser((await user.http_client.get('/')).text)
    media = [attrs for tag, attrs in content.tags if tag in {'audio', 'video', 'iframe'}]
    assert len(media) == 3
    assert not [attrs for attrs in media if 'src' in attrs], 'the browser would load it again when Vue mounts'


async def test_missing_package(user: User, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture):
    monkeypatch.setitem(sys.modules, 'nicegui.ssr', None)

    @ui.page('/', ssr=True)
    def page():
        ui.label('Hello')

    response = await user.http_client.get('/')
    assert response.status_code == 200
    assert not AppParser(response.text).tags
    assert 'pip install nicegui[ssr]' in caplog.text
    caplog.clear()


def test_browser_builds_the_same_content(screen: Screen):
    @ui.page('/', ssr=True)
    def page():
        with ui.header():
            ui.label('My header')
        with ui.card().classes('p-7'):
            ui.icon('home')
            ui.markdown('Some **bold** text')
            ui.input('Name', value='Alice')
            ui.select(['A', 'B'], value='A')
            ui.checkbox('Check', value=True)
            ui.slider(min=0, max=10, value=3)
            ui.table(rows=[{'city': 'Paris'}])
            with ui.expansion('More', value=True):
                ui.label('Details')
        label = ui.label('0')
        ui.button('Click me', on_click=lambda: label.set_text('clicked'))

    screen.open('/')
    server_content = AppParser(httpx2.get(f'http://localhost:{Screen.PORT}/').text)
    browser_content = AppParser(screen.selenium.page_source)
    assert 'data-v-app' in screen.selenium.page_source, 'Vue should have taken over'
    assert [(tag, attrs.get('class')) for tag, attrs in server_content.tags] == \
        [(tag, attrs.get('class')) for tag, attrs in browser_content.tags]

    screen.click('Click me')
    screen.should_contain('clicked')
