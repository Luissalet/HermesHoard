"""Draw the notebook's icons (home screen and shortcuts) from the same strokes the page uses."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "hermes_hoard" / "web" / "cuaderno"
PAGE = ('<path d="M150 104h190l58 58v246H150z" fill="#e2e0d9"/><path d="M340 104v58h58z" fill="#c9c6bc"/>'
        '<path d="M190 352c26-6 30-44 58-48s36 30 62 12 20-62 52-74" fill="none" stroke="#232321" stroke-width="13" stroke-linecap="round" stroke-dasharray="1 25"/>'
        '<circle cx="190" cy="352" r="13" fill="#232321"/><circle cx="362" cy="242" r="16" fill="#c58b18"/><path d="M190 196h112M190 230h74" stroke="#8d8a80" stroke-width="11" stroke-linecap="round"/>')
STROKES = {"foto": "M4 8h3.500L9 5.500h6L16.500 8H20v11H4zM12 10a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7z",
           "voz": "M12 4a2.500 2.500 0 0 0-2.500 2.500v5a2.500 2.500 0 0 0 5 0v-5A2.500 2.500 0 0 0 12 4zM6 11.500a6 6 0 0 0 12 0M12 17.500V20.500",
           "escribir": "M5 19l1-4L16 5l3 3L9 18zM13.500 7.500l3 3"}


def main():
    with sync_playwright() as play:
        browser = play.chromium.launch()

        def draw(name, size, svg):
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(f'<body style="margin:0">{svg}</body>')
            page.screenshot(path=str(OUT / name), omit_background=True)
            page.close()
        for size in (192, 512):
            draw(f"icono-{size}.png", size, f'<svg viewBox="0 0 512 512" width="{size}" height="{size}" style="display:block"><rect width="512" height="512" rx="96" fill="#2a2a29"/>{PAGE}</svg>')
        draw("icono-mask-512.png", 512, f'<svg viewBox="0 0 512 512" width="512" height="512" style="display:block"><rect width="512" height="512" fill="#2a2a29"/><g transform="translate(51 51) scale(.8)">{PAGE}</g></svg>')
        for name, path in STROKES.items():
            draw(f"{name}-96.png", 96, f'<svg viewBox="0 0 96 96" width="96" height="96" style="display:block"><circle cx="48" cy="48" r="48" fill="#2a2a29"/><g transform="translate(18 18) scale(2.5)" fill="none" stroke="#ecebe8" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="{path}"/></g></svg>')
        browser.close()
    print("ok", OUT)


if __name__ == "__main__":
    sys.exit(main())
