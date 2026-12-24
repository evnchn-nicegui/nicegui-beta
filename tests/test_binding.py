import asyncio
import copy
import functools
import gc
import math
import pickle
import weakref
from collections.abc import Callable
from typing import Any

import pytest
from selenium.webdriver.common.keys import Keys

from nicegui import background_tasks, binding, ui
from nicegui.elements.sortable import Sortable
from nicegui.events import ValueChangeEventArguments
from nicegui.testing import Screen, User


class PicklableModel:
    value = binding.BindableProperty()

    def __init__(self, value: int) -> None:
        self.value = value


def test_ui_select_with_tuple_as_key(screen: Screen):
    class Model:
        selection: tuple[int, int] | None = None
    data = Model()
    options = {
        (2, 1): 'option A',
        (1, 2): 'option B',
    }
    data.selection = next(iter(options))

    @ui.page('/')
    def page():
        ui.select(options).bind_value(data, 'selection')

    screen.open('/')
    screen.should_not_contain('option B')
    element = screen.click('option A')
    screen.click_at_position(element, x=20, y=100)
    screen.should_not_contain('option A')
    screen.should_contain('option B')
    assert data.selection == (1, 2)


def test_ui_select_with_list_of_tuples(screen: Screen):
    class Model:
        selection: tuple[int, int] | None = None
    data = Model()
    options = [(1, 1), (2, 2), (3, 3)]
    data.selection = options[0]

    @ui.page('/')
    def page():
        ui.select(options).bind_value(data, 'selection')

    screen.open('/')
    screen.should_not_contain('2,2')
    element = screen.click('1,1')
    screen.click_at_position(element, x=20, y=100)
    screen.should_not_contain('1,1')
    screen.should_contain('2,2')
    assert data.selection == (2, 2)


def test_ui_select_with_list_of_lists(screen: Screen):
    class Model:
        selection: list[int] | None = None
    data = Model()
    options = [[1, 1], [2, 2], [3, 3]]
    data.selection = options[0]

    @ui.page('/')
    def page():
        ui.select(options).bind_value(data, 'selection')

    screen.open('/')
    screen.should_not_contain('2,2')
    element = screen.click('1,1')
    screen.click_at_position(element, x=20, y=100)
    screen.should_not_contain('1,1')
    screen.should_contain('2,2')
    assert data.selection == [2, 2]


def test_binding_to_input(screen: Screen):
    class Model:
        text = 'one'
    data = Model()
    element: ui.input

    @ui.page('/')
    def page():
        nonlocal element
        element = ui.input().bind_value(data, 'text')

    screen.open('/')
    screen.should_contain_input('one')
    screen.type(Keys.TAB)
    screen.type('two')
    screen.should_contain_input('two')
    screen.wait_for(lambda: data.text == 'two')
    data.text = 'three'
    screen.should_contain_input('three')
    element.set_value('four')
    screen.should_contain_input('four')
    assert data.text == 'four'
    element.value = 'five'
    screen.should_contain_input('five')
    assert data.text == 'five'


def test_binding_refresh_before_page_delivery(screen: Screen):
    state = {'count': 0}

    @ui.page('/')
    def main_page() -> None:
        ui.label().bind_text_from(state, 'count')
        state['count'] += 1

    screen.open('/')
    screen.should_contain('1')


def test_missing_target_attribute(screen: Screen):
    data: dict = {}

    @ui.page('/')
    def page():
        ui.label('Hello').bind_text_to(data)
        ui.label().bind_text_from(data, 'text', lambda text: f'{text=}')

    screen.open('/')
    screen.should_contain("text='Hello'")


def test_bindable_dataclass(screen: Screen):
    @binding.bindable_dataclass(bindable_fields=['bindable'])
    class TestClass:
        not_bindable: str = 'not_bindable_text'
        bindable: str = 'bindable_text'

    instance = TestClass()

    @ui.page('/')
    def page():
        ui.label().bind_text_from(instance, 'not_bindable')
        ui.label().bind_text_from(instance, 'bindable')

    screen.open('/')
    screen.should_contain('not_bindable_text')
    screen.should_contain('bindable_text')

    assert len(binding.bindings) == 2
    assert len(binding.active_links) == 1
    assert binding.active_links[0][1] == ('not_bindable',)  # Names are now normalized to tuples


async def test_copy_instance_with_bindable_property(user: User):
    @binding.bindable_dataclass
    class Number:
        value: int = 1

    x = Number()
    y = copy.copy(x)

    @ui.page('/')
    def page():
        ui.label().bind_text_from(x, 'value', lambda v: f'x={v}')
        assert len(binding.bindings) == 1
        assert len(binding.active_links) == 0

        ui.label().bind_text_from(y, 'value', lambda v: f'y={v}')
        assert len(binding.bindings) == 2
        assert len(binding.active_links) == 0

    await user.open('/')
    await user.should_see('x=1')
    await user.should_see('y=1')

    y.value = 2
    await user.should_see('x=1')
    await user.should_see('y=2')


def test_automatic_cleanup(screen: Screen):
    class Model:
        value = binding.BindableProperty()

        def __init__(self, value: str) -> None:
            self.value = value

    def create_model_and_label(value: str) -> tuple[weakref.ref, ui.label]:
        model = Model(value)
        label = ui.label(value).bind_text(model, 'value')
        return weakref.ref(model), label

    ref1: weakref.ref
    label1: ui.label
    ref2: weakref.ref
    label2: ui.label

    @ui.page('/')
    def page():
        nonlocal ref1, label1, ref2, label2
        ref1, label1 = create_model_and_label('first label')
        ref2, label2 = create_model_and_label('second label')

    def is_alive(ref: weakref.ref) -> bool:
        return ref() is not None

    screen.open('/')
    screen.should_contain('first label')
    screen.should_contain('second label')
    assert is_alive(ref1)
    assert is_alive(ref2)

    binding.remove([label1])
    assert not is_alive(ref1)
    assert is_alive(ref2)


def test_remove_target_keeps_remaining_target_bound(nicegui_reset_globals) -> None:
    class Model:
        value = binding.BindableProperty()

        def __init__(self) -> None:
            self.value = 'initial'

    class Target:
        text = ''

    source = Model()
    target1 = Target()
    target2 = Target()

    binding.bind_to(source, 'value', target1, 'text')
    binding.bind_to(source, 'value', target2, 'text')

    binding.remove([target1])
    source.value = 'changed'

    assert target1.text == 'initial'
    assert target2.text == 'changed'


def test_remove_source_unbinds_all_targets(nicegui_reset_globals) -> None:
    class Model:
        value = binding.BindableProperty()

        def __init__(self) -> None:
            self.value = 'initial'

    class Target:
        text = ''

    source = Model()
    target = Target()

    binding.bind_to(source, 'value', target, 'text')

    binding.remove([source])
    source.value = 'changed'

    assert target.text == 'initial'
    assert not binding.bindings
    assert not binding._binding_keys_by_object  # pylint: disable=protected-access


def test_remove_rebind_preserves_bindable_property_semantics(nicegui_reset_globals) -> None:
    class Model:
        value = binding.BindableProperty()

        def __init__(self, value: list[int]) -> None:
            self.value = value

    class Target:
        value: list[int] | None = None

    source = Model([1])
    target = Target()

    binding.bind_to(source, 'value', target, 'value', forward=list)
    assert len(binding.active_links) == 0
    assert target.value == [1]

    binding.remove([source])

    binding.bind_to(source, 'value', target, 'value', forward=list)
    source.value.append(2)
    binding._refresh_step()  # pylint: disable=protected-access

    assert len(binding.active_links) == 0
    assert target.value == [1]


def test_pickle_instance_with_bindable_property() -> None:
    model = pickle.loads(pickle.dumps(PicklableModel(42)))
    assert model.value == 42


def test_local_class_with_bindable_property_is_garbage_collected() -> None:
    def create_class() -> weakref.ref:
        class Model:
            value = binding.BindableProperty()

        model = Model()
        model.value = 1
        return weakref.ref(Model)

    ref = create_class()
    gc.collect()
    assert ref() is None


async def test_nested_propagation(user: User):
    class Demo:
        a = binding.BindableProperty()
        b = binding.BindableProperty(on_change=lambda obj, _: obj.change_a())

        def __init__(self) -> None:
            self.a = 0
            self.b = 0

        def change_a(self) -> None:
            self.a = 1
            self.a = 2

    demo = Demo()

    @ui.page('/')
    def page():
        ui.label().bind_text_from(demo, 'a', lambda a: f'a = {a}')
        ui.number().bind_value_to(demo, 'b')  # should set a to 1 and then 2

    await user.open('/')
    await user.should_see('a = 2')  # the final value of a should be 2


@pytest.mark.parametrize('element_type, kwargs, name, value', [
    (ui.table, {'rows': [], 'column_defaults': {'align': 'left'}}, 'columns', [{'name': 'a', 'field': 'a'}]),
    (ui.codemirror, {}, 'decorations', None),
    (ui.codemirror, {}, 'line_anchors', None),
    (ui.notification, {}, 'message', 42),
    (ui.notification, {}, 'timeout', None),
    (ui.notification, {}, 'timeout', 0.0021),
    (ui.notification, {}, 'timeout', float('nan')),
    (Sortable, {'element': ui.row, 'options': None, 'on_end': None, 'animation': 0.15, 'handle': None, 'group': None,
                'ghost_class': ''}, 'animation', 0.0021),
    (ui.select, {'options': [1, 2]}, 'value', 7),
    (ui.select, {'options': {1: 'a'}}, 'value', '1'),
    (ui.select, {'options': [1, 2], 'multiple': True}, 'value', [1, 7]),
    (ui.toggle, {'options': [1, 2]}, 'value', 9),
    (ui.radio, {'options': [1, 2]}, 'value', 9),
])
async def test_polled_binding_to_normalizing_setter(element_type: type, kwargs: dict, name: str, value: Any, user: User):
    updates = []

    class Element(element_type):
        def update(self) -> None:
            updates.append(name)
            super().update()

    @ui.page('/')
    def page():
        element = Element(**{key: arg() if arg is ui.row else arg for key, arg in kwargs.items()})
        binding.bind_from(element, name, {'value': value}, 'value')

    await user.open('/')
    updates.clear()
    for _ in range(3):
        binding._refresh_step()  # pylint: disable=protected-access
    assert not updates


async def test_deleting_bound_elements_during_propagation(user: User):
    @binding.bindable_dataclass
    class Model:
        value: bool = False

    model = Model()
    values_of_deleted_label: list[bool] = []

    @ui.page('/')
    def page():
        with ui.row() as row:
            ui.label().bind_text_from(model, 'value', lambda value: f'Row: {value}')
            label = ui.label()
        ui.checkbox(on_change=row.clear).bind_value_from(model, 'value')
        label.bind_text_from(model, 'value', values_of_deleted_label.append)
        ui.label().bind_text_from(model, 'value', lambda value: f'Label: {value}')

    await user.open('/')
    await user.should_see('Row: False')
    await user.should_see('Label: False')

    model.value = True
    await user.should_not_see('Row:')
    await user.should_see('Label: True')
    assert True not in values_of_deleted_label, 'a deleted element should not be updated'


async def test_changing_bound_value_during_propagation(user: User):
    @binding.bindable_dataclass
    class Model:
        value: int = 0

    model = Model()

    def limit(e: ValueChangeEventArguments):
        model.value = min(e.value, 10)

    @ui.page('/')
    def page():
        ui.number(on_change=limit).bind_value(model, 'value')
        ui.label().bind_text_from(model, 'value', lambda value: f'Label: {value}')

    await user.open('/')
    await user.should_see('Label: 0')

    model.value = 50
    await user.should_see('Label: 10')


async def test_previous_value_of_nested_assignment(user: User):
    events = []

    @ui.page('/')
    def page():
        source = ui.input(value='first', on_change=lambda e: events.append((e.value, e.previous_value)))
        target = ui.input().bind_value_from(source)
        target.on_value_change(lambda e: source.set_value('third') if e.value == 'second' else None)
        source.set_value('second')

    await user.open('/')
    assert events == [('third', 'second'), ('second', 'first')], \
        'each event should report the value replaced by its assignment, even if a handler assigns again'


def test_binding_other_dict_is_strict(screen: Screen):
    data: dict[str, str] = {}

    @ui.page('/')
    def page():
        label = ui.label()
        with pytest.raises(KeyError):
            binding.bind(label, 'text', data, 'non_existent_key', other_strict=True)

    screen.open('/')


def test_binding_object_is_strict(screen: Screen):
    class Model:
        attribute = 'existing-attribute'
    model = Model()

    @ui.page('/')
    def page():
        label = ui.label()
        with pytest.raises(AttributeError):
            binding.bind(model, 'no_attribute', label, 'no_text')

    screen.open('/')


def test_binding_dict_is_not_strict(screen: Screen):
    data: dict[str, str] = {}

    @ui.page('/')
    def page():
        label = ui.label()
        binding.bind(data, 'non_existing_key', label, 'text')  # no exception

    screen.open('/')


def test_binding_refresh_interval_none(screen: Screen):
    class Model:
        value = 0

    @ui.page('/')
    def page():
        ui.label().bind_text_from(Model, 'value', lambda value: f'Value is {value}')

    screen.ui_run_kwargs['binding_refresh_interval'] = None
    screen.open('/')
    screen.should_contain('Value is 0')
    screen.assert_py_logger(
        'WARNING', 'Starting active binding loop even though it was disabled via binding_refresh_interval=None.',
    )


@pytest.mark.parametrize('data_type', ['dict-dict', 'object-dict', 'dict-object'])
@pytest.mark.parametrize('initialize', [True, False])
async def test_nested_binding(data_type: str, initialize: bool, user: User):
    class Data:
        def __init__(self, config: dict[str, int]) -> None:
            self.config = config

    class Config:
        def __init__(self, volume: int) -> None:
            self.volume = volume

    data: Any
    if data_type == 'dict-dict':
        data = {'config': {'volume': 0}} if initialize else {}
    if data_type == 'object-dict':
        data = Data({'volume': 0} if initialize else {})
    if data_type == 'dict-object':
        data = {'config': Config(0)} if initialize else {}

    @ui.page('/')
    def page():
        ui.number('Volume', min=0, max=100, value=50).bind_value_to(data, ('config', 'volume'),
                                                                    forward=lambda v: int(v or 0))
        ui.label().bind_text_from(data, ('config', 'volume'), backward=lambda v: f'Volume: {v}%')
        with pytest.raises((KeyError, AttributeError), match=r'Could not bind non-existing'):
            ui.input().bind_value(data, ('x', 'y'), strict=True)
        with pytest.raises(AssertionError, match='cannot be empty'):
            ui.input().bind_value(data, ())
        with pytest.raises(AssertionError, match='cannot be empty'):
            ui.input().bind_value(data, '')
        with pytest.raises(AssertionError, match='must contain only strings'):
            ui.input().bind_value(data, ('valid', 123))  # type: ignore[arg-type]

    await user.open('/')
    await user.should_see('Volume: 50%')
    if data_type == 'dict-dict':
        assert data == {'config': {'volume': 50}}
    if data_type == 'object-dict':
        assert data.config == {'volume': 50}
    if data_type == 'dict-object':
        if initialize:
            assert data['config'].volume == 50
        else:
            assert data == {'config': {'volume': 50}}


async def test_nan_two_way_binding(user: User):
    changes: list[float] = []

    class Model:
        x = binding.BindableProperty(on_change=lambda _owner, value: changes.append(value))

        def __init__(self) -> None:
            self.x = 0.0

    model = Model()

    @ui.page('/')
    def page():
        ui.input().bind_value(model, 'x')

    await user.open('/')
    inp = user.find(ui.input).elements.pop()

    model.x = math.nan
    assert math.isnan(inp.value)
    assert changes == [math.nan]

    model.x = float('nan')  # a fresh NaN is not a change
    assert changes == [math.nan]

    model.x = 1.5
    assert inp.value == 1.5
    assert changes == [math.nan, 1.5]


def test_bindable_property_with_custom_attribute_name(nicegui_reset_globals) -> None:
    class CustomProperty(binding.BindableProperty):
        def __set_name__(self, owner, name: str) -> None:
            super().__set_name__(owner, name)
            self._attribute_name = f'custom_{name}'

    class Model:
        value = CustomProperty()

        def __init__(self) -> None:
            self.value = 1

    class Target:
        value = 0

    model = Model()
    target = Target()
    binding.bind_to(model, 'value', target, 'value')
    assert len(binding.active_links) == 0

    model.value = 2
    assert target.value == 2


@binding.bindable_dataclass
class Order:
    price: float = 10
    quantity: int = 2
    discount: int = 0


def test_computed(nicegui_reset_globals) -> None:
    order = Order()
    subtotal = binding.computed(lambda: order.price * order.quantity)
    total = binding.computed(lambda: subtotal.value - order.discount)
    assert total.value == 20

    order.price = 15
    order.discount = 5
    assert total.value == 25

    with pytest.raises(AttributeError, match='read-only'):
        total.value = 0


async def test_binding_ui_elements_to_computed(user: User):
    evaluations = 0

    @ui.page('/')
    def page():
        name = ui.input('Name')
        agree = ui.checkbox('Agree')

        @binding.computed
        def is_ready() -> bool:
            nonlocal evaluations
            evaluations += 1
            return bool(name.value) and agree.value

        ui.button('Submit').bind_enabled_from(is_ready, 'value')

    await user.open('/')
    button = user.find(ui.button).elements.pop()
    assert not button.enabled

    user.find('Name').type('Alice')
    user.find('Agree').click()
    assert button.enabled
    assert not binding.active_links

    name = user.find(ui.input).elements.pop()
    name.client.delete()
    evaluations = 0
    name.value = 'Bob'
    assert evaluations == 0, 'nobody is interested in the computed value anymore'


def test_diamond_dependency_is_updated_once(nicegui_reset_globals) -> None:
    order = Order()
    double = binding.computed(lambda: order.price * 2)
    triple = binding.computed(lambda: order.price * 3)
    seen = []
    binding.effect(lambda: seen.append((double.value, triple.value)))
    order.price = 20
    assert seen == [(20, 30), (40, 60)]


def test_effect_sees_consistent_bindings_and_change_handlers(nicegui_reset_globals) -> None:
    class Source:
        value = binding.BindableProperty(on_change=lambda sender, value: setattr(sender, 'square', value ** 2))
        square = binding.BindableProperty()

        def __init__(self) -> None:
            self.value = 1
            self.square = 1

    source = Source()
    target = Order()
    binding.bind_to(source, 'value', target, 'price')
    double = binding.computed(lambda: source.value * 2)
    binding.bind_to(double, 'value', target, 'quantity')
    seen = []
    binding.effect(lambda: seen.append((source.value, source.square, target.price, target.quantity)))
    source.value = 3
    assert seen == [(1, 1, 1, 2), (3, 9, 3, 6)]


def test_batch(nicegui_reset_globals) -> None:
    order = Order()
    subtotal = binding.computed(lambda: order.price * order.quantity)
    seen = []
    binding.effect(lambda: seen.append(subtotal.value))
    with binding.batch():
        order.price = 5
        order.quantity = 3
        assert subtotal.value == 15, 'reading a computed value is always up to date'
        assert seen == [20]
    assert seen == [20, 15]


def test_effect_only_runs_if_its_sources_change(nicegui_reset_globals) -> None:
    order = Order()
    is_expensive = binding.computed(lambda: order.price > 50)
    seen = []
    binding.effect(lambda: seen.append(order.discount if is_expensive.value else None))
    order.price = 20  # does not change the computed value
    order.discount = 5  # has not been read yet
    assert seen == [None]
    order.price = 100
    order.discount = 10
    assert seen == [None, 5, 10]
    order.price = 20
    order.discount = 15  # is not read anymore
    assert seen == [None, 5, 10, None]


def test_effect_reading_a_computed_value_it_has_created(nicegui_reset_globals) -> None:
    order = Order()
    seen = []
    binding.effect(lambda: seen.append(binding.computed(lambda: order.price * 2).value))
    order.price = 20
    assert seen == [20, 40]


def test_effect_changing_its_own_source(nicegui_reset_globals, caplog: pytest.LogCaptureFixture) -> None:
    order = Order()

    def limit_quantity() -> None:
        if order.quantity > 5:
            order.quantity -= 1

    binding.effect(limit_quantity)
    order.quantity = 10
    assert order.quantity == 5

    @binding.effect
    def never_settle() -> None:
        order.price += 1

    assert len(caplog.records) == 1 and 'does not settle' in caplog.records[0].message
    never_settle.dispose()
    order.quantity = 8
    assert order.quantity == 5


async def test_async_effect_changing_its_own_source(user: User, caplog: pytest.LogCaptureFixture):
    order = Order()
    runs = 0

    @ui.page('/')
    def page():
        @binding.effect
        async def never_settle() -> None:
            nonlocal runs
            runs += 1
            await asyncio.sleep(0)
            order.price += 1

    await user.open('/')
    for _ in range(100):
        await asyncio.sleep(0.05)
        if caplog.records:
            break
    assert len(caplog.records) == 1 and 'does not settle' in caplog.records[0].message
    caplog.clear()
    runs_until_error = runs
    await asyncio.sleep(0.05)
    assert runs == runs_until_error


def test_untracked(nicegui_reset_globals) -> None:
    order = Order()
    seen = []

    def update() -> None:
        with binding.untracked():
            quantity = order.quantity
        seen.append((order.price, quantity))

    binding.effect(update)
    order.quantity = 3
    order.price = 20
    assert seen == [(10, 2), (20, 3)]


def test_long_chain_of_computed_values(nicegui_reset_globals) -> None:
    order = Order()
    chain = [binding.computed(lambda: order.price)]
    for _ in range(2000):
        chain.append(binding.computed(functools.partial(lambda previous: previous.value + 1, chain[-1])))
    order.price = 0
    assert chain[-1].value == 2000


def test_exception_in_computed(nicegui_reset_globals, caplog: pytest.LogCaptureFixture) -> None:
    order = Order()
    ratio = binding.computed(lambda: order.price / order.quantity)
    seen = []
    binding.effect(lambda: seen.append(ratio.value))
    order.quantity = 0  # does not raise, because this line is not to blame
    assert [record.message for record in caplog.records] == ['division by zero']
    with pytest.raises(ZeroDivisionError):
        _ = ratio.value
    order.quantity = 2
    assert ratio.value == 5
    assert seen == [5, 5]


@pytest.mark.parametrize('deletion_method', ['clear', 'delete', 'client'])
async def test_effect_ends_with_its_ui_element(user: User, deletion_method: str):
    order = Order()
    seen = []
    references: list[weakref.ref] = []

    @ui.page('/')
    def page():
        with ui.column().mark('container'):
            model = Order()
            subtotal = binding.computed(lambda: model.price * order.quantity)
            references.extend([weakref.ref(model), weakref.ref(subtotal)])
            ui.label().bind_text_from(subtotal, 'value')
            binding.effect(lambda: seen.append(subtotal.value))

    await user.open('/')
    assert seen == [20]
    order.quantity = 3
    assert seen == [20, 30]
    await user.should_see('30')

    container = user.find('container').elements.pop()
    if deletion_method == 'clear':
        container.clear()
    elif deletion_method == 'delete':
        container.delete()
    else:
        container.client.delete()
    order.quantity = 4
    assert seen == [20, 30]
    del container
    gc.collect()
    assert [reference() for reference in references] == [None, None]


async def test_effect_belongs_to_the_client_that_created_it(user: User, create_user):
    order = Order()

    @ui.page('/')
    def page():
        binding.effect(lambda: ui.notify(f'Price: {order.price}'))
        ui.button('Increase', on_click=lambda: setattr(order, 'price', order.price + 1))

    other = create_user()
    await user.open('/')
    await other.open('/')
    user.find('Increase').click()
    assert user.notify.messages == ['Price: 10', 'Price: 11']
    assert other.notify.messages == ['Price: 10', 'Price: 11']


@pytest.mark.parametrize('inside_container', [False, True])
async def test_effect_creating_ui_elements(user: User, inside_container: bool):
    order = Order()
    runs = 0

    @ui.page('/')
    def page():
        image = ui.interactive_image()
        container = ui.column()

        def show_inputs() -> None:
            nonlocal runs
            runs += 1
            image.add_layer().content += '<circle />'
            container.clear()
            with container:
                ui.toggle(['A', 'B'], value='A')
                for i in range(order.quantity):
                    ui.number(f'Price {i}').bind_value(order, 'price')

        with container if inside_container else ui.row():
            binding.effect(show_inputs)

    await user.open('/')
    await user.should_see('Price 1')
    # neither the new elements nor their bindings trigger the effect
    user.find('Price 1').type('5')
    user.find(ui.toggle).elements.pop().value = 'B'
    user.find(ui.interactive_image).elements.pop().source = 'image.png'
    assert runs == 1
    order.quantity = 3
    await user.should_see('Price 2')
    assert runs == 2


async def test_effect_updating_a_dependent_select(user: User):
    cities = {'Germany': ['Berlin', 'Bonn'], 'Iceland': ['Reykjavik', 'Akureyri']}

    @ui.page('/')
    def page():
        country = ui.select(list(cities), value='Germany').mark('country')
        city = ui.select(cities['Germany']).mark('city')

        @binding.effect
        def update_city() -> None:
            options = cities[country.value]
            city.set_options(options, value=options[0])

    await user.open('/')
    city = user.find(kind=ui.select, marker='city').elements.pop()
    user.find('city').click()
    user.find('Bonn').click()
    assert city.value == 'Bonn', 'the effect must not run again and reset the selection'
    user.find('country').click()
    user.find('Iceland').click()
    assert city.value == 'Reykjavik'


def _add_step(stepper: ui.stepper) -> None:
    with stepper:
        ui.step('A')


def _add_slide(carousel: ui.carousel) -> None:
    with carousel:
        ui.carousel_slide('A')


@pytest.mark.parametrize('create, modify, new_value', [
    pytest.param(lambda: ui.radio(['A', 'B']), lambda e: e.set_options(['B', 'C']), 'C', id='options'),
    pytest.param(lambda: ui.number(value=1), lambda e: setattr(e, 'max', 10), 2, id='number.max'),
    pytest.param(lambda: ui.number(value=1), lambda e: setattr(e, 'format', '%.2f'), 2, id='number.format'),
    pytest.param(lambda: ui.slider(min=0, max=5, value=1), lambda e: setattr(e, 'min', 1), 2, id='slider.min'),
    pytest.param(lambda: ui.slider(min=0, max=5, value=1), lambda e: setattr(e, 'max', 10), 2, id='slider.max'),
    pytest.param(ui.input, lambda e: setattr(e, 'validation', {
                 'Too long': lambda v: len(v) < 3}), 'x', id='validation'),
    pytest.param(ui.color_input, lambda e: e.open_picker(), '#fff', id='open_picker'),
    pytest.param(ui.menu, lambda e: e.toggle(), False, id='menu'),
    pytest.param(ui.dropdown_button, lambda e: e.toggle(), False, id='dropdown_button'),
    pytest.param(lambda: ui.fab('add'), lambda e: e.toggle(), False, id='fab'),
    pytest.param(lambda: ui.header(value=False), lambda e: e.toggle(), False, id='header'),
    pytest.param(lambda: ui.footer(value=False), lambda e: e.toggle(), False, id='footer'),
    pytest.param(lambda: ui.left_drawer(value=False), lambda e: e.toggle(), False, id='drawer'),
    pytest.param(lambda: ui.dark_mode(False), lambda e: e.toggle(), False, id='dark_mode'),
    pytest.param(ui.fullscreen, lambda e: e.toggle(), False, id='fullscreen'),
    pytest.param(ui.stepper, _add_step, 'B', id='step'),
    pytest.param(ui.carousel, _add_slide, 'B', id='slide'),
])
async def test_effect_does_not_depend_on_elements_it_modifies(user: User, caplog: pytest.LogCaptureFixture,
                                                              create: Callable, modify: Callable, new_value: Any):
    order = Order()
    runs = 0
    element: Any = None

    @ui.page('/')
    def page():
        nonlocal element
        element = create()

        @binding.effect
        def update() -> None:
            nonlocal runs
            runs += 1
            _ = order.price
            modify(element)

    await user.open('/')
    assert element.value != new_value
    element.value = new_value
    assert runs == 1
    assert not caplog.records


async def test_async_effect(user: User):
    order = Order()
    started = []
    cancelled = []

    @ui.page('/')
    def page():
        label = ui.label()

        @binding.effect
        async def update() -> None:
            price = order.price
            started.append(price)
            try:
                await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                cancelled.append(price)
                raise
            label.text = f'{price * order.quantity} EUR'
            ui.notify('Updated')

    await user.open('/')
    await user.should_see('20 EUR')
    await user.should_see('Updated')

    order.quantity = 3  # has been read after awaiting
    await user.should_see('30 EUR')

    order.price = 20
    await asyncio.sleep(0.05)
    order.price = 30
    await user.should_see('90 EUR')
    assert started == [10, 10, 20, 30]
    assert cancelled == [20]

    order.price = 40
    await asyncio.sleep(0.05)
    user.find(ui.label).elements.pop().client.delete()
    await asyncio.sleep(0.05)
    assert cancelled == [20, 40]
    order.price = 50
    await asyncio.sleep(0.05)
    assert started == [10, 10, 20, 30, 40]


async def test_effect_does_not_track_its_background_tasks(user: User):
    order = Order()
    prices = []

    async def store_price() -> None:
        prices.append(order.price)

    @ui.page('/')
    def page():
        @binding.effect
        def update() -> None:
            _ = order.quantity
            background_tasks.create(store_price())

    await user.open('/')
    await asyncio.sleep(0.05)
    order.price = 20
    await asyncio.sleep(0.05)
    assert prices == [10]
    order.quantity = 3
    await asyncio.sleep(0.05)
    assert prices == [10, 20]


@pytest.mark.parametrize('wrap', [False, True], ids=['async', 'lambda'])
def test_async_computed_is_rejected(nicegui_reset_globals, wrap: bool) -> None:
    async def load() -> int:
        return 42

    with pytest.raises(TypeError, match='synchronous function'):
        binding.computed((lambda: load()) if wrap else load)  # pylint: disable=unnecessary-lambda


def test_warning_about_missing_dependencies(nicegui_reset_globals, caplog: pytest.LogCaptureFixture) -> None:
    data = {'price': 10}
    binding.effect(lambda: data['price'])
    assert len(caplog.records) == 1 and 'has not read any bindable property' in caplog.records[0].message
