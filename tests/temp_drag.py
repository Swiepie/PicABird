"""Temporary. control: a drag between two plain windows without a web page, as the first drag on this computer."""
import os, time, threading, subprocess
import AppKit, objc, Quartz
from picabird import dragout, desktop
V = os.environ["DRAG_DEBUG"]
T = time.monotonic()
def log(*a): print(f"   {time.monotonic()-T:.2f}", *a, flush=True)
P = dragout._source()
class Loud(P):
    def draggingSession_willBeginAtPoint_(self, s, p): log("will begin", p)
    def draggingSession_endedAtPoint_operation_(self, s, p, o):
        log("ended", p, o, AppKit.NSEvent.pressedMouseButtons()); self.ended()
dragout._source = lambda: Loud
JPG = "/tmp/control.jpg"
from PIL import Image
Image.new("RGB", (900, 600), "red").save(JPG)
real, release = dragout._on_mac, dragout._release
def on_mac(frame, page, files, done):
    kinds = page.registeredDraggedTypes()
    if V == "icon": files = [(p, "/none") for p, _ in files]
    if V in ("unregister", "both"):
        page.unregisterDraggedTypes()
        def after(f, p):
            page.registerForDraggedTypes_(kinds); release(frame, page)
        dragout._release = after
    elif V == "view":
        dragout._release = lambda f, p: release(frame, page)
    log("start")
    real(frame, page.superview() if V in ("view", "both") else page, files, done)
dragout._on_mac = on_mac
from tests import drag_check as d
class Watch(d.OnMac):
    def _target(self):
        super()._target()
        view = self.target.contentView()
        cls = view.__class__
        def draggingEntered_(self, info):
            log("TARGET entered", info.draggingSourceOperationMask()); return 1
        def draggingExited_(self, info): log("TARGET exited")
        def prepareForDragOperation_(self, info): log("TARGET prepare"); return True
        def draggingEnded_(self, info): log("TARGET ended")
        objc.classAddMethods(cls, [draggingEntered_, draggingExited_, prepareForDragOperation_, draggingEnded_])
        def front():
            info = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
            return [(w["kCGWindowOwnerName"], w.get("kCGWindowName"), w["kCGWindowLayer"], dict(w["kCGWindowBounds"])) for w in info][:14]
        log("WINDOWS", *front())
        self.front = front
    def button(self, x, y, down):
        if not down:
            if V == "hover": time.sleep(4)
            log("button up at", x, y, "windows", [w[:3] for w in self.front()][:8])
        super().button(x, y, down)
d.OnMac = Watch
d.watchdog = None
real_init = Watch.__init__
def init(self, window):
    real_init(self, window)
    if V.startswith("finder"):
        from pathlib import Path
        from PyObjCTools import AppHelper
        win = self.native.window
        def small():
            self.target.orderOut_(None)
            win.setFrame_display_(((0, 100), (640, 560)), True)
        AppHelper.callAfter(small); time.sleep(3)
        import webview
        ask = webview.windows[0].evaluate_js
        webview.windows[0].load_url(d.URL + "trips/1"); time.sleep(4)
        self.place = 850, 420
        desk = Path.home() / "Desktop"
        log("desktop before", [p.name for p in desk.glob("*.jpg")])
        for n in range(3):
            x, y = ask(f"(() => {{ const r = document.querySelectorAll('.thumb')[{n}].getBoundingClientRect(); return [r.left + r.width / 2, r.top + 40] }})()")
            x, y = self.on_screen(x, y, 1)
            self.move(x, y, False); time.sleep(.3); self.button(x, y, True); time.sleep(.2)
            tx, ty = self.place
            for i in range(1, 31): self.move(x + (tx-x)*i/30, y + (ty-y)*i/30, True); time.sleep(.05)
            for by in (1, 0) * 4: self.move(tx + by, ty, True); time.sleep(.15)
            self.button(tx, ty, False); time.sleep(4)
            log("DESKTOP after ok?", n, "from", x, y, sorted(p.name for p in desk.glob("*.jpg")))
        d.finish()
    if V == "click":
        time.sleep(3)
        for down in (True, False): self.move(500, 700, False); time.sleep(.2); super(Watch, self).button(500, 700, down)
    if V != "control": return
    from PyObjCTools import AppHelper
    class From(AppKit.NSView):
        def mouseDown_(self, e): log("control down")
        def mouseDragged_(self, e):
            if getattr(self, "busy", False): return
            if V == "control":  # later, as with the page
                self.busy = True
                AppHelper.callLater(0.05, self.go_, e)
        def go_(self, e):
            self.busy = True
            item = AppKit.NSDraggingItem.alloc().initWithPasteboardWriter_(AppKit.NSURL.fileURLWithPath_(JPG))
            item.setDraggingFrame_contents_(((0, 0), (64, 64)), AppKit.NSWorkspace.sharedWorkspace().iconForFile_(JPG))
            s = Loud.alloc().init(); s.ended = lambda: None; self.src = s
            self.beginDraggingSessionWithItems_event_source_([item], e, s)
    def make():
        w = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((300, 300), (150, 150)), 0, 2, False)
        w.setContentView_(From.alloc().initWithFrame_(((0, 0), (150, 150)))); w.setLevel_(3); w.orderFrontRegardless(); self.w = w
    AppHelper.callAfter(make); time.sleep(3)
    x, y = 375, self.height - 375; tx, ty = self.place
    self.move(x, y, False); time.sleep(.3); self.button(x, y, True); time.sleep(.2)
    for i in range(1, 31): self.move(x + (tx-x)*i/30, y + (ty-y)*i/30, True); time.sleep(.05)
    for by in (1, 0) * 4: self.move(tx + by, ty, True); time.sleep(.15)
    self.button(tx, ty, False); time.sleep(2)
    log("CONTROL received", d.received)
    AppHelper.callAfter(self.w.orderOut_, None); time.sleep(1)
Watch.__init__ = init
if V == "event":
    kind, last = AppKit.NSEvent, []
    def watch(e): last[:] = [e]; return e
    keep = kind.addLocalMonitorForEventsMatchingMask_handler_(AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskLeftMouseDragged, watch)
    class E:
        def __getattr__(self, n): return getattr(kind, n)
        def mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(self, t, *a):
            if t == AppKit.NSEventTypeLeftMouseDragged and last: log("genuine", last[0].type()); return last[0]
            return kind.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(t, *a)
    AppKit.NSEvent = E()
if V == "far":
    src = open(d.__file__).read().replace('".thumb", 1, "21.jpg"', '".thumb", 0, "20.jpg"')
    old = d.OnMac; exec(compile(src, d.__file__, "exec"), d.__dict__); d.OnMac = old
d.main()
