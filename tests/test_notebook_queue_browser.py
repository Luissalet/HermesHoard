"""What is corrected on the phone while an earlier correction is still going out. Run with HERMES_BROWSER_TEST=1."""
import os
import socket
import threading

import pytest
import uvicorn

from hermes_hoard.app import create_app


@pytest.mark.skipif(os.getenv("HERMES_BROWSER_TEST") != "1", reason="requires Playwright and a browser")
def test_the_last_correction_is_the_one_that_stays(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    for name in ("TANTALUS_SCHEDULER", "PHILEAS_SCHEDULER", "HOARD_EVENTS"):
        monkeypatch.setenv(name, "0")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path, port=port), log_level="error", port=port))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("HERMES_TEST_CHANNEL") or None, headless=True)
            page = browser.new_page(service_workers="block")
            page.goto(f"http://127.0.0.1:{port}/cuaderno/")
            ident = page.evaluate("async () => { const { id } = await Cola.addText('one'); await Cola.send(); return id; }")
            page.evaluate("""async (id) => {
                const own = window.fetch;
                let left;
                const going = new Promise((r) => { left = r; });
                window.fetch = async (...asked) => {
                    if (asked[1]?.method === 'PUT' && String(asked[1].body).includes('two')) { left(); await new Promise((r) => setTimeout(r, 600)); }
                    return own(...asked);
                };
                await Cola.edit(id, { text: 'two' });
                const sent = Cola.send();
                await going;
                await Cola.edit(id, { text: 'three' });
                await sent; await Cola.send();
            }""", ident)
            day = page.evaluate("(id) => Cola.get(id).then((i) => Cola.dayOf(i.meta.local))", ident)
            read = lambda: page.request.get(f"http://127.0.0.1:{port}/api/journal/days/{day}").text()  # noqa: E731
            for _ in range(30):                                  # the page may be sending on its own at that moment
                if "three" in read():
                    break
                page.wait_for_timeout(200)
            assert "three" in read()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(10)
