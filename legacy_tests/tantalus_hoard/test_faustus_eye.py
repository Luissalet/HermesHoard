"""Faustus looks at the open window too: its verdict is asked over the copilot contract and put in common with Hermes's."""

from __future__ import annotations

import json

import httpx

from .conftest import T0
from .test_open_window import MEW, MEWTWO, OUT, ULTRA, URL, make, page_text, swap_clock

from tantalus_hoard.faustus_eye import LOOK_EVERY_S, FaustusEye, parse_answer


def verdict_rows(**status):
    rows = []
    for short, title, price in (("mew", MEW, 49.99), ("mewtwo", MEWTWO, 49.99), ("ultra", ULTRA, 249.99)):
        st = status.get(short, "out_of_stock")
        rows.append({"title": title, "price": price, "status": st, "evidence": "Añadir" if st == "in_stock" else OUT,
                     "where": status.get(short + "_where", "lista")})
    return rows


class FakeFaustus:
    """The copilot contract of Faustus: a conversation, then a streamed turn whose text ends with the JSON verdict."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.turns: list[dict] = []
        self.conversations = 0
        self.archived: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/hoard-copilot/conversations":
            self.conversations += 1
            return httpx.Response(200, json={"session_id": f"s{self.conversations}", "model": "deepseek-v4.1-flash"})
        if request.url.path.endswith("/archive"):
            self.archived.append(request.url.path.split("/")[-2])
            return httpx.Response(200, json={"status": "archived"})
        if request.url.path == "/api/chat_stream":
            self.turns.append(json.loads(request.content))
            answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
            text = "Miro la pestaña…" + json.dumps(answer, ensure_ascii=False)
            body = "".join(f"data: {json.dumps({'delta': text[i:i + 40]})}\n\n" for i in range(0, len(text), 40)) + "data: [DONE]\n\n"
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        return httpx.Response(404)


def attach(svc, answers, every=0.0):
    fake = FakeFaustus(answers)
    eye = FaustusEye(svc.store, clock=lambda: svc.clock(), look_every_s=lambda: every, transport=httpx.MockTransport(fake.handler), run_inline=True)
    svc.engine.faustus_eye = eye
    return fake, eye


def test_parse_answer_takes_the_last_json_with_rows():
    text = 'Pienso… {"x": 1} y al final {"rows": [{"title": "A", "status": "in_stock"}], "notes": "ok"}'
    assert parse_answer(text)["rows"][0]["title"] == "A"
    assert parse_answer("sin json") is None


def test_each_check_asks_faustus_with_hermes_reading_and_agreement_counts(svc):
    w, t = make(svc, [page_text(), page_text(), page_text(mew="Añadir")])
    fake, eye = attach(svc, [{"rows": verdict_rows(), "notes": ""}, {"rows": verdict_rows(mew="in_stock"), "notes": "ficha ok"}])
    svc.engine.check_target(t["id"])                       # Hermes reads, then Faustus looks (inline in tests)
    assert len(fake.turns) == 1 and URL in fake.turns[0]["message"] and MEW in fake.turns[0]["message"]
    assert fake.turns[0]["mode"] == "agent" and eye.latest(t["id"])["ok"]
    swap_clock(svc, T0 + 300)
    svc.engine.check_target(t["id"])                       # merges look 1 (all out: agrees), asks look 2
    swap_clock(svc, T0 + 600)
    res = svc.engine.check_target(t["id"])                 # Hermes reads Mew buyable; look 2 said the same
    [event] = [svc.store.event(e) for e in res["events"]]
    assert event["type"] == "RESTOCK" and event["title"] == MEW
    assert "Faustus lo ve igual" in " ".join(event["data"]["evidence"])
    assert any(f["key"] == "faustus_agrees" for f in event["data"]["factors"])
    check = svc.store.target(t["id"])["extra"]["faustus_check"]
    assert check["merged"] and check["agree"] == 3


def test_faustus_seeing_it_on_the_product_page_alerts_after_two_looks(svc):
    w, t = make(svc, [page_text()])                          # the list keeps saying "Agotado"
    fake, eye = attach(svc, [{"rows": verdict_rows(mew="in_stock", mew_where="ficha"), "notes": "la ficha deja añadir"}])
    svc.engine.check_target(t["id"])                       # look 1 stored; Faustus sees Mew buyable -> next check now
    assert svc.store.target(t["id"])["next_check_ts"] <= T0
    swap_clock(svc, T0 + 30)
    first = svc.engine.check_target(t["id"])               # merges look 1: one look only -> no alert, read again soon
    assert first["events"] == [] and svc.store.target(t["id"])["extra"]["faustus_check"]["flagged"] == 1
    swap_clock(svc, T0 + 90)
    second = svc.engine.check_target(t["id"])              # merges look 2 (asked at the previous check): confirmed
    [event] = [svc.store.event(e) for e in second["events"]]
    assert event["type"] == "RESTOCK" and event["title"] == MEW and event["status"] == "confirmed"
    assert any(f["key"] == "faustus_twice" for f in event["data"]["factors"])
    assert "Faustus (ficha)" in " ".join(event["data"]["evidence"])


def test_faustus_unavailable_is_said_and_hermes_keeps_watching(svc):
    w, t = make(svc, [page_text(), page_text(mew="Añadir")])
    fake, eye = attach(svc, [{"rows": [], "notes": "la extensión no está conectada"}])
    svc.engine.check_target(t["id"])
    swap_clock(svc, T0 + 300)
    [event] = [svc.store.event(e) for e in svc.engine.check_target(t["id"])["events"]]
    assert event["type"] == "RESTOCK" and event["title"] == MEW
    check = svc.store.target(t["id"])["extra"]["faustus_check"]
    assert not check["merged"] and "extensión" in check["reason"]


def test_a_new_faustus_conversation_every_few_looks(svc):
    w, t = make(svc, [page_text()])
    fake, eye = attach(svc, [{"rows": verdict_rows(), "notes": ""}])
    for i in range(8):
        swap_clock(svc, T0 + 300 * i)
        svc.engine.check_target(t["id"])
    assert fake.conversations == 2 and len(fake.turns) == 8 and fake.archived == ["s1"]


def test_a_buyable_row_hermes_does_not_follow_brings_the_check_forward_once_not_every_look(svc):
    shelf = {"title": "Estantería roble 75x50 cm", "price": 26.9, "status": "in_stock", "evidence": "Añadir", "where": "lista"}
    w, t = make(svc, [page_text()])
    fake, eye = attach(svc, [{"rows": verdict_rows() + [shelf], "notes": ""}])
    svc.engine.check_target(t["id"])                       # first look: the shelf is new -> merge it now
    assert svc.store.target(t["id"])["next_check_ts"] <= T0
    swap_clock(svc, T0 + 30)
    svc.engine.check_target(t["id"])                       # second look says the same: nothing new
    assert svc.store.target(t["id"])["next_check_ts"] >= T0 + 30 + 240


def test_the_same_reading_is_not_looked_at_again_until_the_hour_or_a_change(svc):
    w, t = make(svc, [page_text()] * 14 + [page_text(mew="Añadir")])
    fake, eye = attach(svc, [{"rows": verdict_rows(), "notes": ""}], every=LOOK_EVERY_S)
    for i in range(12):                                      # 55 minutes of the same list
        swap_clock(svc, T0 + 300 * i)
        svc.engine.check_target(t["id"])
    assert len(fake.turns) == 1
    swap_clock(svc, T0 + 3600)
    svc.engine.check_target(t["id"])
    assert len(fake.turns) == 2                              # the hour
    swap_clock(svc, T0 + 3900)
    svc.engine.check_target(t["id"])
    assert len(fake.turns) == 2
    swap_clock(svc, T0 + 4200)
    res = svc.engine.check_target(t["id"])                   # Hermes reads Mew buyable: alerted now, and Faustus looks now
    assert [svc.store.event(e)["type"] for e in res["events"]] == ["RESTOCK"] and len(fake.turns) == 3


def test_without_the_extension_the_looks_wait_longer_each_time_and_come_back_alone(svc):
    blind = {"rows": [], "notes": "browser_session devuelve extension_unavailable"}
    w, t = make(svc, [page_text()])
    fake, eye = attach(svc, [blind] * 6 + [{"rows": verdict_rows(), "notes": ""}], every=LOOK_EVERY_S)
    asked = []
    for i in range(24 * 12):                                 # a whole day, a check every five minutes
        swap_clock(svc, T0 + 300 * i)
        before = len(fake.turns)
        svc.engine.check_target(t["id"])
        if len(fake.turns) > before:
            asked.append(300 * i)
    assert asked[:7] == [0, 300, 1200, 3000, 6600, 10200, 13800]      # 5, 15, 30 and then every 60 minutes
    assert eye.blind() == {} and eye.latest(t["id"])["ok"]             # the first look that works ends the wait
    assert len(asked) <= 28                                            # it was one every five minutes: 288


def test_every_target_waits_while_faustus_cannot_see_the_browser(svc):
    w, t = make(svc, [page_text()])
    fake, eye = attach(svc, [{"rows": [], "notes": "extension_unavailable"}], every=LOOK_EVERY_S)
    svc.engine.check_target(t["id"])
    assert eye.blind()["since"] == T0 and not eye.due("another-target", "x") and not eye.due(t["id"], "x", "recheck")
    swap_clock(svc, T0 + 300)
    assert eye.due("another-target", "x")
    svc.engine.check_target(t["id"])
    reason = svc.store.target(t["id"])["extra"]["faustus_check"]["reason"]
    assert "no ve el navegador desde" in reason and "extensión" in reason


def test_it_says_who_asks_and_reads_the_answer_of_a_stopped_request(svc):
    w, t = make(svc, [page_text()])
    fake, eye = attach(svc, [{"rows": [], "notes": ""}])
    paused = {"type": "request_paused", "cause": {"kind": "extension"}, "checks_itself": True, "retry_after_s": 60,
              "text": "No se ha hecho: la extensión del navegador no está conectada (3 veces seguidas)."}
    created = []

    def handler(request):
        if request.url.path == "/api/hoard-copilot/conversations":
            created.append(json.loads(request.content))
        if request.url.path == "/api/chat_stream":
            fake.turns.append(json.loads(request.content))
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in (paused, {"delta": paused["text"]})) + "data: [DONE]\n\n"
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        return fake.handler(request)
    eye.transport = httpx.MockTransport(handler)
    svc.engine.check_target(t["id"])
    assert created[0]["origin"] == fake.turns[0]["origin"]
    assert created[0]["origin"]["kind"] == "app" and created[0]["origin"]["key"] == f"look:{t['id']}"
    verdict = eye.latest(t["id"])
    assert not verdict["ok"] and verdict["error"] == paused["text"] and verdict["blind_since"]
    assert eye.blind()["retry_at"] <= T0 + 60, "Faustus checks the cause itself: Hermes asks again soon"
