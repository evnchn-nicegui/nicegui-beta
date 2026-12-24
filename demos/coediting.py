# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui[crdt] @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/coediting",
# ]
# ///
"""Open this page in two browsers and type in both at the same time."""
import random
from datetime import datetime

from nicegui import SharedText, ui

PEOPLE = {'Ada': '#d81b60', 'Guido': '#1e88e5', 'Grace': '#43a047', 'Alan': '#f4511e', 'Barbara': '#8e24aa'}

notes = SharedText('''# Release party

1. order pizza
2. tell everybody
''')


@ui.page('/')
def page() -> None:
    name, color = random.choice(list(PEOPLE.items()))

    def add_line() -> None:
        notes.value += f'\nPython was here at **{datetime.now():%X}**\n'

    with ui.row(align_items='center').classes('w-full'):
        ui.label(f'You are {name}').classes('text-xl')
        ui.space()
        ui.label().bind_text_from(notes, 'value', lambda text: f'{len(text.split())} words')
        ui.button('Let Python write', on_click=add_line)

    with ui.row(wrap=False).classes('w-full h-64'):
        ui.codemirror(language='Markdown', line_wrapping=True) \
            .share(notes, name=name, color=color).classes('w-1/2 h-full border')
        with ui.card().classes('w-1/2 h-full overflow-auto'):
            ui.markdown().bind_content_from(notes, 'value')


if __name__ in {'__main__', '__mp_main__'}:
    ui.run(title='Co-editing', port=8472, show=False, reload=False)
