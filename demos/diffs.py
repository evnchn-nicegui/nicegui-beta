# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/diffs",
# ]
# ///
"""A table with 10,000 rows: watch what one click costs on the wire.

NiceGUI 4.2 sends about 1 MB for each of these clicks.
"""
import os

from nicegui import ui

COLUMNS = [{'name': key, 'label': key.capitalize(), 'field': key, 'align': 'left', 'sortable': True}
           for key in ('id', 'sensor', 'room', 'value', 'status')]
ROWS = [{'id': i, 'sensor': f'Sensor {i:05}', 'room': f'Building {i % 7}, room {i % 113}',
         'value': round((i * 37 % 1000) / 10, 1), 'status': 'ok' if i % 9 else 'check battery'}
        for i in range(10_000)]


@ui.page('/')
def page():
    ui.dark_mode(True)
    ui.colors(primary='#5898d4')

    def show_size(e) -> None:
        size = e.args['size']
        last.text = f'{size / 1000:,.1f} kB' if size >= 1000 else f'{size} bytes'
        last.classes(replace='text-5xl font-bold ' + ('text-red-400' if size > 10_000 else 'text-green-400'))
        log.push(f'{last.text:>12}   {action["name"]}')

    def do(name: str, change) -> None:
        action['name'] = name
        change()

    action = {'name': ''}
    with ui.row(wrap=False).classes('w-full max-w-6xl mx-auto gap-6 items-stretch'):
        table = ui.table(columns=COLUMNS, rows=ROWS, row_key='id', title='10,000 sensors', selection='multiple',
                         on_select=lambda e: action.update(name=f'{len(e.selection)} selected')) \
            .classes('grow h-[560px]').props('virtual-scroll')
        with ui.card().classes('w-96 shrink-0 gap-3'):
            ui.label('Size of the last table update').classes('opacity-60')
            last = ui.label('–').classes('text-5xl font-bold')
            ui.button('Toggle loading', icon='hourglass_empty', on_click=lambda: do(
                'loading toggled', lambda: table.props.set_bool('loading', not table.props.get('loading'))))
            ui.button('Change title', icon='title', on_click=lambda: do(
                'title changed', lambda: table.props.update({'title': table.props['title'] + '!'})))
            ui.button('Toggle border', icon='palette', on_click=lambda: do(
                'border toggled', lambda: table.classes(toggle='border-2 border-primary')))
            ui.button('Edit one row', icon='edit', on_click=lambda: do(
                'row edited', lambda: table.rows[0].update(status='edited')))
            log = ui.log().classes('grow w-full text-sm')

    ui.on('table_update', show_size)
    ui.run_javascript(f'''
        window.socket.prependAny((type, msg) => {{
            if (type === "update" && msg[{table.id}])
                emitEvent("table_update", {{size: JSON.stringify(msg[{table.id}]).length}});
        }});
    ''')


ui.run(title='Send only changed props', show=False, reload=False, port=int(os.environ.get('PORT', '8124')))
