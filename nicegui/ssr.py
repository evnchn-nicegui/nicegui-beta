"""Server-side rendering of the initial page content using the same JavaScript as the browser."""
from __future__ import annotations

import atexit
import re
from concurrent.futures import ThreadPoolExecutor
from functools import cache, lru_cache
from html import unescape
from pathlib import Path
from typing import TYPE_CHECKING, Any

import nh3
from py_mini_racer import DEFAULT_V8_FLAGS, MiniRacer, init_mini_racer

from . import core, json
from .dependencies import JsComponent
from .logging import log

if TYPE_CHECKING:
    from .client import Client

TIMEOUT = 5.0  # seconds
MAX_RETAINED_MEMORY = 100_000_000  # bytes, the engine is replaced when it holds more than this
MAX_MEMORY = 500_000_000  # bytes, rendering is stopped at this limit because V8 would kill the process at its own limit
TAILWIND_DARK_VARIANT = '@custom-variant dark (&:where(body.body--dark, body.body--dark *));'  # see index.html
SANITIZER = nh3.Cleaner(  # pylint: disable=no-member
    attributes={**nh3.ALLOWED_ATTRIBUTES,  # pylint: disable=no-member
                '*': {'class', 'dir', 'id', 'lang', 'role', 'style', 'title'}},
    link_rel=None,
)


def _read(filename: str) -> str:
    return (Path(__file__).parent / 'static' / filename).read_text(encoding='utf-8')


class _Engine:
    """A V8 context with Vue, Quasar and ``nicegui.js``."""

    def __init__(self) -> None:
        # V8 assumes a stack of 1 MB, but threads on macOS have 512 KB, so a deep recursion would kill the process
        init_mini_racer(flags=(*DEFAULT_V8_FLAGS, '--stack-size=400'), ignore_duplicate_init=True)
        with ThreadPoolExecutor(1) as executor:
            self.v8 = executor.submit(MiniRacer).result()  # would bind itself to the event loop if there was one
        self.v8.set_soft_memory_limit(MAX_RETAINED_MEMORY)
        self.v8.set_hard_memory_limit(MAX_MEMORY)
        self.loaded: set[str] = set()
        self.v8.eval(_read('ssr.js'))
        self.call('loadVue', _read('vue.esm-browser.prod.js'))
        self.v8.eval(_read('quasar.umd.prod.js'))
        self.v8.eval(_read('nicegui.js'))
        self.v8.eval(_read('utils/dynamic_properties.js').replace('export ', ''))

    def call(self, function: str, *args: Any) -> Any:
        """Call a JavaScript function with JSON-serializable arguments."""
        arguments = ', '.join(json.dumps(arg) for arg in args)
        return json.loads(str(self.v8.eval(f'JSON.stringify({function}({arguments}) ?? null)', timeout_sec=TIMEOUT)))

    def load_language(self, language: str) -> None:
        """Load a Quasar language pack unless it is already loaded."""
        if language not in self.loaded:
            self.v8.eval(_read(f'lang/{language}.umd.prod.js'))
            self.loaded.add(language)

    def load_component(self, component: JsComponent) -> None:
        """Load a Vue component unless it is already loaded."""
        if component.key not in self.loaded:
            self.call('registerComponent', component.tag, component.path.read_text(encoding='utf-8'))
            self.loaded.add(component.key)


@cache
def _get_engine() -> _Engine:
    return _Engine()


@atexit.register  # on Linux, Python sometimes hangs if it has to close V8 while it is shutting down
def _close_engine() -> None:
    if _get_engine.cache_info().currsize:
        _get_engine().v8.close()
        _get_engine.cache_clear()


@lru_cache(maxsize=100)
def _build_tailwind_css(classes: frozenset[str]) -> str:
    """Build the same style sheet as Tailwind's browser build would do for the given classes."""
    engine = _get_engine()
    engine.call('buildTailwind', _read('tailwindcss.min.js'), sorted(classes), [TAILWIND_DARK_VARIANT])
    return engine.call('getTailwindCss')  # Tailwind builds asynchronously, so the result is available after the call


def render_page(client: Client, elements: str, *, prefix: str, language: str, quasar_config: dict) -> dict[str, Any]:
    """Render the elements of a client into the context for the "index.html" template."""
    try:
        engine = _get_engine()
        for element in client.elements.values():
            if isinstance(element.component, JsComponent):
                engine.load_component(element.component)
        engine.load_language(language)
        result = engine.call('renderPage', elements, {
            'prefix': prefix,
            'config': quasar_config,
            'language': language,
            'dark': client.page.resolve_dark(),
        })
        for error in result['errors']:
            log.warning(f'Element was skipped by server-side rendering of {client.page.path}: {error}')
        html = ''.join(SANITIZER.clean(chunk) if i % 2 else chunk for i, chunk in enumerate(result['chunks']))
        css = result['css']
        if core.app.config.tailwind:
            classes = {name for value in re.findall(r' class="([^"]+)"', html) for name in unescape(value).split()}
            css += _build_tailwind_css(frozenset(classes.union(*(query['classes'] for query in result['queries']))))
        if engine.v8.was_soft_memory_limit_reached():
            _close_engine()  # e.g. Vue and nicegui.js keep every slot template they have ever seen
    except Exception:
        _close_engine()  # the context might be in an undefined state
        raise
    return {
        'html': html,
        'css': css.replace('</', r'<\/'),  # a class name like "content-['</style>']" must not end the style tag
        'dark': result['dark'],
        'body_style': result['bodyStyle'],
        'queries': json.dumps(result['queries']).replace('<', r'\u003c'),
        'stylesheets': {
            f'{prefix}{element.props["dynamic-resource-path"]}/{element.props["resource-name"]}'
            for element in client.elements.values() if 'resource-name' in element.props
        },
    }
