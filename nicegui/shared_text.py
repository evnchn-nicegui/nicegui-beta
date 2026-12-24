from __future__ import annotations

import uuid
from base64 import b64encode
from typing import TYPE_CHECKING, Any, cast

from . import optional_features
from .binding import BindableProperty

if TYPE_CHECKING:
    from .elements.codemirror.sharing import SharedTextElement

optional_features.try_register('pycrdt')


class SharedText:
    value = BindableProperty(
        on_change=lambda sender, _: cast(SharedText, sender)._handle_value_change())  # pylint: disable=protected-access

    def __init__(self, value: str = '') -> None:
        """Shared Text

        A text document which several people can edit at the same time.
        Pass it to the ``share`` method of any number of ``ui.codemirror`` elements, usually one per visitor.
        The edits are merged with `Yjs <https://yjs.dev/>`_, so nobody overwrites what somebody else is typing.

        The ``value`` property holds the current text and is bindable.
        Assigning a new text edits the document like another collaborator would:
        Only the part which differs is replaced, and what others are typing meanwhile is kept.

        The document lives in the memory of the process and is gone after a restart.
        Create, assign and read it on the event loop, like UI elements.

        This class requires the "pycrdt" package, which can be installed with ``pip install nicegui[crdt]``.

        *Added in version 4.3.0*

        :param value: initial text (default: "")
        """
        if not optional_features.has('pycrdt'):
            raise ImportError('pycrdt is not installed. Please run "pip install nicegui[crdt]".')
        from pycrdt import Doc, Text  # pylint: disable=import-outside-toplevel

        self.id = str(uuid.uuid4())
        self._doc: Doc = Doc()
        self._text = self._doc.get('text', type=Text)
        self._presences: dict[SharedTextElement, dict[str, Any] | None] = {}  # the connected editors and their cursors
        self.value = ''
        self.value = value

    def _handle_value_change(self) -> None:
        """Turn an assigned value into an edit; a value that comes from the document itself makes no difference."""
        old = str(self._text)
        new = (self.value or '').replace('\r\n', '\n').replace('\r', '\n')  # the line breaks of a CodeMirror document
        new = new.encode(errors='replace').decode()  # Yjs cannot store lone surrogates
        if new != old:
            start = _common_prefix_length(old, new)
            old_part, new_part = old[start:], new[start:]
            end = _common_prefix_length(old_part[::-1], new_part[::-1])
            inserted = new_part[:len(new_part) - end]
            deleted = old_part[:len(old_part) - end]
            state = self._doc.get_state()
            with self._doc.transaction():  # pycrdt counts in UTF-8 bytes
                offset = len(old[:start].encode())
                # inserting first moves cursors behind a replaced part, not before it
                self._text.insert(offset, inserted)
                offset += len(inserted.encode())
                del self._text[offset:offset + len(deleted.encode())]
            self._send('applySharedUpdate', b64encode(self._doc.get_update(state)).decode())
        self.value = new

    def _connect(self, editor: SharedTextElement, state: bytes) -> None:
        """Exchange what the editor and the document are missing from each other, given the editor's state vector."""
        self._presences.setdefault(editor, None)
        editor.run_method('syncSharedText',
                          b64encode(self._doc.get_update(state)).decode(),
                          b64encode(self._doc.get_state()).decode(),
                          [presence for other, presence in self._presences.items() if presence and other is not editor])

    def _disconnect(self, editor: SharedTextElement) -> None:
        if presence := self._presences.pop(editor, None):
            self._send('removeSharedPresence', presence['id'])

    def _apply_update(self, update: bytes, sender: SharedTextElement) -> None:
        self._doc.apply_update(update)
        self._send('applySharedUpdate', b64encode(update).decode(), sender=sender)
        self.value = str(self._text)

    def _set_presence(self, presence: dict[str, Any], sender: SharedTextElement) -> None:
        self._presences[sender] = presence
        self._send('applySharedPresence', presence, sender=sender)

    def _send(self, method: str, arg: Any, *, sender: SharedTextElement | None = None) -> None:
        for editor in self._presences:
            if editor is not sender:
                editor.run_method(method, arg)


def _common_prefix_length(a: str, b: str) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
