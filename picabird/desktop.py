"""The app's own window. Without a window everything also works in the browser."""
import json
import os
import re
import subprocess
import sys
import time
import traceback
from functools import cache
from pathlib import Path

try:
    import webview
except ImportError:  # then run.py opens the browser
    webview = None

from .language import tr

ICONS = Path(__file__).parent / "icon"
mode = "starting"  # afterwards "window" or "browser"; single.py of a second app asks for it
problem = ""  # why there was no window, for the notice in the browser
PLACE = "window.json"  # how large the window was and where it stood
BAR = 28  # height of the title bar on a Mac, also in base.css


FILE_MANAGER = {"win32": "Explorer", "darwin": "Finder"}.get(sys.platform, "the folder")


def available() -> bool:
    return webview is not None and sys.platform in ("win32", "darwin")


def has_window() -> bool:
    return webview is not None and bool(webview.windows)


def style() -> str:
    """For the styling: "mac" or "windows" in the app window, empty in a browser."""
    return {"darwin": "mac", "win32": "windows"}.get(sys.platform, "") if has_window() else ""


def show_window(url: str, data: Path) -> bool:
    """True if there was a window and it has been closed. Otherwise `problem` holds the reason."""
    global problem
    try:
        if sys.platform == "win32":
            _prepare_windows()
        open_window(url, data)
        return True
    except Exception as error:
        problem = str(error) or type(error).__name__
        traceback.print_exc()
        (data / "window-error.txt").write_text(traceback.format_exc(), "utf-8")
        return False


def _prepare_windows() -> None:
    if hasattr(sys, "_MEIPASS"):
        unblock(Path(sys._MEIPASS))
    from webview.platforms.winforms import is_chromium
    if not is_chromium:
        raise RuntimeError(tr("Microsoft Edge WebView2 is missing on this computer. Install it for free from {address} "
                              "and restart the app.", address="https://developer.microsoft.com/microsoft-edge/webview2"))


def unblock(folder: Path) -> None:
    """Windows marks every file from a downloaded zip, and .NET refuses to load such DLLs."""
    for file in folder.rglob("*.dll"):
        try:
            os.remove(f"{file}:Zone.Identifier")
        except OSError:  # not marked, or we may not write here
            pass


def open_window(url: str, data: Path) -> None:
    """Shows the window and only returns when it is closed."""
    window = webview.create_window("PicABird", url, width=1400, height=950, min_size=(480, 500), text_select=True)
    window.events.shown += _opened
    window.events.before_show += lambda: _put_back(window, data / PLACE)
    window.events.closing += lambda: _remember(window, data / PLACE)
    if sys.platform == "win32":
        window.events.before_show += lambda: _load_directly(window.native)
    if sys.platform == "darwin":
        window.events.before_show += lambda: _on_mac(window, _blend)
        # The page only appears in the window once it has loaded.
        window.events.loaded += lambda: _on_mac(window, _make_draggable)
    # Remember the choice of light or dark. On Windows only the modern renderer.
    webview.start(gui="edgechromium" if sys.platform == "win32" else None,
                  icon=str(ICONS / ("picabird.ico" if sys.platform == "win32" else "picabird.icns")),
                  private_mode=False, storage_path=str(data / "window"))


def _load_directly(form) -> None:
    """On Windows pywebview has every photo, style and script pass through the window and Python, twice, to let an app
    change them. We do not, and a page full of photos is noticeably slower that way. On a Mac it does not do this."""
    def ready(sender, args):
        try:
            from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext
            core = sender.CoreWebView2
            core.RemoveWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)
            core.WebResourceRequested -= form.browser.on_web_resource_request
            core.WebResourceResponseReceived -= form.browser.on_web_resource_response
        except Exception:
            traceback.print_exc()  # then everything still works, only slower
    # After the handler of pywebview itself, which asks for them.
    form.webview.CoreWebView2InitializationCompleted += ready


def _put_back(window, file: Path) -> None:
    """The way you left the window last time, if that screen is still there."""
    try:
        place = json.loads(file.read_text("utf-8"))
        x, y, width, height = (int(place[key]) for key in ("x", "y", "width", "height"))
        (_place_on_windows if sys.platform == "win32" else _place_on_mac)(
            window.native, x, y, width, height, bool(place["maximized"]))
    except FileNotFoundError:
        pass
    except Exception:
        traceback.print_exc()  # then in the usual place


def _remember(window, file: Path) -> None:
    try:
        place = (_place_from_windows if sys.platform == "win32" else _place_from_mac)(window.native)
        if place:
            file.write_text(json.dumps(place), "utf-8")
    except Exception:
        traceback.print_exc()  # the window must always be able to close


def _place_on_windows(form, x: int, y: int, width: int, height: int, maximized: bool) -> None:
    from System.Drawing import Rectangle
    from System.Windows.Forms import FormStartPosition, FormWindowState, Screen
    # The title bar must be within reach, or you cannot drag the window.
    bar = Rectangle(x, y, width, 40)
    seen = [Rectangle.Intersect(screen.WorkingArea, bar) for screen in Screen.AllScreens]
    if any(part.Width >= 100 and part.Height >= 20 for part in seen):
        form.StartPosition = FormStartPosition.Manual
        form.Bounds = Rectangle(x, y, width, height)
    if maximized:
        form.WindowState = FormWindowState.Maximized


def _place_from_windows(form) -> dict:
    from System.Windows.Forms import FormWindowState
    # If the window fills the screen or is in the taskbar, its size before that counts.
    place = form.Bounds if form.WindowState == FormWindowState.Normal else form.RestoreBounds
    return {"x": place.X, "y": place.Y, "width": place.Width, "height": place.Height,
            "maximized": form.WindowState == FormWindowState.Maximized}


def _place_on_mac(frame, x: int, y: int, width: int, height: int, maximized: bool) -> None:
    import AppKit
    bar = ((x, y + height - BAR), (width, BAR))
    seen = [AppKit.NSIntersectionRect(screen.visibleFrame(), bar).size for screen in AppKit.NSScreen.screens()]
    if any(part.width >= 100 and part.height >= BAR / 2 for part in seen):
        # First the shape from _blend, because that changes the height.
        frame.setStyleMask_(frame.styleMask() | AppKit.NSWindowStyleMaskFullSizeContentView)
        frame.setFrame_display_(((x, y), (width, height)), False)


def _place_from_mac(frame) -> dict | None:
    import AppKit
    if frame.styleMask() & AppKit.NSWindowStyleMaskFullScreen:
        return None  # then what it was before still holds
    place = frame.frame()
    return {"x": place.origin.x, "y": place.origin.y, "width": place.size.width, "height": place.size.height,
            "maximized": False}


def _opened() -> None:
    global mode
    mode = "window"


def close() -> None:
    """Closes the app, as with the close button."""
    if not has_window():
        os._exit(0)
    elif sys.platform == "darwin":
        _on_mac(webview.windows[0], lambda frame, page: frame.performClose_(None))
    else:
        webview.windows[0].destroy()


def bring_to_front() -> None:
    if sys.platform == "win32":
        import ctypes
        user32, handle = ctypes.windll.user32, _handle()
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)  # as it was again, also if the window filled the screen
        user32.SetForegroundWindow(handle)
    elif sys.platform == "darwin":
        _on_mac(webview.windows[0], _raise)


def _raise(frame, page) -> None:
    import AppKit
    frame.deminiaturize_(None)
    frame.makeKeyAndOrderFront_(None)
    AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)


def _on_mac(window, change) -> None:
    from PyObjCTools import AppHelper
    from webview.platforms.cocoa import BrowserView

    def apply():
        try:
            view = BrowserView.instances[window.uid]
            change(view.window, view.webview)
        except Exception:
            traceback.print_exc()  # then with an ordinary title bar
    AppHelper.callAfter(apply)


def _blend(frame, page) -> None:
    """The page continues behind the title bar, and does not bounce at the edges."""
    import AppKit
    # Not official, but the CSS rule for this blocks all scrolling in WebKit.
    if page.respondsToSelector_("_setRubberBandingEnabled:"):
        page._setRubberBandingEnabled_(0)
    frame.setStyleMask_(frame.styleMask() | AppKit.NSWindowStyleMaskFullSizeContentView)
    frame.setTitlebarAppearsTransparent_(True)
    frame.setTitleVisibility_(AppKit.NSWindowTitleHidden)
    # pywebview gives the bar a fixed colour itself.
    frame.contentView().superview().subviews().lastObject().setBackgroundColor_(AppKit.NSColor.clearColor())


def _make_draggable(frame, page) -> None:
    """An invisible strip at the top, because otherwise the page catches the mouse."""
    import AppKit
    around = page.superview()
    if around is None or any(isinstance(view, _drag_strip()) for view in around.subviews()):
        return
    size = around.bounds().size
    strip = _drag_strip().alloc().initWithFrame_(((0, size.height - BAR), (size.width, BAR)))
    strip.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewMinYMargin)
    around.addSubview_positioned_relativeTo_(strip, AppKit.NSWindowAbove, page)


@cache
def _drag_strip():
    import AppKit

    class DragStrip(AppKit.NSView):
        """Dragging moves the window, double-clicking enlarges it, as with an ordinary title bar."""

        def mouseDown_(self, event):
            if event.clickCount() == 2:
                self.window().performZoom_(self)
            else:
                self.window().performWindowDragWithEvent_(event)
    return DragStrip


def _handle():
    from ctypes import wintypes
    return wintypes.HWND(webview.windows[0].native.Handle.ToInt64())


def colour_title_bar(colour: str, dark: bool) -> None:
    """Only Windows 11 can do this; older versions keep the ordinary title bar."""
    if style() != "windows" or not re.fullmatch("#[0-9a-fA-F]{6}", colour):
        return
    import ctypes
    from ctypes import byref, c_int
    # 20 is a dark title bar, 35 its colour as BBGGRR.
    for what, value in ((20, int(dark)), (35, int(colour[5:7] + colour[3:5] + colour[1:3], 16))):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(_handle(), what, byref(c_int(value)), 4)


def colour_background(colour: str) -> None:
    """What you see when there is no page for a moment; otherwise that is white, also when it is dark."""
    if not has_window() or not re.fullmatch("#[0-9a-fA-F]{6}", colour):
        return
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    window = webview.windows[0]
    if sys.platform == "darwin":
        def change(frame, page):
            import AppKit
            page.setValue_forKey_(False, "drawsBackground")  # then you see the window behind it
            frame.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(red / 255, green / 255, blue / 255, 1))
        _on_mac(window, change)
    else:
        from System import Action
        from System.Drawing import Color
        form = window.native

        def change():
            form.BackColor = form.webview.DefaultBackgroundColor = Color.FromArgb(255, red, green, blue)
        form.BeginInvoke(Action(change))


def reveal(path: Path) -> None:
    """Opens the folder with this file selected. Raises an OSError if that fails."""
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(path)], check=True)
    elif sys.platform == "win32":
        _reveal_on_windows(path)
    else:
        raise OSError(tr("this only works on Windows and Mac"))


def _reveal_on_windows(path: Path) -> None:
    import pythoncom
    from win32com.client import Dispatch
    from win32com.shell import shell
    pythoncom.CoInitialize()
    try:
        shell.SHOpenFolderAndSelectItems(shell.SHParseDisplayName(str(path), 0)[0], (), 0)
        # Windows 11 opens the folder, but does not always select the file. Then we do that ourselves.
        for _ in range(20):
            time.sleep(0.25)
            for window in Dispatch("Shell.Application").Windows():
                if _select(window, path):
                    return
    except pythoncom.com_error as error:
        raise OSError(error.strerror) from error
    finally:
        pythoncom.CoUninitialize()


def _select(window, path: Path) -> bool:
    try:
        view = window.Document
        if view.Folder.Self.Path.lower() != str(path.parent).lower():
            return False
        item = next(item for item in view.Folder.Items() if item.Path.lower() == str(path).lower())
        view.SelectItem(item, 1 | 4 | 8 | 16)  # select it, deselect the others, scroll it into view, and focus it
        return view.SelectedItems().Count > 0
    except Exception:  # another kind of window, or still opening
        return False


def choose_folder() -> str:
    """Empty if you cancel."""
    return _first(webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER))


def choose_save_path(name: str) -> str:
    """Empty if you cancel."""
    return _first(webview.windows[0].create_file_dialog(webview.FileDialog.SAVE, save_filename=name))


def _first(chosen) -> str:
    return chosen if isinstance(chosen, str) else chosen[0] if chosen else ""
