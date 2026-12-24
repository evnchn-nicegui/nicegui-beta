import asyncio
import random
import re

import pytest

from nicegui import app, ui
from nicegui.testing import Screen


def test_removing_outbox_loops(screen: Screen):
    @ui.page('/')
    def page():
        ui.label('Index page')

    @ui.page('/subpage', reconnect_timeout=0.1)
    def subpage():
        ui.button('Click me', on_click=lambda: ui.notify('Hello world!'))

    state = {'count': 0}
    app.timer(0.1, lambda: state.update(count=len([t for t in asyncio.all_tasks()
                                                   if t.get_name().startswith('outbox loop')])))

    screen.open('/subpage')
    screen.click('Click me')
    screen.should_contain('Hello world!')
    assert state['count'] == 1

    screen.open('/')
    screen.should_contain('Index page')
    screen.wait(0.5)  # wait for the outbox loop to finish
    assert state['count'] == 1


def test_bad_table_update_does_not_block_other_updates(screen: Screen):
    @ui.page('/')
    def page():
        table = ui.table(columns=[{'name': 'item', 'label': 'Item', 'field': 'item'}], rows=[{'item': 'Original row'}])
        label = ui.label('Original label')
        status = ui.label('Original status')

        def update_with_bad_row():
            table.rows = ['Invalid row']  # type: ignore[list-item]
            label.set_text('Same batch update')
            ui.notify('Same batch notification')

        def show_error():
            status.set_text('Table update failed')
            ui.run_javascript(f'document.title = getHtmlElement({status.id}).textContent')

        ui.on_exception(show_error)
        ui.button('Break table', on_click=update_with_bad_row)
        ui.button('Update label', on_click=lambda: label.set_text('Later label update'))
        ui.button('Repair table', on_click=lambda: table.update_rows([{'item': 'Repaired row'}]))

    screen.open('/')
    screen.should_contain('Original row')
    screen.click('Break table')
    screen.should_contain('Same batch update')
    screen.should_contain('Same batch notification')
    screen.should_contain('Original row')
    screen.assert_py_logger('ERROR', "'str' object has no attribute 'get'")
    screen.wait_for_js('document.title', 'Table update failed')

    screen.click('Update label')
    screen.should_contain('Later label update')
    screen.click('Repair table')
    screen.should_contain('Repaired row')


@pytest.mark.parametrize('on_air', [False, True])
def test_large_unchanged_props_are_not_sent_again(screen: Screen, on_air: bool):
    @ui.page('/')
    def page():
        ui.context.client.on_air = on_air  # On Air clients receive everything
        table = ui.table(rows=[{'name': f'Person {i}'} for i in range(100)])
        ui.button('Load', on_click=lambda: table.props('loading title="Loading..."'))
        ui.button('Listen', on_click=lambda: table.on('row-click', lambda: ui.notify('Row clicked')))
        ui.button('Append', on_click=lambda: table.rows.append({'name': 'New person'}))
        ui.button('Update', on_click=table.update)

    def click(text: str, *, sends_rows: bool) -> None:
        screen.selenium.execute_script('window.updates = ""')
        screen.click(text)
        screen.wait_for(lambda: screen.selenium.execute_script('return window.updates !== ""'))
        assert ('Person 42' in screen.selenium.execute_script('return window.updates')) == (sends_rows or on_air)

    screen.open('/')
    screen.selenium.execute_script(
        'window.socket.prependAny((type, data) => { if (type === "update") window.updates += JSON.stringify(data); })')
    click('Load', sends_rows=False)
    screen.should_contain('Loading...')
    click('Listen', sends_rows=False)  # makes the client remount the table
    screen.click('Person 42')
    screen.should_contain('Row clicked')
    click('Append', sends_rows=True)
    screen.should_contain('New person')
    click('Update', sends_rows=True)


@pytest.mark.parametrize('use_template', [True, False])
def test_resetting_rows_edited_in_slot(screen: Screen, use_template: bool):
    @ui.page('/')
    def page():
        table = ui.table(rows=[{'name': 'Alice'}])
        if use_template:
            table.add_slot('body-cell-name', '<td><input v-model="props.row.name" />{{ props.row.name }}</td>')
        else:
            with table.add_slot('body-cell-name'), table.cell('name'):
                ui.element('input').props(':value=props.row.name') \
                    .on('input', js_handler='(event) => { props.row.name = event.target.value; }')
                ui.element('span').props(':innerHTML=props.row.name')
        ui.button('Reset', on_click=lambda: table.rows[0].update(name='Alice'))

    screen.open('/')
    element = screen.find_by_css('td input')
    element.send_keys('!')
    screen.should_contain('Alice!')
    screen.click('Reset')
    screen.wait_for(lambda: element.get_attribute('value') == 'Alice')  # although the row has not changed on the server


def test_messages_which_cannot_be_sent_are_not_repeated(screen: Screen):
    exceptions: list[Exception] = []
    app.on_exception(exceptions.append)

    @ui.page('/', reconnect_timeout=10.0)
    def page():
        ui.button('Notify', on_click=lambda: ui.notify('Hello', extra=object()))
        ui.button('Test', on_click=lambda: ui.notify('Still working'))

    screen.open('/')
    screen.click('Notify')
    screen.wait_for(lambda: len(exceptions) == 1)
    screen.assert_py_logger('ERROR', re.compile('not JSON serializable'))
    screen.selenium.execute_script('window.socket.io.engine.close()')
    screen.wait(0.5)
    screen.wait_for(lambda: screen.selenium.execute_script('return window.socket.connected'))
    screen.click('Test')
    screen.should_contain('Still working')
    assert len(exceptions) == 1


@pytest.mark.parametrize('seed', range(3))
def test_random_changes_leave_the_client_in_sync(screen: Screen, seed: int):
    """Sending all elements in full after many random changes and lost connections must not change anything."""
    rng = random.Random(seed)
    container: ui.column
    tables: list[ui.table] = []

    def random_rows() -> list[dict]:
        return [{'id': i, 'name': str(rng.random()), 'tags': {'x': rng.choice([None, True, 1, 1.5, '1'])}}
                for i in range(rng.randrange(5))]

    def add_table() -> None:
        with container:
            tables.append(ui.table(columns=[{'name': 'name', 'label': 'Name', 'field': 'name'}], rows=random_rows()))

    def delete_table() -> None:
        if len(tables) > 1:
            tables.pop(rng.randrange(len(tables))).delete()

    def toggle_slot(table: ui.table) -> None:
        if 'top' in table.slots:
            del table.slots['top']
        else:
            table.add_slot('top', 'Template')
        table.classes(toggle='has-template')  # sends an update

    def change() -> None:
        table = rng.choice(tables)
        rng.choice([
            add_table,
            delete_table,
            table.update,
            lambda: table.props('loading'),
            lambda: table.props(remove='loading'),
            lambda: table.props.update({'title': rng.choice(['short', 'long' * 50, 'LONG' * 50])}),
            lambda: table.props.pop('title', None),
            lambda: table.props.update({'extra': rng.choice([[], {}, [1], [2], [True], None, {'a': [1, {'b': 2}]}])}),
            lambda: table.props.pop('extra', None),
            lambda: table.props.update({'extra': table.rows}),
            lambda: toggle_slot(table),
            lambda: table.classes(toggle='text-red'),
            lambda: table.style('color: red'),
            lambda: table.on('row-click', lambda: None),
            lambda: table.rows.append({'id': len(table.rows), 'name': 'new'}),
            lambda: table.rows.reverse(),
            lambda: table.rows.pop() if table.rows else None,
            lambda: table.rows[0].update(name=rng.choice('ab')) if table.rows else None,
            lambda: setattr(table, 'rows', random_rows()),
            lambda: table.add_rows(random_rows()),
            lambda: table.move(target_index=0),
            lambda: ui.run_javascript('window.socket.io.engine.close()') if rng.random() < 0.3 else None,
        ])()

    async def make_changes() -> None:
        with container:
            for _ in range(300):
                change()
                if rng.random() < 0.5:
                    await asyncio.sleep(rng.choice([0, 0, 0.001, 0.01]))
        ui.label('Changes done')

    def send_all() -> None:
        ui.update(container, *container)
        ui.notify('Everything sent')

    @ui.page('/', reconnect_timeout=10.0)
    def page():
        nonlocal container
        container = ui.column()
        add_table()
        ui.button('Change', on_click=make_changes)
        ui.button('Send all', on_click=send_all)

    def get_state() -> str:
        return screen.selenium.execute_script('''
            const sortKeys = (_, v) => v?.constructor === Object ? Object.fromEntries(Object.entries(v).sort()) : v;
            const elements = Object.entries(getElement(0).$root.elements);
            return JSON.stringify(elements.filter(([_, e]) => e.tag === "nicegui-table" || e.children), sortKeys, 1);
        ''')

    screen.open('/')
    screen.selenium.execute_script('window.socket.io.reconnectionDelay(20); window.socket.io.reconnectionDelayMax(20)')
    screen.click('Change')
    with screen.implicitly_wait(30):
        screen.should_contain('Changes done')
    screen.wait_for(lambda: screen.selenium.execute_script('return window.socket.connected'))
    screen.wait(1.0)  # for the tables to send their initial pagination and to receive the answer
    state = get_state()
    assert state.count('"nicegui-table"') == len(tables)
    screen.click('Send all')
    screen.should_contain('Everything sent')
    assert get_state() == state
