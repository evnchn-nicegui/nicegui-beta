# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/look",
# ]
# ///
"""One switch for a modern look: run it, then run it again with --classic."""
import sys

from nicegui import ui

ROBOTS = [
    {'robot': f'Feldfreund {i:02}', 'field': field, 'state': state, 'battery': battery}
    for i, (field, state, battery) in enumerate([
        ('Sugar beet north', 'Weeding', 82), ('Sugar beet south', 'Weeding', 64), ('Barn', 'Charging', 37),
        ('Onions', 'Blocked', 51), ('Pumpkins', 'Weeding', 90), ('Barn', 'Charging', 12), ('Beans', 'Weeding', 73),
        ('Potatoes', 'Weeding', 58), ('Carrots', 'Charging', 24),
    ], start=1)
]
COLUMNS = [{'name': n, 'field': n, 'label': n.title(), 'align': 'left', 'sortable': True} for n in ROBOTS[0]]
COLORS = {'Weeding': 'positive', 'Charging': 'info', 'Blocked': 'negative'}


def root():
    dark = ui.dark_mode('--dark' in sys.argv)

    with ui.dialog() as dialog, ui.card():
        ui.label('Stop all robots?').classes('text-h6')
        ui.label('They finish the current plant, lift their tools and wait where they are.')
        with ui.row().classes('w-full justify-end'):
            ui.button('Keep working', on_click=dialog.close).props('flat')
            ui.button('Stop robots', color='negative', on_click=lambda: (
                dialog.close(), ui.notify('All robots stopped', type='positive')))

    with ui.header().classes('items-center'):
        ui.icon('agriculture', size='sm')
        ui.label('Field control').classes('text-h6')
        with ui.tabs(value='Fleet'):
            for name in ['Fleet', 'Missions', 'Service']:
                ui.tab(name)
        ui.space()
        ui.button(icon='contrast', on_click=dark.toggle).props('flat round color=white')
        ui.button('Stop all', icon='front_hand', color='negative', on_click=dialog.open)

    with ui.row(wrap=False).classes('w-full max-w-6xl mx-auto items-stretch p-4'):
        with ui.table(rows=ROBOTS, columns=COLUMNS, title='Fleet', row_key='robot', selection='multiple').classes('grow') as table:
            with table.add_slot('top-right'):
                ui.input(placeholder='Search').props('dense clearable').bind_value(table, 'filter')
            table.add_slot('body-cell-state', f'''
                <q-td :props="props"><q-badge :color="({COLORS})[props.value]" :label="props.value" /></q-td>''')
            table.add_slot('body-cell-battery', '''
                <q-td :props="props">{{ props.value }} %<q-linear-progress :value="props.value / 100" /></q-td>''')

        with ui.card().classes('w-96 shrink-0'):
            ui.label('New mission').classes('text-h6')
            ui.input('Name', placeholder='Morning run').classes('w-full')
            ui.select(['Sugar beet north', 'Sugar beet south', 'Onions'], label='Field', value='Onions').classes('w-full')
            with ui.row(wrap=False).classes('w-full'):
                ui.number('Speed', value=0.4, step=0.1, suffix='m/s').classes('w-1/2')
                ui.date_input('Start', value='2027-01-04').classes('w-1/2')
            ui.toggle(['Weed', 'Hoe', 'Scan'], value='Weed')
            ui.label('Tool pressure').classes('text-subtitle2')
            ui.slider(min=0, max=100, value=70)
            ui.switch('Avoid wet soil', value=True)
            ui.checkbox('Send a photo of every row', value=True)
            with ui.row():
                ui.button('Start mission', on_click=lambda: ui.notify('Mission started', type='positive'))
                ui.button('Save draft', color=None, on_click=lambda: ui.notify('Draft saved'))


ui.run(root, look=None if '--classic' in sys.argv else 'modern', port=8123, show=False, reload=False)
