"""The AI chat, against a stand-in for the servers of Anthropic and OpenAI (no key,
no internet), and with a stand-in for the computer's password store."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import keyring
import pytest
from keyring.backend import KeyringBackend

from vocab import ai, decks
from vocab.decks import DeckConfig
from vocab.store import DEFAULT_BHSA_DB, Store

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
USER = [{"role": "user", "content": "Why?"}]


class Passwords(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.saved = {}

    def get_password(self, service, name):
        return self.saved.get((service, name))

    def set_password(self, service, name, password):
        self.saved[service, name] = password

    def delete_password(self, service, name):
        del self.saved[service, name]


@pytest.fixture(autouse=True)
def passwords(monkeypatch):
    before, fake = keyring.get_keyring(), Passwords()
    keyring.set_keyring(fake)
    monkeypatch.setattr(ai, "_session_keys", {})
    yield fake
    keyring.set_keyring(before)


def claude_events(pieces, stop="end_turn"):
    yield {"type": "message_start", "message": {
        "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}
    yield {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
    for p in pieces:
        yield {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}}
    yield {"type": "content_block_stop", "index": 0}
    yield {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
           "usage": {"output_tokens": 5}}
    yield {"type": "message_stop"}


def chatgpt_events(pieces):
    for n, p in enumerate(pieces):
        yield {"type": "response.output_text.delta", "delta": p, "item_id": "i", "output_index": 0,
               "content_index": 0, "sequence_number": n, "logprobs": []}


@pytest.fixture
def server(monkeypatch):
    """`requests` holds what was sent; `status`, `stop` and `pause` decide the answer."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            srv.requests.append((self.path, dict(self.headers), body))
            if srv.status != 200:
                data = json.dumps({"type": "error", "error": {"type": "x", "message": srv.message}}).encode()
                self.send_response(srv.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("x-should-retry", "false")
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            events = (claude_events(srv.pieces, srv.stop) if "messages" in self.path
                      else chatgpt_events(srv.pieces))
            try:
                for e in events:
                    self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())
                    self.wfile.flush()
                    time.sleep(srv.pause)
            except OSError:
                pass                                         # the reader has left

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.requests, srv.status, srv.message, srv.stop = [], 200, "no", "end_turn"
    srv.pieces, srv.pause = ["The **shewa** ", "is vocal: בְּנֵי."], 0
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setattr(ai, "BASE_URLS", {"anthropic": url, "openai": url + "/v1"})
    yield srv
    srv.shutdown()
    srv.server_close()


def sent_key(headers):
    """The user's key, and not some other login on this computer."""
    headers = {k.lower(): v for k, v in headers.items()}
    key = headers.get("x-api-key") or headers.get("authorization", "").removeprefix("Bearer ")
    return "k" if key == "k" else "another"


def test_claude(server):
    assert "".join(ai.stream("anthropic", "claude-opus-5-6", "k", USER)) == "The **shewa** is vocal: בְּנֵי."
    path, headers, body = server.requests[0]
    assert path.startswith("/v1/messages") and sent_key(headers) == "k"
    assert body["messages"] == USER and body["system"] == ai.SYSTEM and body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "low"}
    list(ai.stream("anthropic", "claude-some-new-model", "k", USER))     # a typed id: nothing special
    assert "fallbacks" not in server.requests[1][2] and "output_config" not in server.requests[1][2]
    server.stop = "refusal"
    with pytest.raises(ai.AiError, match="declined"):
        list(ai.stream("anthropic", "claude-opus-5-6", "k", USER))


def test_chatgpt(server):
    assert "".join(ai.stream("openai", "gpt-6.2-sol", "k", USER)) == "The **shewa** is vocal: בְּנֵי."
    path, headers, body = server.requests[0]
    assert path == "/v1/responses" and sent_key(headers) == "k"
    assert body["input"] == USER and body["instructions"] == ai.SYSTEM and body["store"] is False


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
@pytest.mark.parametrize("status, message, said", [
    (401, "no", "doesn't accept the key"), (404, "no", "not available"),
    (400, "Your credit balance is too low", "no credit"), (429, "no", "Too many"),
    (500, "no", "Try again later"), (400, "odd", "odd")])
def test_errors_in_plain_words(server, provider, status, message, said):
    server.status, server.message = status, message
    with pytest.raises(ai.AiError, match=said):
        list(ai.stream(provider, "m", "k", USER))


def test_no_connection(monkeypatch):
    monkeypatch.setattr(ai, "BASE_URLS", {"openai": "http://127.0.0.1:9/v1"})
    with pytest.raises(ai.AiError, match="online"):
        list(ai.stream("openai", "m", "k", USER))


def test_keys(passwords, monkeypatch):
    assert ai.get_key("openai") is None
    assert ai.set_key("openai", "abc") and ai.get_key("openai") == "abc"
    assert passwords.saved == {("Vocab", "openai"): "abc"}
    assert ai.set_key("openai", "") and ai.get_key("openai") is None
    def fail(*args):
        raise RuntimeError("no store")
    monkeypatch.setattr(Passwords, "set_password", fail)
    assert not ai.set_key("openai", "abc") and ai.get_key("openai") == "abc"     # until Vocab closes


# --- the window ----------------------------------------------------------------

@pytest.fixture
def page(tmp_path):
    if not DEFAULT_BHSA_DB.exists():
        pytest.skip("run build_db.py first")
    from PySide6.QtWidgets import QApplication
    from vocab.gui.app import MainWindow, VocabApplication
    app = QApplication.instance() or VocabApplication([])
    with Store(tmp_path / "user.sqlite") as store:
        win = MainWindow(store)
        win.start_study(decks.create_deck(store, "Verbs", DeckConfig(pos=["verb"], rank_max=40)))
        win.study.app = app
        yield win.study


def wait(page, until, seconds=20):
    end = time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, "took too long"
        page.app.processEvents()
        time.sleep(0.01)


def test_chat_beside_the_card(page, server):
    ai.set_key("anthropic", "k")
    page.store.set_meta("ai_chat", "vocab")
    page.answer.setText("run")
    page._enter()
    assert page.chat.isHidden()
    page.ask_btn.click()
    chat = page.chat
    assert not chat.isHidden() and chat.title.text() == "Claude Opus 5.6"
    wait(page, lambda: chat.reply is None)
    shown = chat.view.toPlainText()
    assert "The shewa is vocal" in shown and "Explain this card" in shown and "Parsing" not in shown
    chat._anchor(__import__("PySide6.QtCore").QtCore.QUrl("vocab:question"))
    from vocab.gui.common import stem_label                   # (the word shown is chosen at random)
    assert f"Parsing: verb, {stem_label(page.item.stem)}, " in chat.view.toPlainText()
    # Hebrew larger than the text around it, and every paragraph from left to right.
    from PySide6.QtCore import Qt
    doc = chat.view.document()
    assert doc.defaultTextOption().textDirection() == Qt.LeftToRight
    at = doc.find("בְּנֵי")
    assert at.charFormat().fontPointSize() > chat.view.font().pointSizeF()
    # A further question goes with the whole conversation; Enter sends it, no more.
    from PySide6.QtTest import QTest
    item = page.item
    QTest.keyClicks(chat.input, "And here?")
    QTest.keyClick(chat.input, Qt.Key_Return)
    wait(page, lambda: chat.reply is None)
    QTest.keyClick(chat.input, Qt.Key_Return)                # empty: nothing happens
    assert page.item is item and len(server.requests) == 2
    assert [m["role"] for m in server.requests[1][2]["messages"]] == ["user", "assistant", "user"]
    page._enter()                                            # the next card: a new conversation
    assert chat.isHidden() and chat.messages == [] and chat.view.toPlainText() == ""


def test_stopping_and_errors(page, server):
    ai.set_key("anthropic", "k")
    page.store.set_meta("ai_chat", "vocab")
    page.answer.setText("run")
    page._enter()
    chat = page.chat
    server.pieces, server.pause = ["word "] * 200, 0.02
    page.ask_btn.click()
    wait(page, lambda: chat.answer)
    chat._button()
    assert "Stopped." in chat.view.toPlainText() and chat.button.text() == "Send"
    kept = list(chat.messages)
    for _ in range(20):
        page.app.processEvents()
        time.sleep(0.01)
    assert chat.messages == kept and chat.answer == ""       # late pieces are ignored
    server.status = 401
    page.ask_btn.click()
    wait(page, lambda: chat.reply is None)
    assert "doesn't accept the key" in chat.view.toPlainText()
    server.status, server.pieces, server.pause = 200, ["Fine."], 0
    chat.input.setText("Again?")
    chat.send()
    wait(page, lambda: chat.reply is None)
    assert server.requests[-1][2]["messages"][-1]["content"] == "Again?"
    assert len(server.requests[-1][2]["messages"]) == 1      # not the question that failed


def test_settings(page, passwords):
    from vocab.gui.ai_chat import AiSettings
    dlg = AiSettings(page.store)
    dlg.save()
    assert not dlg.status.isHidden() and dlg.result() == 0   # no key yet
    dlg.provider.setCurrentIndex(1)
    dlg.key.setText(" abc ")
    dlg.save()
    assert dlg.result() == 1 and passwords.saved == {("Vocab", "openai"): "abc"}
    assert ai.get_model(page.store) == ("openai", "gpt-6.2-sol")
    assert b"abc" not in b"".join(str(tuple(r)).encode() for r in page.store.con.execute("SELECT * FROM meta"))
    dlg = AiSettings(page.store)
    assert dlg.provider.currentData() == "openai" and dlg.key.text() == ""
    dlg.model.setEditText("gpt-7")                           # one that came later
    dlg.save()
    assert ai.get_model(page.store) == ("openai", "gpt-7")
    dlg = AiSettings(page.store)
    assert dlg.model.currentText() == "gpt-7"
    dlg._remove()
    assert passwords.saved == {} and dlg.remove.isHidden()
