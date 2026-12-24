import sys

import pytest
from selenium.webdriver import ActionChains
from selenium.webdriver.common.keys import Keys

from nicegui import SharedText, ui
from nicegui.testing import Screen

MOD_KEY = Keys.COMMAND if sys.platform == 'darwin' else Keys.CONTROL
DOCUMENT = 'getElement(document.querySelector(".nicegui-codemirror")).editor?.state.doc.toString()'


def open_tabs(screen: Screen, count: int = 2) -> None:
    for i in range(count):
        screen.switch_to(i)
        screen.open('/')
        screen.find_by_css('.cm-content[contenteditable=true]')


def type_into(screen: Screen, tab: int, *keys: str) -> None:
    screen.switch_to(tab)
    screen.find_by_class('cm-content').click()
    ActionChains(screen.selenium).send_keys(*keys).perform()


def should_be_everywhere(screen: Screen, text: SharedText, expected: str, *, tabs: int = 2) -> None:
    for i in range(tabs):
        screen.switch_to(i)
        screen.wait_for_js(DOCUMENT, expected)
    assert text.value == expected


def test_editing_together(screen: Screen):
    text = SharedText('one\ntwo')
    editors: list[ui.codemirror] = []
    changes: list[list[str]] = []

    @ui.page('/')
    def page():
        changes.append(own_changes := [])
        editor = ui.codemirror(on_change=lambda e: own_changes.append(e.value))
        editors.append(editor.share(text, name=f'User {len(editors)}'))

    open_tabs(screen)
    type_into(screen, 0, Keys.PAGE_UP, 'A')
    type_into(screen, 1, Keys.PAGE_DOWN, Keys.END, 'B')
    should_be_everywhere(screen, text, 'Aone\ntwoB')
    assert [editor.value for editor in editors] == [text.value, text.value], 'the value includes the edits of others'
    assert changes == [['one\ntwo', 'Aone\ntwo', 'Aone\ntwoB']] * 2, 'the change event reports the edits of others'
    screen.should_contain('User 0')

    editors[0].value = 'Aone!\ntwoB'
    assert editors[1].value == 'Aone!\ntwoB'
    type_into(screen, 1, 'C')
    should_be_everywhere(screen, text, 'Aone!\ntwoBC')

    screen.switch_to(2)
    screen.open('/')
    should_be_everywhere(screen, text, 'Aone!\ntwoBC', tabs=3)

    screen.switch_to(1)
    screen.should_contain('User 0')
    editors[0].delete()
    screen.should_not_contain('User 0')


def test_undo_keeps_edits_of_others(screen: Screen):
    text = SharedText()

    @ui.page('/')
    def page():
        ui.codemirror().share(text)

    open_tabs(screen)
    type_into(screen, 0, 'mine')
    screen.wait_for(lambda: text.value == 'mine')
    type_into(screen, 1, Keys.HOME, 'theirs ')
    should_be_everywhere(screen, text, 'theirs mine')

    screen.switch_to(0)
    ActionChains(screen.selenium).key_down(MOD_KEY).send_keys('z').key_up(MOD_KEY).perform()
    should_be_everywhere(screen, text, 'theirs ')


@pytest.mark.parametrize('value', [
    'the 🙃\ncafé',
    'le café\n🙂',
    '🙂🙂\ncafé',
    'the 🙂\n',
    '',
    'the\r\n🙂\rcafé',
])
def test_assigning_value(screen: Screen, value: str):
    text = SharedText('the 🙂\r\ncafé')
    assert text.value == 'the 🙂\ncafé'

    @ui.page('/')
    def page():
        ui.codemirror().share(text)

    screen.open('/')
    screen.wait_for_js(DOCUMENT, 'the 🙂\ncafé')
    text.value = value
    screen.wait_for_js(DOCUMENT, value.replace('\r\n', '\n').replace('\r', '\n'))


def test_change_handler_assigning_value(screen: Screen):
    text = SharedText()

    def convert_to_upper_case(e) -> None:
        e.sender.value = e.value.upper()

    @ui.page('/')
    def page():
        ui.codemirror(on_change=convert_to_upper_case).share(text)

    open_tabs(screen)
    type_into(screen, 1, 'abc')
    should_be_everywhere(screen, text, 'ABC')


@pytest.mark.parametrize('offline_time', [0.5, 3.0])
def test_typing_while_offline(screen: Screen, offline_time: float):
    text = SharedText('text')

    @ui.page('/', reconnect_timeout=1.5)
    def page():
        ui.codemirror().share(text)

    screen.open('/')
    screen.find_by_css('.cm-content[contenteditable=true]')
    screen.selenium.execute_script('window.not_reloaded = true; window.socket.io.engine.transport.ws.send = () => {};')
    # lost, because the browser has not noticed yet that it is offline
    type_into(screen, 0, Keys.HOME, Keys.DELETE, 'N')
    screen.selenium.execute_script(f'''
        window.socket.io.randomizationFactor(0);
        window.socket.io.reconnectionDelay({offline_time * 1000});
        window.socket.io.engine.close();
    ''')
    type_into(screen, 0, Keys.END, '?')
    text.value += '!'
    assert text.value == 'text!'
    screen.wait(offline_time)
    screen.wait_for(lambda: text.value in {'Next?!', 'Next!?'})
    screen.wait_for_js(DOCUMENT, text.value)
    assert screen.selenium.execute_script('return !window.not_reloaded') == (offline_time > 1.5)


@pytest.mark.parametrize('attribute', ['enabled', 'visible'])
def test_disabled_or_hidden_editor_is_read_only(screen: Screen, attribute: str):
    text = SharedText('text')
    editors: list[ui.codemirror] = []

    @ui.page('/')
    def page():
        editors.append(ui.codemirror().share(text))
        setattr(editors[-1], attribute, False)

    screen.open('/')
    text.value = 'new text'
    screen.wait_for_js(DOCUMENT, 'new text')

    # a manipulated browser
    screen.selenium.execute_script(
        'getElement(document.querySelector(".nicegui-codemirror")).editor.dispatch({changes: {from: 0, insert: "a "}})')
    screen.wait(0.5)
    assert text.value == 'new text'

    setattr(editors[0], attribute, True)
    screen.wait_for(lambda: text.value == 'a new text')


def test_browser_cannot_change_its_name_and_color(screen: Screen):
    text = SharedText('text')

    @ui.page('/')
    def page():
        editor = ui.codemirror()
        with pytest.raises(ValueError):
            editor.share(text, color='red; position: fixed')
        editor.share(text, name='Ada', color='rgb(1, 2, 3)')

    open_tabs(screen)
    type_into(screen, 0, 'a')
    screen.selenium.execute_script('''
        getElement(document.querySelector(".nicegui-codemirror"))._shared.awareness
            .setLocalStateField("user", {name: "Mallory", color: "red; position: fixed"});
    ''')
    type_into(screen, 0, 'b')

    screen.switch_to(1)
    screen.should_contain('Ada')
    screen.should_not_contain('Mallory')
    caret = screen.find_by_class('cm-ySelectionCaret')
    assert caret.value_of_css_property('position') == 'relative'
    assert caret.value_of_css_property('background-color') in {'rgb(1, 2, 3)', 'rgba(1, 2, 3, 1)'}


def test_lone_surrogates_are_replaced():
    text = SharedText('text')
    text.value = 'bad \ud83d'
    assert text.value == 'bad ?'


def test_pasting_more_than_the_message_size_limit(screen: Screen):
    text = SharedText()

    @ui.page('/')
    def page():
        ui.codemirror().share(text)

    screen.open('/')
    screen.find_by_css('.cm-content[contenteditable=true]')
    screen.selenium.execute_script(
        'getElement(document.querySelector(".nicegui-codemirror")).editor'
        '.dispatch({changes: {from: 0, insert: "0123456789".repeat(200000)}})')
    screen.wait_for(lambda: text.value == '0123456789' * 200_000)
