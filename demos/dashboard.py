# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/dashboard",
# ]
# ///
"""Drag a tile, or resize it from its corner."""
from nicegui import app, ui


def tile(title: str, x: int, y: int, w: int, h: int, **kwargs):
    with ui.dashboard_item(x=x, y=y, w=w, h=h, **kwargs), ui.card().classes('size-full gap-1') as card:
        ui.label(title).classes('text-sm text-gray-500')
    return card


@ui.page('/')
def page():
    ui.query('body').classes('bg-slate-200')

    def save() -> None:
        app.storage.general['layout'] = dashboard.layout
        status.text = 'Saved: ' + '  '.join('{w}x{h}@{x},{y}'.format(**item) for item in dashboard.layout)

    with ui.dashboard(cell_height=70, on_change=save).classes('w-full') as dashboard:
        with tile('Yield per field', 0, 0, 8, 4):
            ui.echart({
                'grid': {'top': 10, 'bottom': 25, 'left': 30, 'right': 10},
                'xAxis': {'data': ['North', 'South', 'Barn', 'Hill', 'Creek']},
                'yAxis': {},
                'series': [{'type': 'bar', 'data': [5, 9, 3, 7, 6], 'color': '#5898d4'}],
            }).classes('w-full grow')
        with tile('Robots online', 8, 0, 4, 2, min_w=2):
            ui.label('12 / 14').classes('text-4xl')
        with tile('Battery', 8, 2, 4, 2, min_w=2):
            ui.linear_progress(0.64, show_value=False).props('size=12px rounded').classes('my-auto')
    status = ui.label('Drag a tile, or resize it from its corner').classes('font-mono text-sm')


ui.run(port=8195, show=False, reload=False)
