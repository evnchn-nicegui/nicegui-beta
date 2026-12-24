from __future__ import annotations

import asyncio
import dataclasses
import time
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping, MutableMapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, Generic, Literal, TypeVar, cast, dataclass_transform, overload
from weakref import WeakValueDictionary

from . import background_tasks, core, helpers
from .logging import log
from .slot import Slot

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

MAX_PROPAGATION_TIME = 0.01
MAX_SUCCESSIVE_UPDATES = 1000

BindingKey = tuple[int, tuple[str, ...]]
Binding = tuple[Any, Any, tuple[str, ...], Callable[[Any], Any] | None]
ActiveLink = tuple[Any, tuple[str, ...], Any, tuple[str, ...], Callable[[Any], Any] | None]

propagation_visited: ContextVar[set[BindingKey] | None] = ContextVar('propagation_visited', default=None)

bindings: defaultdict[BindingKey, list[Binding]] = defaultdict(list)
active_links: list[ActiveLink] = []
_active_links_added = asyncio.Event()
_binding_keys_by_object: defaultdict[int, set[BindingKey]] = defaultdict(set)

_current_run: ContextVar[_Run | None] = ContextVar('current_run', default=None)
_is_tracking: ContextVar[bool] = ContextVar('is_tracking', default=True)
_current_batch: ContextVar[_Batch | None] = ContextVar('current_batch', default=None)
_observers: dict[tuple[int, str], WeakValueDictionary[int, _Observer]] = {}
_effects: defaultdict[int | None, set[effect]] = defaultdict(set)

T = TypeVar('T')

_MISSING = object()


def _values_differ(a: Any, b: Any) -> bool:
    # NaN is the only value that differs from itself, so this covers float, Decimal and numpy NaNs alike
    return a is not b and a != b and (a == a or b == b)  # noqa: PLR0124 # pylint: disable=comparison-with-itself


def _get_attribute(obj: object | Mapping, name: tuple[str, ...]) -> Any:
    try:
        for key in name:
            obj = obj[key] if isinstance(obj, Mapping) else getattr(obj, key)
    except (KeyError, AttributeError):
        return _MISSING
    return obj


def _set_attribute(obj: object | Mapping, name: tuple[str, ...], value: Any) -> None:
    for key in name[:-1]:
        if isinstance(obj, MutableMapping):
            obj = obj.setdefault(key, {})
        else:
            type_ = obj.__class__.__name__
            obj = getattr(obj, key, _MISSING)
            if obj is _MISSING:
                raise AttributeError(f'Cannot traverse intermediate attribute "{key}" on object of type {type_}. '
                                     'Only dict intermediates are auto-created for missing keys.')
    if isinstance(obj, MutableMapping):
        obj[name[-1]] = value
    else:
        setattr(obj, name[-1], value)


async def refresh_loop() -> None:
    """Refresh all bindings in an endless loop."""
    global _active_links_added  # pylint: disable=global-statement # noqa: PLW0603
    _active_links_added = asyncio.Event()
    await _active_links_added.wait()
    if core.app.config.binding_refresh_interval is None:
        core.app.config.binding_refresh_interval = 0.1
        log.warning('Starting active binding loop even though it was disabled via binding_refresh_interval=None.')
    while True:
        _refresh_step()
        try:
            await asyncio.sleep(core.app.config.binding_refresh_interval)
        except asyncio.CancelledError:
            break


def _refresh_step() -> None:
    t = time.monotonic()
    for source_obj, source_name, target_obj, target_name, transform in active_links:
        if (source_value := _get_attribute(source_obj, source_name)) is not _MISSING:
            value = transform(source_value) if transform else source_value
            if (target_value := _get_attribute(target_obj, target_name)) is _MISSING or _values_differ(target_value, value):
                _set_attribute(target_obj, target_name, value)
                _propagate(target_obj, target_name)
    elapsed = time.monotonic() - t
    if elapsed > MAX_PROPAGATION_TIME:
        log.warning(f'binding propagation for {len(active_links)} active links took {elapsed:.3f} s')


def _propagate(source_obj: Any, source_name: tuple[str, ...]) -> None:
    if (id(source_obj), source_name) not in bindings:
        return  # most properties are not bound, so skip setting up the propagation
    token = propagation_visited.set(set())
    try:
        _propagate_recursively(source_obj, source_name)
    finally:
        propagation_visited.reset(token)


def _propagate_recursively(source_obj: Any, source_name: tuple[str, ...]) -> None:
    visited = propagation_visited.get()
    assert visited is not None, 'propagation_visited is not set'

    binding_key = (id(source_obj), source_name)
    visited.add(binding_key)

    if (source_value := _get_attribute(source_obj, source_name)) is _MISSING:
        return

    # iterate over a copy, because a change handler might remove bindings, e.g. by deleting elements
    for _, target_obj, target_name, transform in list(bindings.get(binding_key, [])):
        if (id(target_obj), target_name) in visited:
            continue
        if binding_key not in _binding_keys_by_object.get(id(target_obj), ()):
            continue  # the binding has been removed in the meantime

        target_value = transform(source_value) if transform else source_value
        if (current := _get_attribute(target_obj, target_name)) is _MISSING or _values_differ(current, target_value):
            _set_attribute(target_obj, target_name, target_value)
            _propagate_recursively(target_obj, target_name)
            # a change handler might have changed the source value
            if (source_value := _get_attribute(source_obj, source_name)) is _MISSING:
                return


def _check_attribute_exists(obj: Any, name: tuple[str, ...], *, role: Literal['self', 'other']) -> None:
    if _get_attribute(obj, name) is not _MISSING:
        return
    for key in name:
        try:
            obj = obj[key] if isinstance(obj, Mapping) else getattr(obj, key)
        except (KeyError, AttributeError):
            break
    if isinstance(obj, Mapping):
        raise KeyError(
            f'Could not bind non-existing key "{".".join(name)}". '
            f'To allow missing keys (lazy binding), remove {role}_strict=True or add the key before binding.'
        )
    else:
        raise AttributeError(
            f'Could not bind non-existing attribute "{".".join(name)}" on object of type {obj.__class__.__name__}. '
            f'To allow missing attributes (lazy binding), add {role}_strict=False or add the attribute before binding.'
        )


def _check_self_and_other_attribute(self_obj: Any, self_name: tuple[str, ...], other_obj: Any,
                                    other_name: tuple[str, ...],
                                    self_strict: bool | None, other_strict: bool | None) -> None:
    if self_strict or (self_strict is None and not _path_contains_dict(self_obj, self_name)):
        _check_attribute_exists(self_obj, self_name, role='self')
    if other_strict or (other_strict is None and not _path_contains_dict(other_obj, other_name)):
        _check_attribute_exists(other_obj, other_name, role='other')


def _bind_one_way(source_obj: Any, source_name: tuple[str, ...], target_obj: Any, target_name: tuple[str, ...],
                  transform: Callable[[Any], Any] | None) -> None:
    """Register a one-way binding and run its initial propagation."""
    binding_key = (id(source_obj), source_name)
    bindings[binding_key].append((source_obj, target_obj, target_name, transform))
    _binding_keys_by_object[id(source_obj)].add(binding_key)
    _binding_keys_by_object[id(target_obj)].add(binding_key)
    if not _is_bindable_property(source_obj, source_name):
        active_links.append((source_obj, source_name, target_obj, target_name, transform))
        _active_links_added.set()
    _propagate(source_obj, source_name)


@contextmanager
def _tracking(run: _Run | None) -> Iterator[None]:
    """Collect the bindable properties that are read in this context, or don't if there is no run."""
    run_token = _current_run.set(run)
    tracking_token = _is_tracking.set(True)
    try:
        yield
    finally:
        _is_tracking.reset(tracking_token)
        _current_run.reset(run_token)


@contextmanager
def untracked() -> Iterator[None]:
    """Read bindable properties inside a computed value or an effect without depending on them.

    This context manager can also be used as a decorator for synchronous functions,
    e.g. for the method of a custom element which reads a property in order to modify it.

    *Added in version 4.3.0*
    """
    token = _is_tracking.set(False)
    try:
        yield
    finally:
        _is_tracking.reset(token)


@untracked()
def bind_to(self_obj: Any, self_name: str | tuple[str, ...], other_obj: Any, other_name: str | tuple[str, ...],
            forward: Callable[[Any], Any] | None = None, *,
            self_strict: bool | None = None, other_strict: bool | None = None) -> None:
    """Bind the property of one object to the property of another object.

    The binding works one way only, from the first object to the second.
    The update happens immediately and whenever a value changes.
    The name parameters also accept a tuple of strings for nested keys (*since version 3.10.0*).

    :param self_obj: The object to bind from.
    :param self_name: The name of the property to bind from.
    :param other_obj: The object to bind to.
    :param other_name: The name of the property to bind to.
    :param forward: A function to apply to the value before applying it (default: identity).
    :param self_strict: Whether to check (and raise) if the first object has the specified property
        (default: None, performs a check if the object is not a dictionary, *added in version 3.0.0*).
    :param other_strict: Whether to check (and raise) if the second object has the specified property
        (default: None, performs a check if the object is not a dictionary, *added in version 3.0.0*).
    """
    self_name_tuple = _normalize_name(self_name)
    other_name_tuple = _normalize_name(other_name)
    _check_self_and_other_attribute(self_obj, self_name_tuple, other_obj, other_name_tuple, self_strict, other_strict)
    _bind_one_way(self_obj, self_name_tuple, other_obj, other_name_tuple, forward)


@untracked()
def bind_from(self_obj: Any, self_name: str | tuple[str, ...], other_obj: Any, other_name: str | tuple[str, ...],
              backward: Callable[[Any], Any] | None = None, *,
              self_strict: bool | None = None, other_strict: bool | None = None) -> None:
    """Bind the property of one object from the property of another object.

    The binding works one way only, from the second object to the first.
    The update happens immediately and whenever a value changes.
    The name parameters also accept a tuple of strings for nested keys (*since version 3.10.0*).

    :param self_obj: The object to bind to.
    :param self_name: The name of the property to bind to.
    :param other_obj: The object to bind from.
    :param other_name: The name of the property to bind from.
    :param backward: A function to apply to the value before applying it (default: identity).
    :param self_strict: Whether to check (and raise) if the first object has the specified property (default: None,
        performs a check if the object is not a dictionary, *added in version 3.0.0*).
    :param other_strict: Whether to check (and raise) if the second object has the specified property (default: None,
        performs a check if the object is not a dictionary, *added in version 3.0.0*).
    """
    self_name_tuple = _normalize_name(self_name)
    other_name_tuple = _normalize_name(other_name)
    _check_self_and_other_attribute(self_obj, self_name_tuple, other_obj, other_name_tuple, self_strict, other_strict)
    _bind_one_way(other_obj, other_name_tuple, self_obj, self_name_tuple, backward)


@untracked()
def bind(self_obj: Any, self_name: str | tuple[str, ...], other_obj: Any, other_name: str | tuple[str, ...], *,
         forward: Callable[[Any], Any] | None = None,
         backward: Callable[[Any], Any] | None = None,
         self_strict: bool | None = None,
         other_strict: bool | None = None) -> None:
    """Bind the property of one object to the property of another object.

    The binding works both ways, from the first object to the second and from the second to the first.
    The update happens immediately and whenever a value changes.
    The backward binding takes precedence for the initial synchronization.
    The name parameters also accept a tuple of strings for nested keys (*since version 3.10.0*).

    :param self_obj: First object to bind.
    :param self_name: The name of the first property to bind.
    :param other_obj: The second object to bind.
    :param other_name: The name of the second property to bind.
    :param forward: A function to apply to the value before applying it to the second object (default: identity).
    :param backward: A function to apply to the value before applying it to the first object (default: identity).
    :param self_strict: Whether to check (and raise) if the first object has the specified property (default: None,
        performs a check if the object is not a dictionary, *added in version 3.0.0*).
    :param other_strict: Whether to check (and raise) if the second object has the specified property (default: None,
        performs a check if the object is not a dictionary, *added in version 3.0.0*).
    """
    self_name_tuple = _normalize_name(self_name)
    other_name_tuple = _normalize_name(other_name)
    _check_self_and_other_attribute(self_obj, self_name_tuple, other_obj, other_name_tuple, self_strict, other_strict)
    _bind_one_way(other_obj, other_name_tuple, self_obj, self_name_tuple, backward)
    _bind_one_way(self_obj, self_name_tuple, other_obj, other_name_tuple, forward)


def _normalize_name(name: str | tuple[str, ...]) -> tuple[str, ...]:
    """Convert property name to normalized tuple format."""
    assert name, 'Property name cannot be empty'
    if not isinstance(name, tuple):
        return (name,)
    assert all(isinstance(key, str) for key in name), 'Property name tuple must contain only strings'
    return name


def _path_contains_dict(obj: Any, name: tuple[str, ...]) -> bool:
    """Check if the nested path traverses through any dict/Mapping."""
    for key in name:
        if isinstance(obj, Mapping):
            return True
        if not hasattr(obj, key):
            return False
        obj = getattr(obj, key)
    return False


class BindableProperty:

    def __init__(self, on_change: Callable[..., Any] | None = None) -> None:
        self._change_handler = on_change

    def __set_name__(self, _, name: str) -> None:
        self.name = name  # pylint: disable=attribute-defined-outside-init
        self._attribute_name = '___' + name  # pylint: disable=attribute-defined-outside-init

    def __get__(self, owner: Any, _=None) -> Any:
        value = getattr(owner, self._attribute_name)
        if (run := _current_run.get()) is not None and _is_tracking.get():
            run.track(owner, self.name)
        return value

    def __set__(self, owner: Any, value: Any) -> None:
        attribute_name = self._attribute_name
        has_attr = hasattr(owner, attribute_name)
        previous_value = getattr(owner, attribute_name) if has_attr else None
        value_changed = has_attr and _values_differ(previous_value, value)
        if has_attr and not value_changed:
            return
        setattr(owner, attribute_name, value)
        run = _current_run.get()
        if run is not None and not has_attr:
            run.created.add((id(owner), self.name))
        if run is None and not (has_attr and _observers):  # avoid the overhead if there is nothing to observe
            _propagate(owner, (self.name,))
            if value_changed:
                self._handle_change(owner, value, previous_value)
            return
        with batch(), untracked():
            _invalidate_observers(owner, self.name)
            _propagate(owner, (self.name,))
            if value_changed:
                self._handle_change(owner, value, previous_value)

    def _handle_change(self, owner: Any, value: Any, previous_value: Any) -> None:  # pylint: disable=unused-argument
        """Notify about a changed value.

        The default calls the ``on_change`` handler with the new value only;
        subclasses can override this method to also receive the previous value.
        """
        if self._change_handler is not None:
            self._change_handler(owner, value)


def _is_bindable_property(obj: Any, name: tuple[str, ...]) -> bool:
    """Check whether the attribute is a ``BindableProperty`` whose value is stored on the object."""
    if len(name) != 1:
        return False
    attribute = next((vars(cls)[name[0]] for cls in type(obj).__mro__ if name[0] in vars(cls)), None)
    return isinstance(attribute, BindableProperty) and attribute._attribute_name in getattr(obj, '__dict__', {})  # pylint: disable=protected-access


_FRESH, _UNCERTAIN, _OUTDATED = range(3)  # "uncertain" means that a source is not fresh, but might not change after all


class _Observer:
    """A function which needs to run again when one of the bindable properties it has read changes."""
    _slot: Slot | None = None

    def __init__(self, func: Callable[[], Any]) -> None:
        self._func: Callable[[], Any] | None = func
        self._state = _OUTDATED
        self._sources: dict[tuple[int, str], Any] = {}  # including the objects, so that their IDs are not reused
        self._run: _Run | None = None

    def _execute(self) -> None:
        raise NotImplementedError

    def _update(self) -> None:
        """Run the function if one of its sources has changed.

        Uncertain sources are updated first and iteratively, because long chains would exceed the recursion limit.
        """
        # pylint: disable=protected-access
        stack: dict[_Observer, Iterator[Any]] = {self: iter(list(self._sources.values()))}
        while stack:
            observer, sources = next(reversed(stack.items()))
            if observer._state == _UNCERTAIN:
                source = next((s for s in sources if isinstance(s, computed) and s._state and s not in stack), None)
                if source is not None:
                    stack[source] = iter(list(source._sources.values()))
                    continue
                observer._state = _FRESH
            elif observer._state == _OUTDATED:
                observer._execute()
            del stack[observer]

    def _start_run(self) -> _Run:
        self._stop_run()
        self._unsubscribe()  # the sources can be different in each run
        self._state = _FRESH
        self._run = _Run(self)
        return self._run

    def _stop_run(self) -> None:
        if self._run is not None:
            self._run.observer = None
            self._run = None

    def _finish_run(self) -> None:
        self._stop_run()
        if self._func is not None and not self._sources:
            name = getattr(self._func, '__qualname__', type(self._func).__qualname__)
            helpers.warn_once(f'{type(self).__name__} function "{name}" has not read any bindable property '
                              'and will never run again. Note that dictionaries and regular attributes are not bindable.')

    def _unsubscribe(self) -> None:
        for source in self._sources:
            observers = _observers.get(source)
            if observers is not None:
                observers.pop(id(self), None)
                if not observers:
                    _observers.pop(source, None)
        self._sources.clear()


class _ComputedProperty(BindableProperty):

    def __get__(self, owner: computed[T], _=None) -> T:
        owner._update()
        value = super().__get__(owner)
        if owner._error is not None:
            raise owner._error
        return value

    def __set__(self, owner: computed[T], value: T) -> None:
        raise AttributeError('The value of a computed value is read-only')

    def store(self, owner: computed[T], value: T) -> None:
        """Set the value on behalf of its owner."""
        super().__set__(owner, value)


class computed(_Observer, Generic[T]):
    value = _ComputedProperty()

    def __init__(self, func: Callable[[], T]) -> None:
        """Computed value

        A value which is derived from any number of bindable properties,
        e.g. fields of a bindable dataclass, values of UI elements or other computed values.
        The function is called again when one of the properties it has read changes.

        The result is available as ``value``, which is a bindable property itself.
        It is updated immediately if a binding or an effect depends on it, and otherwise when reading it.

        *Added in version 4.3.0*

        :param func: synchronous function without side effects that returns the value
        """
        super().__init__(func)
        self._error: Exception | None = None
        self._execute()
        if self._error is not None:
            raise self._error

    def __del__(self) -> None:
        if _observers:  # is None during interpreter shutdown
            self._unsubscribe()

    def _execute(self) -> None:
        assert self._func is not None
        result: Any = None
        error: Exception | None = None
        with _tracking(self._start_run()):
            try:
                result = self._func()
                if helpers.should_await(result):
                    if asyncio.iscoroutine(result):
                        result.close()
                    raise TypeError('A computed value requires a synchronous function. '
                                    'Use an asynchronous effect to write the result into a bindable property instead.')
                self._finish_run()
            except Exception as e:
                error = e
        with batch(), _tracking(None):  # so that a run which creates a computed value can depend on it
            if error or self._error:
                _invalidate_observers(self, 'value')  # even if the value remains the same
            self._error = error
            if not error:
                cast(_ComputedProperty, vars(computed)['value']).store(self, result)


class effect(_Observer):

    def __init__(self, func: Callable[[], Any]) -> None:
        """Effect

        A function which is called immediately and whenever one of the bindable properties it has read changes.
        If an asynchronous function is still running when this happens, it is cancelled and started again.

        An effect belongs to the UI element in whose context it is created.
        It is disposed when this element is deleted, e.g. because the client has disconnected,
        or cleared by anything but the effect itself.
        Outside of any UI context the effect remains active until calling ``dispose()``.

        *Added in version 4.3.0*

        :param func: synchronous or asynchronous function to call
        """
        super().__init__(func)
        self._task: asyncio.Task | None = None
        stack = Slot.get_stack()  # don't enter script mode by accessing `context.slot_stack`
        self._slot = stack[-1] if stack else None
        self._parent_id = id(self._slot.parent) if self._slot else None
        if self._slot and self._slot.parent.is_deleted:
            self.dispose()
            return
        _effects[self._parent_id].add(self)
        try:
            self._execute()
        except Exception:
            self.dispose()
            raise

    def dispose(self) -> None:
        """Stop the effect, including an asynchronous function that is still running."""
        self._stop_run()
        self._unsubscribe()
        self._func = None
        self._slot = None
        if self._task is not None:
            self._task.cancel()
        if self._parent_id in _effects:
            _effects[self._parent_id].discard(self)
            if not _effects[self._parent_id]:
                del _effects[self._parent_id]

    def _execute(self) -> None:
        if self._func is None:
            return  # the effect has been disposed after being scheduled for an update
        if self._task is not None:
            self._task.cancel()
        run = self._start_run()
        with self._slot or nullcontext(), batch():
            with _tracking(run):
                result = self._func()
            if helpers.should_await(result):
                background_tasks.create_or_defer(self._await(result, run), name=str(self._func), context=self._slot)
            else:
                self._finish_run()

    async def _await(self, awaitable: Awaitable[Any], run: _Run) -> None:
        if self._run is not run:  # the effect has been restarted or disposed before this task has started
            if asyncio.iscoroutine(awaitable):
                awaitable.close()
            return
        self._task = asyncio.current_task()
        with _tracking(run):
            await awaitable
        if self._run is run:
            self._task = None
            self._finish_run()


class _Run:
    """A single run of an observer, which collects the bindable properties it reads."""

    def __init__(self, observer: _Observer) -> None:
        self.observer: _Observer | None = observer  # None after the run, which might still be the context of other tasks
        self.created: set[tuple[int, str]] = set()  # e.g. new UI elements, which must not cause creating them again
        batch_ = _current_batch.get()
        self.depth: int = batch_.depth if batch_ is not None and batch_.is_open else 0

    def track(self, owner: Any, name: str) -> None:
        """Remember a property as source of the observer."""
        # pylint: disable=protected-access
        source = (id(owner), name)
        if self.observer is not None and source not in self.created:
            self.observer._sources[source] = owner
            observers = _observers.get(source, WeakValueDictionary())
            observers[id(self.observer)] = self.observer
            _observers[source] = observers


class _Batch:
    """The observers which need to be updated after one or more changes."""

    def __init__(self) -> None:
        self.computeds: dict[_Observer, None] = {}  # only those with bindings, others are updated on demand
        self.effects: dict[_Observer, None] = {}
        self.is_open = True  # False after the batch, which might still be the context of other tasks
        run = _current_run.get()
        self.depth = run.depth + 1 if run is not None and run.observer is not None else 0  # of runs causing each other

    def update(self) -> None:
        """Update all observers, including those which are invalidated along the way."""
        # pylint: disable=protected-access
        counter: Counter[_Observer] = Counter()
        while pending := self.computeds or self.effects:  # effects are last, because they might read bound elements
            observer = next(iter(pending))
            del pending[observer]
            counter[observer] += 1
            slot = observer._slot
            try:
                if self.depth + counter[observer] > MAX_SUCCESSIVE_UPDATES:
                    observer._state = _FRESH  # allow later changes to trigger an update again
                    raise RuntimeError(f'{observer._func} does not settle, probably because it changes its own sources')
                observer._update()
                if isinstance(observer, computed) and observer._error:
                    raise observer._error
            except Exception as e:
                with slot or nullcontext():
                    core.app.handle_exception(e)


@contextmanager
def batch() -> Iterator[None]:
    """Combine multiple changes of bindable properties into a single update.

    Bindings to computed values as well as effects are updated once when leaving the context,
    rather than after each individual change.

    *Added in version 4.3.0*
    """
    current = _current_batch.get()
    if current is not None and current.is_open:
        yield
        return
    new = _Batch()
    token = _current_batch.set(new)
    try:
        yield
    finally:
        try:
            new.update()
        finally:
            new.is_open = False
            _current_batch.reset(token)


def _invalidate_observers(owner: Any, name: str) -> None:
    """Mark all direct and indirect observers of a property and schedule those that can't wait to be updated on demand."""
    # pylint: disable=protected-access
    current_batch = _current_batch.get()
    assert current_batch is not None
    stack = [(owner, name, _OUTDATED)]
    while stack:
        owner, name, state = stack.pop()
        for observer in list(_observers.get((id(owner), name), {}).values()):
            was_fresh = observer._state == _FRESH
            observer._state = max(observer._state, state)
            if not was_fresh:
                continue
            if isinstance(observer, computed):
                stack.append((observer, 'value', _UNCERTAIN))
                if (id(observer), ('value',)) in bindings:
                    current_batch.computeds[observer] = None
            else:
                current_batch.effects[observer] = None


def dispose_effects(parent: Any, *, keep_current: bool = False) -> None:
    """Dispose all effects that belong to the given element. (For internal use only.)

    :param parent: the parent element
    :param keep_current: whether to keep the effect that is currently running (default: ``False``)
    """
    run = _current_run.get()
    for effect_ in list(_effects.get(id(parent), ())):
        if not (keep_current and run is not None and run.observer is effect_):
            effect_.dispose()


def _discard_binding_key_from_object_index(obj_id: int, binding_key: BindingKey) -> None:
    keys = _binding_keys_by_object[obj_id]
    keys.discard(binding_key)
    if not keys:
        del _binding_keys_by_object[obj_id]


def remove(objects: Iterable[Any]) -> None:
    """Remove all bindings that involve the given objects.

    :param objects: The objects to remove.
    """
    objects = list(objects)
    for obj in objects:
        dispose_effects(obj)
    object_ids = set(map(id, objects))
    affected_binding_keys = {key for obj_id in object_ids for key in _binding_keys_by_object.pop(obj_id, ())}
    if not affected_binding_keys:
        return

    active_links[:] = [link for link in active_links if id(link[0]) not in object_ids and id(link[2]) not in object_ids]
    for binding_key in affected_binding_keys:
        binding_list = bindings[binding_key]
        source_obj_id = binding_key[0]
        # Binding keys are source IDs; target-only removals only prune entries from the binding list.
        if source_obj_id in object_ids:
            for target_obj_id in {id(target_obj) for _, target_obj, _, _ in binding_list} - object_ids:
                _discard_binding_key_from_object_index(target_obj_id, binding_key)
            del bindings[binding_key]
            continue
        remaining_bindings = [binding for binding in binding_list if id(binding[1]) not in object_ids]
        if remaining_bindings:
            binding_list[:] = remaining_bindings
        else:
            del bindings[binding_key]
            _discard_binding_key_from_object_index(source_obj_id, binding_key)


def reset() -> None:
    """Clear all bindings.

    This function is intended for testing purposes only.
    """
    bindings.clear()
    active_links.clear()
    _binding_keys_by_object.clear()
    _observers.clear()
    _effects.clear()


@overload
def bindable_dataclass(cls: type[T], /, *,
                       bindable_fields: Iterable[str] | None = ...,
                       **kwargs: Any) -> type[T]: ...


@overload
def bindable_dataclass(cls: None = ..., /, *,
                       bindable_fields: Iterable[str] | None = ...,
                       **kwargs: Any) -> Callable[[type[T]], type[T]]: ...


@dataclass_transform()
def bindable_dataclass(cls: type[T] | None = None, /, *,
                       bindable_fields: Iterable[str] | None = None,
                       **kwargs: Any) -> type[T] | Callable[[type[T]], type[T]]:
    r"""A decorator that transforms a class into a dataclass with bindable fields.

    This decorator extends the functionality of ``dataclasses.dataclass`` by making specified fields bindable.
    If ``bindable_fields`` is provided, only the listed fields are made bindable.
    Otherwise, all fields are made bindable by default.

    *Added in version 2.11.0*

    :param cls: class to be transformed into a dataclass
    :param bindable_fields: optional list of field names to make bindable (defaults to all fields)
    :param \*\*kwargs: optional keyword arguments to be forwarded to ``dataclasses.dataclass``.
        Usage of ``slots=True`` and ``frozen=True`` are not supported and will raise a ValueError.

    :return: resulting dataclass type
    """
    if cls is None:
        def wrap(cls_: type[T]) -> type[T]:
            return bindable_dataclass(cls_, bindable_fields=bindable_fields, **kwargs)
        return wrap

    for unsupported_option in ('slots', 'frozen'):
        if kwargs.get(unsupported_option):
            raise ValueError(f'`{unsupported_option}=True` is not supported with bindable_dataclass')

    dataclass: type[T] = dataclasses.dataclass(**kwargs)(cls)
    field_names = {field.name for field in dataclasses.fields(cast('type[DataclassInstance]', dataclass))}
    if bindable_fields is None:
        bindable_fields = field_names
    for field_name in bindable_fields:
        if field_name not in field_names:
            raise ValueError(f'"{field_name}" is not a dataclass field')
        bindable_property = BindableProperty()
        bindable_property.__set_name__(dataclass, field_name)
        setattr(dataclass, field_name, bindable_property)
    return dataclass
