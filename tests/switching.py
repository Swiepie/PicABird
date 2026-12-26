"""Looks at the screen while the window goes from page to page. With dark colours nothing may be white then."""
import time

from PIL import ImageGrab

PAGES = ["/photos", "/map", "/overview", "/locations", "/", "/species/table", "/review", "/settings"]


def white_moments(window, place) -> list[str]:
    """`place()` gives a small part of the page as (left, top, right, bottom), in pixels of the whole screen."""
    found, looks = [], 0
    for page in PAGES * 2:
        # Not at once: a script while changing pages never gets an answer.
        window.evaluate_js(f"setTimeout(() => document.querySelector('.sidebar a[href=\"{page}\"], .segments a[href=\"{page}\"]')?.click(), 100), 1")
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            part = ImageGrab.grab().convert("RGB").crop(place())
            looks += 1
            if min(low for low, _ in part.getextrema()) > 200:
                found.append(page)
        time.sleep(0.3)
    print("looked", looks, "times while changing pages; white at", found, flush=True)
    print(window.evaluate_js("navigator.userAgent + ' transitions: ' + ('onpagereveal' in window)"), flush=True)
    return found
