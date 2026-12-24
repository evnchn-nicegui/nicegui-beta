# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/reactive",
# ]
# ///
"""Move the sliders and change the country: everything derived follows by itself."""
import asyncio

from nicegui import binding, ui


@binding.bindable_dataclass
class Item:
    name: str
    price: float
    quantity: int


@binding.bindable_dataclass
class Shipping:
    country: str = 'Germany'
    cost: float | None = None


@ui.page('/')
def page():
    items = [Item('Espresso', 14.5, 2), Item('Filter paper', 4, 1), Item('Mug', 12, 1)]
    shipping = Shipping()

    # derived state: no bookkeeping, no active links
    subtotal = binding.computed(lambda: sum(item.price * item.quantity for item in items))
    is_free = binding.computed(lambda: subtotal.value >= 80)
    total = binding.computed(lambda: subtotal.value + (0 if is_free.value else shipping.cost or 0))
    is_ready = binding.computed(lambda: subtotal.value > 0 and (is_free.value or shipping.cost is not None))

    ui.query('.nicegui-content').classes('items-center p-8')
    with ui.row(wrap=False).classes('gap-6 items-stretch'):
        with ui.card().classes('w-96 p-6 gap-3'):
            ui.label('Your cart').classes('text-xl font-bold')
            for item in items:
                with ui.row(wrap=False).classes('w-full items-center'):
                    ui.label(item.name).classes('w-32 shrink-0')
                    ui.slider(min=0, max=9).bind_value(item, 'quantity')
                    ui.label().bind_text_from(item, 'quantity').classes('w-4 text-right')
            ui.select(['Germany', 'Hong Kong', 'Iceland'], label='Ship to') \
                .bind_value(shipping, 'country').classes('w-full')
            ui.label().bind_text_from(total, 'value', lambda value: f'Total: {value:.2f} €').classes('text-2xl font-bold')
            ui.button('Order now', on_click=lambda: ui.notify('Thank you!')).bind_enabled_from(is_ready, 'value')
        with ui.card().classes('w-96 p-6'):
            status = ui.label().classes('text-lg')
            chart = ui.echart({'legend': {'bottom': 0}, 'series': [{'type': 'pie', 'label': {'show': False}}]}) \
                .classes('w-full h-72')

    @binding.effect
    def update_chart() -> None:
        chart.options['series'][0]['data'] = [{'name': i.name, 'value': i.price * i.quantity} for i in items]

    @binding.effect
    async def fetch_quote() -> None:  # is cancelled and restarted when the country changes, ends with the page
        if is_free.value:
            status.text = 'Free shipping!'
            return
        shipping.cost = None
        status.text = f'Asking for a quote to {shipping.country}...'
        await asyncio.sleep(1)
        shipping.cost = {'Germany': 4.9, 'Hong Kong': 19, 'Iceland': 24.5}[shipping.country]
        status.text = f'Shipping to {shipping.country}: {shipping.cost:.2f} €'


ui.run(title='Reactive cart', show=False, reload=False, port=8471)
