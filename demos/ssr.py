# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui[ssr] @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/ssr",
# ]
# ///
"""Server-side rendering in NiceGUI: the same page with and without `ssr=True`.

Open http://localhost:8437/ and http://localhost:8437/without, or compare `curl` on both.
JavaScript files are delayed by 3 seconds to imitate a slow phone; set DELAY to 0 to turn this off.
"""
import asyncio
import sys

from nicegui import app, ui

DELAY = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
ROBOTS = [
    ('agriculture', 'Weeder', 'Pulls weeds row by row, day and night.', 89),
    ('grass', 'Mower', 'Mows orchards without hitting a single tree.', 59),
    ('local_shipping', 'Carrier', 'Follows you with 200 kg of apples.', 75),
]


@app.middleware('http')
async def slow_scripts(request, call_next):
    if request.url.path.endswith('.js'):
        await asyncio.sleep(DELAY)
    return await call_next(request)


def shop() -> None:
    ui.colors(primary='#166534')
    ui.query('body').classes('bg-stone-100')
    with ui.header().classes('items-center px-8 py-4'):
        ui.icon('smart_toy', size='md')
        ui.label('Rent a Field Robot').classes('text-xl font-bold')
        ui.space()
        cart = ui.button('0 robots', icon='shopping_cart').props('flat color=white')
    booked: list[str] = []

    def book(name: str) -> None:
        booked.append(name)
        cart.text = f'{len(booked)} robots'
        ui.notify(f'{name} booked')

    with ui.column().classes('w-full max-w-5xl mx-auto gap-8 py-6'):
        ui.markdown('# Robots for *your* field\n\nDelivered on Monday, **working on Tuesday**. No driver needed.')
        with ui.grid().classes('w-full grid-cols-1 md:grid-cols-3 gap-6'):
            for icon, name, text, price in ROBOTS:
                with ui.card().classes('p-6 rounded-2xl items-start hover:shadow-xl'):
                    ui.icon(icon, color='primary', size='xl')
                    ui.label(name).classes('text-2xl font-semibold')
                    ui.label(text).classes('text-stone-600')
                    with ui.row().classes('w-full items-center justify-between mt-2'):
                        ui.label(f'{price} € / day').classes('text-lg')
                        ui.button('Book', on_click=lambda name=name: book(name)).props('rounded')
        ui.table(rows=[{'Robot': name, '1 day': f'{p} €', '1 week': f'{p * 5} €', '1 month': f'{p * 16} €'}
                       for _, name, _, p in ROBOTS]).classes('w-full')


ui.page('/', title='Rent a Field Robot', ssr=True)(shop)
ui.page('/without', title='Rent a Field Robot')(shop)

ui.run(show=False, reload=False, port=int(sys.argv[1]) if len(sys.argv) > 1 else 8437)
