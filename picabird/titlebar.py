"""Windows 11: the sidebar runs up to the top of the window, as on a Mac.

The usual title bar makes way for a strip of our own above the page. Windows itself still draws
the three buttons on it, so everything they can do keeps working. The part above the sidebar gets
the colour of the sidebar, the rest that of the page.
"""
import ctypes
import sys
import traceback
from ctypes import POINTER, byref, c_int, c_size_t, c_ssize_t, c_uint, c_void_p, wintypes

MOVING, MOVED = 0x46, 0x47
NCCALCSIZE, NCHITTEST, NCMOUSE, NCMOUSELEAVE, DPICHANGED = 0x83, 0x84, range(0xA0, 0xAA), 0x2A2, 0x2E0
CLIENT, CAPTION, LEFT, RIGHT, TOP, TOPLEFT, TOPRIGHT = 1, 2, 10, 11, 12, 13, 14
DARK, CAPTION_COLOUR, BACKDROP = 20, 35, 38     # for DwmSetWindowAttribute
MINIMISE, MAXIMISE, CLOSE = 8, 9, 20            # the three buttons, from left to right
POINTED, PRESSED, RELEASED, COMMAND = 0xA0, 0xA1, 0xA2, 0x112
DOES = {MINIMISE: 0xF020, MAXIMISE: 0xF120, CLOSE: 0xF060}      # in a maximised window
FRAME_CHANGED = 0x20 | 0x10 | 0x4               # and stay in the same layer, without becoming active
EDGES = 0x40000 | 0xC00000                      # the edges and the title bar, gone in full screen


def possible() -> bool:
    """Only Windows 11 can give the buttons another background."""
    return sys.platform == "win32" and sys.getwindowsversion().build >= 22000


def rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


class _Pixel(ctypes.Structure):
    """A picture of one pixel, as BITMAPINFOHEADER."""
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6)]


class _Watch(ctypes.Structure):
    """Asks Windows to say when the mouse leaves the bar, as TRACKMOUSEEVENT."""
    _fields_ = [("size", wintypes.DWORD), ("what", wintypes.DWORD), ("window", wintypes.HWND), ("time", wintypes.DWORD)]


class TitleBar:
    """Everything here runs on the thread of the window."""

    def __init__(self, form) -> None:
        self.form, self.handle = form, wintypes.HWND(form.Handle.ToInt64())
        self.sidebar, self.background, self.dark, self.width = "#ebebee", "#f5f5f7", False, 0
        self.full = None        # in full screen: how the window was before
        self.normal = True      # neither maximised nor in the taskbar
        self.restoring = False
        # In a window that fills the screen: the button under the mouse, and the one you hold down.
        self.pointed = self.pressed = None
        self.user32, self.dwm, self.gdi = (ctypes.WinDLL(name) for name in ("user32", "dwmapi", "gdi32"))
        message = [wintypes.HWND, c_uint, c_size_t, c_ssize_t]
        self.dwm.DwmDefWindowProc.argtypes = [*message, POINTER(c_ssize_t)]
        self.user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, c_int, c_int, c_int, c_int, c_uint]
        self.gdi.StretchDIBits.argtypes = [wintypes.HDC, *[c_int] * 8, c_void_p, c_void_p, c_uint, wintypes.DWORD]
        comctl32 = ctypes.WinDLL("comctl32")
        self.usual = comctl32.DefSubclassProc
        self.usual.argtypes, self.usual.restype = message, c_ssize_t
        kind = ctypes.WINFUNCTYPE(c_ssize_t, *message, c_size_t, c_size_t)
        self.receiver = kind(self._message)     # must keep existing as long as the window
        comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, kind, c_size_t, c_size_t]
        if not comctl32.SetWindowSubclass(self.handle, self.receiver, 1, 0):
            raise OSError("no title bar of our own")
        self.dpi = self.user32.GetDpiForWindow(self.handle)
        form.Paint += self._paint
        form.Resize += lambda sender, args: (self._fit(), self._colour_bar())
        self._fit()
        self._frame_changed()

    def _frame_changed(self) -> None:
        self.user32.SetWindowPos(self.handle, None, 0, 0, 0, 0, FRAME_CHANGED | 0x3)

    def _metric(self, number: int) -> int:
        return self.user32.GetSystemMetricsForDpi(number, self.dpi)

    def _edge(self) -> int:
        """How thick the edge is with which you change the size."""
        return self._metric(33) + self._metric(92)

    def _height(self) -> int:
        if self.full:
            return 0
        # A window that fills the screen has its edges outside the screen.
        return self._metric(4) + (0 if self.user32.IsZoomed(self.handle) else self._edge())

    def _fit(self) -> None:
        from System.Windows.Forms import Padding
        if self.user32.IsIconic(self.handle):
            return
        height = self._height()
        if self.form.Padding.Top != height:
            self.form.Padding = Padding(0, height, 0, 0)
            self.dwm.DwmExtendFrameIntoClientArea(self.handle, byref((c_int * 4)(0, 0, height, 0)))
            self.form.Invalidate()

    def _message(self, handle, message, first, second, _id, _data) -> int:
        try:
            answer = self._own_answer(handle, message, first, second)
        except Exception:
            traceback.print_exc()
            answer = None
        return self.usual(handle, message, first, second) if answer is None else answer

    def _own_answer(self, handle, message, first, second) -> int | None:
        if message == MOVING and self.restoring:
            ctypes.c_uint.from_address(second + 32).value |= 0x3     # WINDOWPOS.flags: same size and place
        if message == MOVED:
            normal = not self.user32.IsZoomed(handle) and not self.user32.IsIconic(handle)
            if normal and not self.normal:
                # Windows has put the window back already. WinForms does it once more, but then makes it
                # higher every time, because it adds the title bar that is no longer there.
                self.restoring = True
            self.normal = normal
            try:
                return self.usual(handle, message, first, second)
            finally:
                self.restoring = False
        if message == NCCALCSIZE and first and not self.full:
            # The page gets the place of the title bar; the other edges stay.
            area = wintypes.RECT.from_address(second)
            top = area.top
            answer = self.usual(handle, message, first, second)
            area.top = top + (self._edge() if self.user32.IsZoomed(handle) else 0)
            return answer
        if message in NCMOUSE or message in (NCHITTEST, NCMOUSELEAVE):
            answer = c_ssize_t()
            if not self.full and self.dwm.DwmDefWindowProc(handle, message, first, second, byref(answer)):
                return answer.value     # the three buttons
        if message in (POINTED, NCMOUSELEAVE):
            self._point(first if message == POINTED and first in DOES and self.user32.IsZoomed(handle) else None)
        if message in (PRESSED, RELEASED) and first in DOES and self.user32.IsZoomed(handle):
            before, self.pressed = self.pressed, first if message == PRESSED else None
            if message == RELEASED and before == first:
                self.user32.PostMessageW(self.handle, COMMAND, DOES[first], 0)
            return 0
        if message == NCHITTEST and not self.full:
            place = self.usual(handle, message, first, second)
            area = wintypes.RECT()
            self.user32.GetWindowRect(handle, byref(area))
            down = ctypes.c_short(second >> 16).value - area.top
            if self.user32.IsZoomed(handle):
                button = self._button(ctypes.c_short(second & 0xFFFF).value - area.left - self._edge(), down)
                if button:
                    return button
            if down < self._edge() and not self.user32.IsZoomed(handle):
                return {CLIENT: TOP, LEFT: TOPLEFT, RIGHT: TOPRIGHT}.get(place, place)
            return CAPTION if place == CLIENT else place
        if message == DPICHANGED:
            # To a screen with another scale: Windows says which size fits there.
            self._rescale(first & 0xFFFF, wintypes.RECT.from_address(second))
            return 0
        return None

    def _buttons(self) -> tuple[int, int, int]:
        """Where the three buttons are in a window that fills the screen: left, width of one, and height."""
        area = wintypes.RECT()
        self.dwm.DwmGetWindowAttribute(self.handle, 5, byref(area), 16)
        return area.left, (area.right - area.left - self._edge()) // 3, area.bottom

    def _point(self, button: int | None) -> None:
        if button == self.pointed:
            return
        self.pointed = button
        if button:
            watch = _Watch(ctypes.sizeof(_Watch), 0x12, self.handle, 0)
            self.user32.TrackMouseEvent(byref(watch))
        self.form.Invalidate()

    def _button(self, across: int, down: int) -> int | None:
        """In a window that fills the screen Windows draws the buttons, but does nothing when you point at them."""
        left, width, height = self._buttons()
        if across < left or down >= height:
            return None
        return (MINIMISE, MAXIMISE, CLOSE)[min((across - left) // width, 2)]

    def _rescale(self, dpi: int, area) -> None:
        from System.Drawing import Size
        smallest, old = self.form.MinimumSize, self.dpi
        self.dpi = dpi
        self.form.MinimumSize = Size(smallest.Width * dpi // old, smallest.Height * dpi // old)
        self.user32.SetWindowPos(self.handle, None, area.left, area.top, area.right - area.left,
                                 area.bottom - area.top, FRAME_CHANGED)
        self._fit()

    def _paint(self, sender, args) -> None:
        height, wide = self._height(), self.form.ClientSize.Width
        if not height:
            return
        canvas = args.Graphics.GetHdc()
        try:
            left = 0 if self._one_colour() else self.width
            red, green, blue = rgb(self.sidebar)
            self._fill(canvas, 0, left, height, 0xFF000000 | red << 16 | green << 8 | blue)
            self._fill(canvas, left, wide - left, height, 0)    # see-through: there you see the bar of Windows
            if self.pointed and self.user32.IsZoomed(self.handle):
                left, width, _ = self._buttons()
                left += (MINIMISE, MAXIMISE, CLOSE).index(self.pointed) * width
                # Half see-through, so the drawing on the button stays visible. The colour already has that in it.
                colour = 0xB4951410 if self.pointed == CLOSE else 0x1E1E1E1E if self.dark else 0x17000000
                self._fill(canvas, left, width, height, colour)
        finally:
            args.Graphics.ReleaseHdc(canvas)

    def _fill(self, canvas, left: int, width: int, height: int, colour: int) -> None:
        """With transparency, which an ordinary brush does not have."""
        pixel = _Pixel(40, 1, 1, 1, 32)
        self.gdi.StretchDIBits(canvas.ToInt64(), left, 0, width, height, 0, 0, 1, 1,
                               byref(wintypes.DWORD(colour)), byref(pixel), 0, 0xCC0020)

    def _one_colour(self) -> bool:
        """In a narrow window the sidebar is a bar at the top, as wide as the page."""
        return self.width >= self.form.ClientSize.Width

    def colour(self, sidebar: str, background: str, dark: bool, width: int) -> None:
        self.sidebar, self.background, self.dark, self.width = sidebar, background, dark, width
        self._colour_bar()
        self.form.Invalidate()

    def _colour_bar(self) -> None:
        red, green, blue = rgb(self.sidebar if self._one_colour() else self.background)
        # No see-through material, or you see your desktop instead of this colour.
        for what, value in ((BACKDROP, 1), (DARK, int(self.dark)), (CAPTION_COLOUR, blue << 16 | green << 8 | red)):
            self.dwm.DwmSetWindowAttribute(self.handle, what, byref(c_int(value)), 4)

    def fill_screen(self, on: bool) -> None:
        """A photo in full screen: without edges, over the whole screen."""
        if on == bool(self.full):
            return
        user32, now = self.user32, (wintypes.DWORD * 11)(44)    # WINDOWPLACEMENT
        if on:
            from System.Windows.Forms import Screen
            screen = Screen.FromControl(self.form).Bounds
            user32.GetWindowPlacement(self.handle, byref(now))
            self.full = now, user32.GetWindowLongW(self.handle, -16)
            user32.SetWindowLongW(self.handle, -16, self.full[1] & ~EDGES)
            user32.SetWindowPos(self.handle, None, screen.X, screen.Y, screen.Width, screen.Height, FRAME_CHANGED)
        else:
            (now, style), self.full = self.full, None
            user32.SetWindowLongW(self.handle, -16, style)
            user32.SetWindowPlacement(self.handle, byref(now))
            self._frame_changed()
        self._fit()

    def usual_place(self):
        """Where the window goes when it no longer fills the screen."""
        from System.Drawing import Rectangle
        from System.Windows.Forms import Screen
        now = (c_int * 11)(44)      # WINDOWPLACEMENT
        self.user32.GetWindowPlacement(self.handle, byref(now))
        left, top, right, bottom = now[7:11]
        # Measured from the part of the screen without the taskbar.
        area, screen = Screen.PrimaryScreen.WorkingArea, Screen.PrimaryScreen.Bounds
        return Rectangle(left + area.X - screen.X, top + area.Y - screen.Y, right - left, bottom - top)
