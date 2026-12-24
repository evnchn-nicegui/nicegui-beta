from __future__ import annotations

import asyncio
import contextlib
import time
import weakref
from collections import deque
from typing import TYPE_CHECKING, Any

from . import background_tasks, core, json
from .dependencies import JsComponent

if TYPE_CHECKING:
    from .client import Client
    from .element import Element

ElementId = int

ClientId = str
MessageType = str
Payload = Any
Message = tuple[ClientId, MessageType, Payload]

MessageId = int
MessageTime = float
HistoryEntry = tuple[MessageId, MessageTime, Message]


class Deleted:
    """Class for creating a sentinel value for deleted elements."""


deleted = Deleted()


class Outbox:

    def __init__(self, client: Client) -> None:
        self._client = weakref.ref(client)
        self.updates: dict[ElementId, Element | Deleted] = {}
        self.messages: deque[Message] = deque()
        self._outgoing: deque[Message] = deque()  # serialized and ready to be sent
        self.message_history: deque[HistoryEntry] = deque()
        self.next_message_id: int = 0

        self.sent_props: dict[ElementId, dict[str, int]] = {}  # hashes of the large props the client has
        self._loaded_components: set[str] = set()
        self._should_stop = False
        self._enqueue_event = asyncio.Event()

        background_tasks.create_or_defer(self.loop(), name=f'outbox loop {client.id}')

    @property
    def client(self) -> Client:
        """The client this outbox belongs to."""
        client = self._client()
        if client is None:
            raise RuntimeError('The client this outbox belongs to has been deleted.')
        return client

    def enqueue_update(self, element: Element) -> None:
        """Enqueue an update for the given element."""
        self.client.check_existence()
        self.updates[element.id] = element
        self._enqueue_event.set()

    def enqueue_delete(self, element: Element) -> None:
        """Enqueue a deletion for the given element."""
        self.client.check_existence()
        self.updates[element.id] = deleted
        self.forget_sent_props(element)
        self._enqueue_event.set()

    def enqueue_message(self, message_type: MessageType, data: Payload, target_id: ClientId) -> None:
        """Enqueue a message for the given client."""
        self.client.check_existence()
        self.messages.append((target_id, message_type, data))
        self._enqueue_event.set()

    def forget_sent_props(self, element: Element) -> None:
        """Send all props with the next update of the given element, even if they have not changed."""
        self.sent_props.pop(element.id, None)

    def serialize(self, element: Element) -> dict[str, Any]:
        """Serialize an element, but only name large props if the client already has them."""
        # pylint: disable=protected-access
        data = element._to_dict()
        props = data.get('props', {})
        hashes: dict[str, int] = {}  # NOTE: stays empty for On Air, where the relay might serve an older nicegui.js
        for key, value in props.items():
            if value is None or isinstance(value, (bool, int, float)) or (isinstance(value, str) and len(value) < 100):
                continue  # sending the value is as cheap as naming the prop
            if not self.client.on_air and not element._can_client_change_prop(key):
                with contextlib.suppress(TypeError):  # not serializable to JSON, so let Socket.IO deal with it
                    hashes[key] = hash(json.dumps(value))
        sent_hashes = self.sent_props.get(element.id, {})
        self.sent_props[element.id] = hashes
        if unchanged_props := [key for key, hash_ in hashes.items() if sent_hashes.get(key) == hash_]:
            data['unchanged_props'] = unchanged_props
        if props:
            data['props'] = {key: value for key, value in props.items() if key not in unchanged_props}
        return data

    async def loop(self) -> None:
        """Send updates and messages to all clients in an endless loop."""
        self._enqueue_event.set()

        while not self._should_stop:
            try:
                if not self._enqueue_event.is_set():
                    try:
                        await asyncio.wait_for(self._enqueue_event.wait(), timeout=1.0)
                    except TimeoutError:
                        continue

                client = self.client
                if not client.has_socket_connection:
                    await asyncio.sleep(0.1)
                    continue

                self._enqueue_event.clear()

                # Keep messages queued by exception handlers with the updates they enqueue.
                messages, self.messages = self.messages, deque()
                failed = False
                if self.updates:
                    data, js_components, failed = self._serialize_updates()
                    if js_components:
                        self._outgoing.append((client.id, 'load_js_components', {
                            'components': [{'key': c.key, 'tag': c.tag} for c in js_components],
                        }))
                        self._loaded_components.update(c.name for c in js_components)
                    if data:
                        self._outgoing.append((client.id, 'update', data))
                self._outgoing.extend(messages)

                while self._outgoing:
                    try:
                        await self._emit(self._outgoing.popleft())
                    except Exception as e:
                        self.sent_props.clear()  # the client might have missed an update
                        core.app.handle_exception(e)
                if failed:
                    # Throttle retries queued by exception handlers after sending the rest of the batch.
                    await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                core.app.handle_exception(e)
                await asyncio.sleep(0.1)

    def _serialize_updates(self) -> tuple[dict[ElementId, dict[str, Any] | None], list[JsComponent], bool]:
        updates, self.updates = self.updates, {}
        data: dict[ElementId, dict[str, Any] | None] = {}
        js_components: list[JsComponent] = []
        failed = False
        for element_id, element in updates.items():
            if isinstance(element, Deleted):
                data[element_id] = None
                continue
            try:
                data[element_id] = self.serialize(element)
            except Exception as e:
                e.add_note(f'The update of {element.tag} #{element_id} is dropped until the element is updated again.')
                with self.client.content:  # so that page-level handlers run and handlers have a UI context
                    core.app.handle_exception(e)
                failed = True
                continue
            if isinstance((component := element.component), JsComponent) and component.name not in self._loaded_components:
                js_components.append(component)
        return data, js_components, failed

    async def _emit(self, message: Message) -> None:
        client_id, message_type, data = message
        data['_id'] = self.next_message_id

        # NOTE: a rewind can happen while sending, so the message must already be part of the history
        self.message_history.append((self.next_message_id, time.time(), message))
        self.next_message_id += 1
        try:
            await core.sio.emit(message_type, data, room=client_id)
            if core.air is not None and core.air.is_air_target(client_id):
                await core.air.emit(message_type, data, room=client_id)
        except Exception:
            if self.message_history and self.message_history[-1][2] is message:
                self.next_message_id, _, _ = self.message_history.pop()  # don't fail again after every reconnect
            raise

        client = self.client
        max_age = core.sio.eio.ping_interval + core.sio.eio.ping_timeout + client.page.resolve_reconnect_timeout()
        while self.message_history and self.message_history[0][1] < time.time() - max_age:
            self.message_history.popleft()
        while len(self.message_history) > core.app.config.message_history_length:
            self.message_history.popleft()

    def try_rewind(self, target_message_id: MessageId) -> None:
        """Rewind to the given message ID and discard all messages before it."""
        # nothing to do, the next message ID is already the target message ID
        if self.next_message_id == target_message_id:
            return

        # rewind to the target message ID
        while self.message_history:
            self.next_message_id, _, message = self.message_history.pop()
            self._outgoing.appendleft(message)  # before newer updates, which can refer to older ones
            if self.next_message_id == target_message_id:
                self.message_history.clear()
                self._enqueue_event.set()
                return

        # target message ID not found, reload the page
        self.client.run_javascript('console.log("reloading because outbox rewind failed"); window.location.reload()')

    def prune_history(self, next_message_id: MessageId) -> None:
        """Prune the message history up to the given message ID."""
        while self.message_history and self.message_history[0][0] < next_message_id:
            self.message_history.popleft()

    def stop(self) -> None:
        """Stop the outbox loop."""
        self._should_stop = True
        self._enqueue_event.set()  # wake the loop so it checks _should_stop immediately
