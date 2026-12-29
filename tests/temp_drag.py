"""Temporary."""
import os, time, runpy
import AppKit, objc
from picabird import dragout
from PIL import ImageGrab
V = os.environ["DRAG_DEBUG"]
T = time.monotonic()
def log(*a): print(f"   {time.monotonic()-T:.2f}", *a, flush=True)
P = dragout._source()
class Loud(P):
    n = 0
    def draggingSession_willBeginAtPoint_(self, s, p): log("will begin", p)
    def draggingSession_movedToPoint_(self, s, p):
        Loud.n += 1
        if Loud.n % 5 == 1: log("moved", p, AppKit.NSEvent.pressedMouseButtons())
    def draggingSession_endedAtPoint_operation_(self, s, p, o):
        log("ended", p, o, AppKit.NSEvent.pressedMouseButtons()); self.ended()
dragout._source = lambda: Loud
if V == "noshot":
    ImageGrab.grab = lambda *a, **k: type("X", (), {"save": lambda *a: None})()
real = dragout._on_mac
def on_mac(frame, page, files, done):
    e = AppKit.NSApplication.sharedApplication().currentEvent()
    log("start", [str(p) for p, _ in files], "current event", e)
    real(frame, page, files, done)
    log("session made")
dragout._on_mac = on_mac
if V == "current":
    kind = AppKit.NSEvent
    class E:
        def __getattr__(self, n): return getattr(kind, n)
        def mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(self, t, *a):
            if t == AppKit.NSEventTypeLeftMouseDragged and Loud.last is not None: return Loud.last
            return kind.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(t, *a)
    Loud.last = None
    def watch(e):
        Loud.last = e
        return e
    AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskLeftMouseDown, watch)
    AppKit.NSEvent = E()
runpy.run_module("tests.drag_check", run_name="__main__")
