import httpx2
import pytest
from selenium.webdriver.common.by import By

from nicegui import app, ui
from nicegui.testing import Screen


@pytest.fixture(autouse=True)
def strict_csp(nicegui_reset_globals):  # pylint: disable=unused-argument
    app.config.strict_csp = True


@pytest.mark.parametrize('strict', [True, False])
def test_scripts_in_content(screen: Screen, strict: bool):
    app.config.strict_csp = strict

    @ui.page('/')
    def page():
        ui.add_body_html('<script>window.trusted = 1</script>')
        ui.html('<img src="data:," onerror="window.injected = 1">', sanitize=False)
        ui.label('ready')

    screen.open('/')
    screen.should_contain('ready')
    screen.wait(0.5)
    assert screen.selenium.execute_script('return window.trusted') == 1
    assert screen.selenium.execute_script('return window.injected') == (None if strict else 1)
    if strict:
        screen.allowed_js_errors.append('Content Security Policy')


def test_every_response_has_its_own_nonce(screen: Screen):
    @ui.page('/')
    def page():
        ui.label('ready')

    screen.open('/')
    url = f'http://localhost:{Screen.PORT}/'
    policies = [httpx2.get(url).headers['Content-Security-Policy'] for _ in range(2)]
    assert policies[0] != policies[1]
    assert 'unsafe' not in policies[0]


def test_evaluating_strings(screen: Screen):
    results = []

    @ui.page('/')
    def page():
        async def run():
            results.append(await ui.run_javascript('1 + 1;'))
            results.append(await ui.run_javascript('const x = 3; return x;'))
            results.append(await ui.run_javascript('return await Promise.resolve(4)'))
        ui.button('Run', on_click=run)
        ui.button('Handler').on('click', js_handler='() => emit(props === undefined)', handler=lambda e: results.append(e.args))
        ui.input().props(''':rules="[v => v.length > 2 || 'Too short']"''').props('placeholder=Name')
        ui.table(rows=[{'name': 'Alice'}]).add_slot('body-cell-name', '<q-td :props="props">Hi {{ props.value }}</q-td>')
        ui.echart({'xAxis': {}, 'yAxis': {}, 'series': [], 'tooltip': {':formatter': 'p => p.name'}})

    screen.open('/')
    screen.should_contain('Hi Alice')
    screen.click('Run')
    screen.wait(1)
    screen.click('Handler')
    screen.wait(0.5)
    screen.selenium.find_element(By.XPATH, '//*[@placeholder="Name"]').send_keys('a')
    screen.should_contain('Too short')
    assert results == [2, 3, 4, True]


def test_errors_in_evaluated_strings(screen: Screen):
    @ui.page('/')
    def page():
        ui.label('ready')

    screen.open('/')
    screen.should_contain('ready')

    def thrown_by(code: str):
        return screen.selenium.execute_script('try { return ["value", eval(arguments[0])] } catch (e) { return ["error", String(e)] }', code)
    assert thrown_by('1 + 1') == ['value', 2]
    assert thrown_by('(() => { throw 0 })()') == ['error', '0']
    assert thrown_by('undefined') == ['value', None]
    assert thrown_by('missing')[0] == 'error'
    assert thrown_by('1 +')[0] == 'error'
    assert thrown_by('[eval("2 + 2"), Function("a", "return a * 2")(3)]') == ['value', [4, 6]]
