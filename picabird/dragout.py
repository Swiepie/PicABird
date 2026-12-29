"""Dragging photos out of the window, to a folder or another program. The page asks for it, and from then on the
computer itself does the dragging, as if the files came from Finder or Explorer. Files are only ever copied."""
import sys
import threading
import traceback
from functools import cache
from pathlib import Path

from . import desktop

SIZE = 128  # the longest side of the photo that hangs on the mouse on a Mac
LONGEST = 120  # seconds the page waits for the end
current = None  # on a Mac: the source of the photos, must keep existing until the end


def drag(files: list[tuple[Path, Path]]) -> None:
    """Every file comes with its small image. Returns when they are dropped somewhere, or when you let go of them."""
    done = threading.Event()
    window = desktop.webview.windows[0]
    if sys.platform == "darwin":
        def start(frame, page):
            try:
                _on_mac(frame, page, files, done)
            except Exception:
                done.set()
                raise
        desktop._on_mac(window, start)
    else:
        from System import Action

        def start():
            try:
                _on_windows(window.native, [path for path, _ in files])
            except Exception:
                traceback.print_exc()
            finally:
                done.set()
        window.native.BeginInvoke(Action(start))
    done.wait(LONGEST)


def _on_mac(frame, page, files, done) -> None:
    import AppKit
    if not AppKit.NSEvent.pressedMouseButtons() & 1:  # already released
        done.set()
        return
    place = frame.mouseLocationOutsideOfEventStream()
    x, y = page.convertPoint_fromView_(place, None)
    items = []
    for path, small in files:
        item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(AppKit.NSURL.fileURLWithPath_(str(path)))
        image = (AppKit.NSImage.alloc().initWithContentsOfFile_(str(small))
                 or AppKit.NSWorkspace.sharedWorkspace().iconForFile_(str(path)))
        size = image.size()
        scale = SIZE / max(size.width, size.height, 1)
        width, height = size.width * scale, size.height * scale
        item.setDraggingFrame_contents_(((x - width / 2, y - height / 2), (width, height)), image)
        items.append(item)
    event = AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
        AppKit.NSEventTypeLeftMouseDragged, place, 0, AppKit.NSProcessInfo.processInfo().systemUptime(),
        frame.windowNumber(), None, 0, 1, 1.0)
    global current
    current = source = _source().alloc().init()
    source.ended = lambda: (done.set(), _release(frame, page))
    session = page.beginDraggingSessionWithItems_event_source_(items, event, source)
    session.setDraggingFormation_(AppKit.NSDraggingFormationPile)


def _release(frame, page) -> None:
    """The page did not see that you let go of the button. This happens beside it, so it is not a click."""
    import AppKit
    page.mouseUp_(AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
        AppKit.NSEventTypeLeftMouseUp, (-10, -10), 0, AppKit.NSProcessInfo.processInfo().systemUptime(),
        frame.windowNumber(), None, 0, 1, 0.0))


@cache
def _source():
    import AppKit
    import objc

    class PhotoSource(AppKit.NSObject, protocols=[objc.protocolNamed("NSDraggingSource")]):
        def draggingSession_sourceOperationMaskForDraggingContext_(self, session, context):
            return AppKit.NSDragOperationCopy

        def draggingSession_endedAtPoint_operation_(self, session, point, operation):
            self.ended()
    return PhotoSource


def _on_windows(form, paths: list[Path]) -> None:
    """Explorer's own dragging, so you see the photos under the mouse and every program knows what it gets."""
    import ctypes
    from ctypes import POINTER, byref, c_uint, c_void_p, wintypes
    user32, shell32 = ctypes.WinDLL("user32"), ctypes.OleDLL("shell32")
    user32.GetAsyncKeyState.restype = ctypes.c_short
    # With the buttons swapped, the one you drag with is the right one.
    if user32.GetAsyncKeyState(2 if user32.GetSystemMetrics(23) else 1) >= 0:
        return  # already released
    shell32.SHParseDisplayName.argtypes = [wintypes.LPCWSTR, c_void_p, POINTER(c_void_p), wintypes.ULONG, c_void_p]
    shell32.SHCreateShellItemArrayFromIDLists.argtypes = [c_uint, POINTER(c_void_p), POINTER(c_void_p)]
    shell32.SHDoDragDrop.argtypes = [wintypes.HWND, c_void_p, c_void_p, wintypes.DWORD, POINTER(wintypes.DWORD)]
    shell32.ILFree.argtypes, shell32.ILFree.restype = [c_void_p], None

    def method(thing, number, result, *kinds):
        """One of the functions of a COM object, by its place in the list."""
        table = ctypes.cast(thing, POINTER(POINTER(c_void_p))).contents
        return lambda *values: ctypes.WINFUNCTYPE(result, c_void_p, *kinds)(table[number])(thing, *values)

    def release(thing):
        if thing:
            method(thing, 2, wintypes.ULONG)()
    ids, group, data = (c_void_p * len(paths))(), c_void_p(), c_void_p()
    try:
        for number, path in enumerate(paths):
            found = c_void_p()
            shell32.SHParseDisplayName(str(path), None, byref(found), 0, None)
            ids[number] = found
        shell32.SHCreateShellItemArrayFromIDLists(len(paths), ids, byref(group))
        # IShellItemArray::BindToHandler gives what a program receives when you drop the files on it.
        method(group, 3, ctypes.HRESULT, c_void_p, c_void_p, c_void_p, c_void_p)(
            None, _guid("{B8C0BD9F-ED24-455C-83E6-D5390C4FE8C4}"), _guid("{0000010E-0000-0000-C000-000000000046}"),
            byref(data))
        shell32.SHDoDragDrop(wintypes.HWND(form.Handle.ToInt64()), data, None, 1, byref(wintypes.DWORD()))  # 1: copy
    finally:
        release(data)
        release(group)
        for one in ids:
            shell32.ILFree(one)


def _guid(text: str):
    import ctypes
    import uuid
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)
