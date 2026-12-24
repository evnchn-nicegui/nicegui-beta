# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "nicegui @ git+https://github.com/evnchn-nicegui/nicegui-beta@stream/csp",
# ]
# ///
"""An attack hidden in a comment: run it, then run it again with --off."""
import sys

from nicegui import app, ui

app.config.strict_csp = '--off' not in sys.argv


@ui.page('/')
def page():
    ui.label(f'strict_csp = {app.config.strict_csp}').classes('text-2xl font-mono')
    ui.html('Untrusted comment: nice post! <img src="data:," width=0 onerror="document.body.style.background=\'#dc2626\';'
            'document.getElementById(\'x\').innerText=\'The hidden script ran\'">', sanitize=False)
    ui.html('<b id="x" style="font-size: 22px">The hidden script was blocked</b>', sanitize=False)
    ui.input('Validated in the browser').props(''':rules="[v => v.length > 2 || 'Too short']" outlined''')
    ui.table(rows=[{'robot': 'Feldfreund'}]).add_slot('body-cell-robot', '<q-td :props="props">🤖 {{ props.value }}</q-td>')


ui.run(port=8196, show=False, reload=False)
