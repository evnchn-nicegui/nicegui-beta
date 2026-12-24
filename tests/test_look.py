from typing import Literal

import pytest

from nicegui import ui
from nicegui.testing import Screen

BLACK = 'color(xyz-d65 0 0 0)'
WHITE = 'color(xyz-d65 0.9505 1 1.089)'


@pytest.mark.parametrize('look', [None, 'modern'])
def test_look_restyles_elements_below_tailwind_classes(screen: Screen, look: Literal['modern'] | None):
    screen.ui_run_kwargs['look'] = look

    @ui.page('/')
    def page():
        ui.button('Plain')
        ui.button('Styled').classes('uppercase')

    screen.open('/')
    screen.wait_for_js('getComputedStyle(document.querySelector("button.uppercase")).textTransform', 'uppercase')
    assert screen.find_by_tag('button').value_of_css_property('text-transform') == ('none' if look else 'uppercase')


def test_modern_look_keeps_text_readable_on_any_color(screen: Screen):
    screen.ui_run_kwargs['look'] = 'modern'

    @ui.page('/')
    def page(dark: bool = False, primary: str | None = None):
        ui.colors(**({'primary': primary} if primary else {}))
        ui.dark_mode(dark)
        ui.button('Button')

    for query, background, text in [
        ('', 'rgb(31, 105, 179)', WHITE),  # colors which are left at their default follow the look ...
        ('?dark=true', 'rgb(105, 170, 230)', BLACK),
        ('?primary=yellow', 'rgb(255, 255, 0)', BLACK),  # ... and custom colors win over it
        ('?primary=yellow&dark=true', 'rgb(255, 255, 0)', BLACK),
        ('?primary=navy&dark=true', 'rgb(0, 0, 128)', WHITE),
    ]:
        screen.open(f'/{query}')
        screen.wait_for_js('getComputedStyle(document.querySelector("button")).backgroundColor', background)
        assert screen.find_by_tag('button').value_of_css_property('color') == text, query


def test_modern_look_keeps_notification_color(screen: Screen):
    screen.ui_run_kwargs['look'] = 'modern'

    @ui.page('/')
    def page():
        ui.notify('Colored', color='negative', timeout=0)
        ui.notify('Neutral', type='negative', timeout=0)  # has an icon which shows the color

    screen.open('/')
    screen.should_contain('Neutral')
    colored, neutral = screen.find_all_by_class('q-notification')
    assert colored.value_of_css_property('background-color') == 'rgba(207, 34, 46, 1)'
    assert colored.value_of_css_property('color') == WHITE
    assert neutral.value_of_css_property('background-color') == 'rgba(255, 255, 255, 1)'


def test_modern_look_adapts_text_to_colored_surfaces(screen: Screen):
    screen.ui_run_kwargs['look'] = 'modern'

    @ui.page('/')
    def page(dark: bool = False):
        ui.dark_mode(dark)
        with ui.header().style('background-color: navy'):
            ui.input('Label on navy')
        with ui.card().classes('bg-primary'):
            ui.label('White on primary').classes('text-white')
        with ui.card().props('dark'):
            ui.label('White on dark card').classes('text-white')

    for query, on_primary in [('', WHITE), ('?dark=true', BLACK)]:
        screen.open(f'/{query}')
        assert screen.find('Label on navy').value_of_css_property('color') == 'rgba(255, 255, 255, 1)'
        assert screen.find('White on primary').value_of_css_property('color') == on_primary
        assert screen.find('White on dark card').value_of_css_property('color') == 'rgba(255, 255, 255, 1)'
        assert screen.find_all_by_class('q-card')[1].value_of_css_property('background-color') == 'rgba(23, 27, 34, 1)'
