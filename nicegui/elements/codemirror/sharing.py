from __future__ import annotations

import random
import uuid
from base64 import b64decode
from typing import Any, Self

from ...events import GenericEventArguments
from ...shared_text import SharedText
from ..mixins.disableable_element import DisableableElement
from ..mixins.value_element import ValueElement

CURSOR_COLORS = ['#d81b60', '#1e88e5', '#43a047', '#f4511e', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


class SharedTextElement(ValueElement[str], DisableableElement):
    """Mixin connecting a CodeMirror editor to a ``SharedText``.

    The value is bound to the shared text, but never sent to the browser.
    Instead the browser holds a copy of the Yjs document and exchanges updates with the ``SharedText``:
    "shared-sync" starts the exchange whenever the editor appears or reconnects, "shared-update" carries edits
    and "shared-presence" the position of the cursor.
    Name and color of the cursor are added by the server, so a browser cannot choose them.
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._shared_text: SharedText | None = None
        self._shared_user: dict[str, str] = {}
        self._shared_update_chunks: list[str] = []
        self._has_refused_edits = False

    def share(self, text: SharedText, *, name: str = 'Anonymous', color: str | None = None) -> Self:
        """Let this editor edit a shared text together with all other editors sharing it.

        The value of the editor becomes the shared text, which includes the edits of everybody else.
        So the change event is also triggered when somebody else is typing,
        and assigning a new value changes the text for everybody.
        Undo only reverts edits made in this editor.

        A disabled or hidden editor follows along, but the server does not accept its edits.
        Edits which came in too late are merged when the editor is enabled or shown again.

        :param text: the ``SharedText`` to edit
        :param name: name to show next to the cursor in other editors (default: "Anonymous")
        :param color: CSS color of the cursor in other editors (default: ``None``, i.e. picked automatically)

        *Added in version 4.3.0*
        """
        if self._shared_text is not None:
            raise RuntimeError('This editor is already sharing a text.')
        if color and ';' in color:  # it is going to be part of a style attribute in the browsers of others
            raise ValueError(f'Invalid color: "{color}"')
        self._shared_text = text
        self._send_update_on_value_change = False
        self.bind_value(text)
        self._shared_user = {'id': str(uuid.uuid4()), 'name': name, 'color': color or random.choice(CURSOR_COLORS)}
        self._props['shared-text'] = text.id
        self.on('shared-sync', self._handle_shared_sync)
        self.on('shared-update', self._handle_shared_update)
        self.on('shared-presence', self._handle_shared_presence, throttle=0.05)
        return self

    def _handles_event_while_ignoring(self, event_type: str) -> bool:
        return event_type in {'sharedSync', 'sharedUpdate'} or super()._handles_event_while_ignoring(event_type)

    def _handle_shared_sync(self, e: GenericEventArguments) -> None:
        assert self._shared_text is not None
        self._shared_update_chunks.clear()  # the rest of an interrupted transfer won't come
        self._shared_text._connect(self, b64decode(e.args['state']))  # pylint: disable=protected-access

    def _handle_shared_update(self, e: GenericEventArguments) -> None:
        assert self._shared_text is not None
        self._shared_update_chunks.append(e.args['data'])
        if not e.args['done']:
            return
        update = b64decode(''.join(self._shared_update_chunks))
        self._shared_update_chunks.clear()
        if self.is_ignoring_events:
            self._has_refused_edits = True
        else:
            self._shared_text._apply_update(update, self)  # pylint: disable=protected-access

    def _handle_shared_presence(self, e: GenericEventArguments) -> None:
        assert self._shared_text is not None
        self._shared_text._set_presence({**self._shared_user, 'cursor': e.args},
                                        self)  # pylint: disable=protected-access

    def _handle_enabled_change(self, enabled: bool) -> None:
        super()._handle_enabled_change(enabled)
        self._request_refused_edits()

    def _handle_visibility_change(self, visible: str) -> None:
        super()._handle_visibility_change(visible)
        self._request_refused_edits()

    def _request_refused_edits(self) -> None:
        if self._has_refused_edits and not self.is_ignoring_events:
            self._has_refused_edits = False
            self.run_method('requestSharedSync')

    def _handle_delete(self) -> None:
        if self._shared_text is not None:
            self._shared_text._disconnect(self)  # pylint: disable=protected-access
        super()._handle_delete()
