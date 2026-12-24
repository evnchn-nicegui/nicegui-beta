# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/sleep",
# ]
# ///
"""Close the lid, open it again, and your half-written text is still there. Close a tab, and it is gone from the server.

Open http://localhost:8474 in a few tabs and http://localhost:8474/server next to them.
Then let the laptop sleep (or press "Sleep"), wake it up, and finally close some tabs.
"""
import os
import time

from nicegui import Client, ui

offline_since: dict[str, float] = {}


@ui.page('/')
def report():
    client = ui.context.client
    client.on_disconnect(lambda: offline_since.update({client.id: time.time()}))
    client.on_connect(lambda: offline_since.pop(client.id, None))
    client.on_delete(lambda: offline_since.pop(client.id, None))

    with ui.card().classes('w-full max-w-md mx-auto'):
        ui.label('Site inspection').classes('text-xl font-bold')
        with ui.stepper().props('flat header-nav').classes('w-full') as stepper:
            for step in ['Roof', 'Walls', 'Cellar']:
                with ui.step(step):
                    ui.textarea(f'{step} notes').props('outlined rows=3').classes('w-full')
        with ui.row():
            ui.button('Next', on_click=stepper.next)
            ui.button('Sleep', icon='bedtime', on_click=lambda: ui.run_javascript(
                'socket.disconnect(); setTimeout(() => socket.connect(), 30000)')).props('flat')


@ui.page('/server')
def server():
    @ui.refreshable
    def tabs():
        clients = [c for c in Client.instances.values() if c.page.path == '/']
        ui.label(f'Tabs in server memory: {len(clients)}').classes('text-xl font-bold')
        for client in clients:
            with ui.row(align_items='center').classes('gap-2'):
                if client.id in offline_since:
                    ui.icon('bedtime', color='orange', size='sm')
                    ui.label(f'{client.id[:4]}: silent for {time.time() - offline_since[client.id]:.0f} s')
                else:
                    ui.icon('check_circle', color='green', size='sm')
                    ui.label(f'{client.id[:4]}: connected')

    with ui.card().classes('w-full max-w-md mx-auto'):
        tabs()
    ui.timer(0.5, tabs.refresh)


ui.run(title='Sleep well', port=int(os.environ.get('PORT', '8474')), show=False, reload=False,
       reconnect_timeout=float(os.environ.get('RECONNECT_TIMEOUT', '300')))  # five minutes instead of three seconds
