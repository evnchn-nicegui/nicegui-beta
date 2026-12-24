# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui[redis] @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/multiworker",
#     "nicegui-distributed @ git+https://github.com/evnchn-nicegui/nicegui-beta@showcase#subdirectory=nicegui-distributed",
# ]
# ///
"""One whiteboard, several NiceGUI processes.

docker run --rm -p 127.0.0.1:6379:6379 redis:alpine
uv run demos/multiworker.py 8091  # terminal 1
uv run demos/multiworker.py 8092  # terminal 2
"""
import os
import sys

from nicegui import events, ui
from nicegui_distributed import DistributedEvent

PORT = int(sys.argv[1])
COLOR = ['#5898d4', '#e8590c', '#2f9e44', '#9c36b5'][PORT % 4]

stroke = DistributedEvent[str, list[float]]('stroke')  # color, [x1, y1, x2, y2]
cleared = DistributedEvent[[]]('cleared')

lines: list[str] = []  # plain memory of this process, it is the events which keep the processes in sync


@stroke.subscribe
def remember_stroke(color: str, line: list[float]) -> None:
    x1, y1, x2, y2 = line
    lines.append(f'<path d="M{x1:.0f} {y1:.0f}L{x2:.0f} {y2:.0f}" stroke="{color}" stroke-width="7" '
                 'stroke-linecap="round" />')


cleared.subscribe(lines.clear)


@ui.page('/')
def page():
    position: list[float] = []

    def draw(e: events.MouseEventArguments) -> None:
        if e.type == 'mousedown':
            position[:] = [e.image_x, e.image_y]
        if e.type == 'mousedown' or (e.buttons == 1 and position):
            stroke.emit(COLOR, [*position, e.image_x, e.image_y])
            position[:] = [e.image_x, e.image_y]

    with ui.row(align_items='center').classes('w-[640px]'):
        ui.icon('circle', color=COLOR, size='sm')
        ui.label(f'Port {PORT}').classes('text-xl font-bold')
        ui.label(f'process {os.getpid()}').classes('text-gray-500')
        ui.space()
        ui.button('Clear', on_click=lambda: cleared.emit()).props('flat')
    board = ui.interactive_image(size=(640, 400), on_mouse=draw, events=['mousedown', 'mousemove']) \
        .classes('w-[640px] bg-gray-100 rounded-lg')

    def show() -> None:
        board.content = ''.join(lines)
    show()
    stroke.subscribe(show)
    cleared.subscribe(show)


ui.run(port=PORT, title=f'Port {PORT}', show=False, reload=False)
