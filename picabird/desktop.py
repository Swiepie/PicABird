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

from . import titlebar
from .language import tr

ICONS = Path(__file__).parent / "icon"
mode = "starting"  # afterwards "window" or "browser"; single.py of a second app asks for it
problem = ""  # why there was no window, for the notice in the browser
PLACE = "window.json"  # how large the window was and where it stood
BAR = 28  # height of the title bar on a Mac, also in base.css
SIZE = (1400, 950)  # the first time
bar = None  # our own title bar on Windows 11
look = {}  # the last colours of the window, so that next time it opens in them and does not start white
# The colours of static/base.css, for when there are none yet: (sidebar, background).
USUAL = {False: ("#ebebee", "#f5f5f7"), True: ("#1e1e20", "#161617")}


FILE_MANAGER = {"win32": "Explorer", "darwin": "Finder"}.get(sys.platform, "the folder")


def available() -> bool:
    return webview is not None and sys.platform in ("win32", "darwin")


def has_window() -> bool:
    return webview is not None and bool(webview.windows)


def style() -> str:
    """For the styling: "mac" or "windows" in the app window, empty in a browser."""
    return {"darwin": "mac", "win32": "windows"}.get(sys.platform, "") if has_window() else ""


def show_window(url: str, data: Path, loaded=None) -> bool:
    """True if there was a window and it has been closed. Otherwise `problem` holds the reason."""
    global problem
    try:
        if sys.platform == "win32":
            _prepare_windows()
        open_window(url, data, loaded)
        return True
    except Exception as error:
        problem = str(error) or type(error).__name__
        traceback.print_exc()
        (data / "window-error.txt").write_text(traceback.format_exc(), "utf-8")
        return False


def _prepare_windows() -> None:
    import ctypes
    # Sharp on every screen, also if they have different scales. Must come before the first window.
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    if hasattr(sys, "_MEIPASS"):
        unblock(Path(sys._MEIPASS))
    from webview.platforms.winforms import is_chromium
    if not is_chromium:
        raise RuntimeError(tr("Microsoft Edge WebView2 is missing on this computer. Install it for free from {address} "
                              "and restart the app.", address="https://developer.microsoft.com/microsoft-edge/webview2"))
    try:
        _narrow_scrollbars()
    except Exception:
        traceback.print_exc()  # then with ordinary scrollbars


def _narrow_scrollbars() -> None:
    """Scrollbars that lie over the page, as on a Mac. pywebview has no setting for this, so we make the browser."""
    from Microsoft.Web.WebView2.Core import CoreWebView2Environment, CoreWebView2EnvironmentOptions, CoreWebView2ScrollbarStyle
    from System import Action
    from System.Threading.Tasks import Task, TaskScheduler
    from webview.platforms import edgechromium
    usual = edgechromium.WebView2

    class Browser(usual):
        def EnsureCoreWebView2Async(self, _environment):
            def ordinary():
                traceback.print_exc()
                usual.EnsureCoreWebView2Async(self, None)

            def start(task):
                try:
                    usual.EnsureCoreWebView2Async(self, task.Result)
                except Exception:
                    ordinary()
            try:
                chosen = self.CreationProperties
                # All five, because otherwise Python picks the wrong constructor.
                options = CoreWebView2EnvironmentOptions(chosen.AdditionalBrowserArguments, None, None, False, None)
                options.ScrollBarStyle = CoreWebView2ScrollbarStyle.FluentOverlay
                making = CoreWebView2Environment.CreateAsync(None, chosen.UserDataFolder, options)
                making.ContinueWith(Action[Task[CoreWebView2Environment]](start),
                                    TaskScheduler.FromCurrentSynchronizationContext())
            except Exception:
                ordinary()
    edgechromium.WebView2 = Browser


def unblock(folder: Path) -> None:
    """Windows marks every file from a downloaded zip, and .NET refuses to load such DLLs."""
    for file in folder.rglob("*.dll"):
        try:
            os.remove(f"{file}:Zone.Identifier")
        except OSError:  # not marked, or we may not write here
            pass


def open_window(url: str, data: Path, loaded=None) -> None:
    """Shows the window and only returns when it is closed. `loaded()` hears about every page that is there."""
    look.update(_first_look(data / PLACE))
    window = webview.create_window("PicABird", url, width=SIZE[0], height=SIZE[1], min_size=(480, 500), text_select=True,
                                   background_color=look["background"])
    window.events.shown += _opened
    if sys.platform == "darwin":
        window.events.loaded += lambda: _on_mac(window, _say_when_visible)
    if loaded:
        window.events.loaded += loaded
    if sys.platform == "win32":
        window.events.before_show += lambda: _on_windows(window)
    window.events.before_show += lambda: _put_back(window, data / PLACE)
    window.events.closing += lambda: _remember(window, data / PLACE)
    if sys.platform == "win32":
        window.events.before_show += lambda: _load_directly(window.native)
    if sys.platform == "darwin":
        window.events.before_show += lambda: _change_mac(window, _blend)
        window.events.before_show += lambda: _change_mac(window, _show_page_at_once)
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


def _first_look(file: Path) -> dict:
    """The colours the window opens in: those of last time, unless the computer went from light to dark since."""
    dark = _computer_is_dark()
    try:
        last = json.loads(file.read_text("utf-8"))["look"]
        if _is_colour(last["sidebar"], last["background"]) and not (last.get("follows") and last["dark"] != dark):
            return last
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # the first time
    sidebar, background = USUAL[dark]
    return {"sidebar": sidebar, "background": background, "dark": dark, "width": 0}


def _computer_is_dark() -> bool:
    try:
        if sys.platform == "darwin":
            import AppKit
            return AppKit.NSUserDefaults.standardUserDefaults().stringForKey_("AppleInterfaceStyle") == "Dark"
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
    except OSError:
        pass  # never chosen
    return False


def _is_colour(*texts: str) -> bool:
    return all(re.fullmatch("#[0-9a-fA-F]{6}", text) for text in texts)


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
            if look:
                place["look"] = look
            file.write_text(json.dumps(place), "utf-8")
    except Exception:
        traceback.print_exc()  # the window must always be able to close


def _on_windows(window) -> None:
    """The first time in the middle, and never larger than the screen: with a scale of 150% that is soon too small."""
    global bar
    from System.Drawing import Rectangle
    from System.Windows.Forms import FormStartPosition, Screen
    form = window.native
    screen = Screen.PrimaryScreen.WorkingArea
    width, height = min(form.Width, screen.Width * 19 // 20), min(form.Height, screen.Height * 19 // 20)
    form.StartPosition = FormStartPosition.Manual
    form.Bounds = Rectangle(screen.X + (screen.Width - width) // 2, screen.Y + (screen.Height - height) // 2, width, height)
    if titlebar.possible():
        try:
            bar = titlebar.TitleBar(form)
        except Exception:
            traceback.print_exc()  # then with an ordinary title bar
    # Windows reports every change of its own settings, and pywebview then takes the colours of Windows.
    form.update_title_bar_theme = lambda: _colour(form, **look)
    _colour(form, **look)  # before it is on screen
    form.webview.CoreWebView2InitializationCompleted += lambda sender, args: _follow_full_screen(sender)


def _follow_full_screen(page) -> None:
    if bar and page.CoreWebView2:
        page.CoreWebView2.ContainsFullScreenElementChanged += (
            lambda sender, args: bar.fill_screen(sender.ContainsFullScreenElement))


def _place_on_windows(form, x: int, y: int, width: int, height: int, maximized: bool) -> None:
    from System.Drawing import Rectangle
    from System.Windows.Forms import FormStartPosition, FormWindowState, Screen
    # The title bar must be within reach, or you cannot drag the window.
    strip = Rectangle(x, y, width, 40)
    seen = [Rectangle.Intersect(screen.WorkingArea, strip) for screen in Screen.AllScreens]
    if any(part.Width >= 100 and part.Height >= 20 for part in seen):
        form.StartPosition = FormStartPosition.Manual
        form.Bounds = Rectangle(x, y, width, height)
    if maximized:
        form.WindowState = FormWindowState.Maximized


def _place_from_windows(form) -> dict:
    from System.Windows.Forms import FormWindowState
    if bar and bar.full:
        return {}  # then what it was before still holds
    # If the window fills the screen or is in the taskbar, its size before that counts.
    place = form.Bounds if form.WindowState == FormWindowState.Normal else bar.usual_place() if bar else form.RestoreBounds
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
    AppHelper.callAfter(_change_mac, window, change)


def _change_mac(window, change) -> None:
    """Only on the main thread, where `before_show` already is."""
    from webview.platforms.cocoa import BrowserView
    try:
        view = BrowserView.instances[window.uid]
        change(view.window, view.webview)
    except Exception:
        traceback.print_exc()  # then with an ordinary title bar


def _show_page_at_once(frame, page) -> None:
    """pywebview keeps the page out of the window until it has loaded completely, so you would never see it start."""
    page.setValue_forKey_(False, "drawsBackground")  # until it has drawn something you see the window behind it
    frame.setContentView_(page)
    frame.makeFirstResponder_(page)


def _say_when_visible(frame, page) -> None:
    """The first time WebKit needs a moment between drawing a page and really showing it, up to a second or two. The
    opening screen waits for this before the bird lands, and does so by itself after a while if this fails."""
    import objc
    name = b"_doAfterNextPresentationUpdate:"  # not official
    if not page.respondsToSelector_(name):
        return
    objc.registerMetaDataForSelector(b"WKWebView", name, {"arguments": {2: {"callable": {
        "retval": {"type": b"v"}, "arguments": {0: {"type": b"^v"}}}}}})
    page._doAfterNextPresentationUpdate_(
        lambda: page.evaluateJavaScript_completionHandler_("window.onScreen?.()", None))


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


def colour_window(sidebar: str, background: str, dark: bool, width: int, follows: bool = False) -> None:
    """The title bar on Windows, and what you see when there is no page for a moment; otherwise that is white,
    also when it is dark. `width` is how many pixels of the bar are above the sidebar. `follows`: light or dark is
    what the computer has."""
    global look
    if not has_window() or not _is_colour(sidebar, background):
        return
    look = {"sidebar": sidebar, "background": background, "dark": dark, "width": width, "follows": follows}
    window = webview.windows[0]
    if sys.platform == "darwin":
        def change(frame, page):
            import AppKit
            red, green, blue = (value / 255 for value in titlebar.rgb(background))
            frame.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(red, green, blue, 1))
        _on_mac(window, change)
    else:
        from System import Action
        form, now = window.native, look
        form.BeginInvoke(Action(lambda: _colour(form, **now)))


def _colour(form, sidebar: str, background: str, dark: bool, width: int, **_) -> None:
    from System.Drawing import Color
    form.BackColor = form.webview.DefaultBackgroundColor = Color.FromArgb(255, *titlebar.rgb(background))
    if bar:
        bar.colour(sidebar, background, dark, width)
    else:
        import ctypes
        from ctypes import wintypes
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(form.Handle.ToInt64()), titlebar.DARK, ctypes.byref(ctypes.c_int(dark)), 4)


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
