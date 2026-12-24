"""Clipboard (NSPasteboard) and synthetic keys (CGEventPost) on macOS.

- The clipboard snapshot keeps every item and every type as raw data (text, rich text,
  images, file references), so the restore puts back exactly what the user had copied.
  The transient transcript is marked ``org.nspasteboard.TransientType`` so clipboard
  managers that follow nspasteboard.org skip it.
- Keys are posted from a private event source stamped with ``OWN_EVENT_MARK``, so our own
  event tap lets them through unreported. Cmd+V is posted as V (key code 9) with the
  Command flag: the paste shortcut of every app, whatever modifiers are physically held.
"""

from __future__ import annotations

import logging
import time

from voice_typing.platform.darwin import keymap
from voice_typing.platform.darwin.routing import OWN_EVENT_MARK

log = logging.getLogger(__name__)

TRANSIENT_TYPE = "org.nspasteboard.TransientType"
_KEY_GAP_S = 0.005  # between a synthetic key down and its up


class MacClipboard:
    def _board(self):
        from AppKit import NSPasteboard

        return NSPasteboard.generalPasteboard()

    def snapshot(self) -> list[list[tuple[str, bytes]]]:
        items: list[list[tuple[str, bytes]]] = []
        for item in self._board().pasteboardItems() or []:
            datas = []
            for kind in item.types() or []:
                data = item.dataForType_(kind)
                if data is not None:
                    datas.append((str(kind), bytes(data)))
            items.append(datas)
        return items

    def set_text(self, text: str) -> None:
        from AppKit import NSPasteboardTypeString
        from Foundation import NSData

        board = self._board()
        board.clearContents()
        board.setString_forType_(text, NSPasteboardTypeString)
        board.setData_forType_(NSData.data(), TRANSIENT_TYPE)

    def restore(self, snap: list[list[tuple[str, bytes]]]) -> None:
        from AppKit import NSPasteboardItem
        from Foundation import NSData

        board = self._board()
        board.clearContents()
        objects = []
        for datas in snap or []:
            item = NSPasteboardItem.alloc().init()
            for kind, raw in datas:
                item.setData_forType_(NSData.dataWithBytes_length_(raw, len(raw)), kind)
            objects.append(item)
        if objects and not board.writeObjects_(objects):
            log.warning("clipboard: restoring %d item(s) failed", len(objects))


class MacKeys:
    def __init__(self) -> None:
        self._source = None

    def _event_source(self, q):
        if self._source is None:
            source = q.CGEventSourceCreate(q.kCGEventSourceStatePrivate)
            q.CGEventSourceSetUserData(source, OWN_EVENT_MARK)
            self._source = source
        return self._source

    def _post(self, code: int, down: bool, flags: int) -> None:
        import Quartz as q

        event = q.CGEventCreateKeyboardEvent(self._event_source(q), code, down)
        q.CGEventSetFlags(event, flags)
        q.CGEventPost(q.kCGHIDEventTap, event)

    def _tap(self, code: int, flags: int = 0) -> None:
        self._post(code, True, flags)
        time.sleep(_KEY_GAP_S)
        self._post(code, False, flags)

    def release_modifiers(self) -> None:
        """Post key-ups for modifiers still reported down (e.g. the push-to-talk key)."""
        import Quartz as q

        held = keymap.flags_to_mods(q.CGEventSourceFlagsState(q.kCGEventSourceStateHIDSystemState))
        for key in sorted(held):
            self._post(keymap.key_to_code(key), False, 0)

    def paste(self) -> None:
        self._tap(keymap.key_to_code("v"), keymap.CMD_MASK)

    def enter(self) -> None:
        self._tap(keymap.key_to_code("enter"))
