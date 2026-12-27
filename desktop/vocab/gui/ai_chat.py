"""The AI chat beside a card: a panel with the conversation, and its settings (which
AI, which model, the user's key)."""

from __future__ import annotations

import html
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QTextBlockFormat,
                           QTextCharFormat, QTextCursor, QTextDocument, QTextOption)
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from .. import ai
from ..store import Store
from .common import GREEK_FONTS, HEBREW_FONTS
from .theme import C

# Words in the answer that need a font of their own, and its size.
SCRIPTS = ((QRegularExpression("[\\x{0590}-\\x{05FF}]+"), HEBREW_FONTS, 17),
           (QRegularExpression("[\\x{0370}-\\x{03FF}\\x{1F00}-\\x{1FFF}]+"), GREEK_FONTS, 13))
FIRST = "Explain this card"               # shown for the long first question


def bulb_icon() -> QIcon:
    """A light bulb, drawn in the accent colour (sharp at any size, the same on
    Windows and Mac)."""
    size, scale = 24, 4
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale, scale)
    colour = QColor(C.accent)
    p.setPen(QPen(colour, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    glass = QPainterPath(QPointF(9.2, 17))                  # from the neck round the glass
    glass.cubicTo(9.2, 14.6, 5.8, 13.4, 5.8, 9.2)
    glass.arcTo(QRectF(5.8, 3, 12.4, 12.4), 180, -180)
    glass.cubicTo(18.2, 13.4, 14.8, 14.6, 14.8, 17)
    glass.closeSubpath()
    glow = QColor(colour)
    glow.setAlpha(60)
    p.setBrush(glow)
    p.drawPath(glass)
    p.drawLine(QPointF(9.6, 19.4), QPointF(14.4, 19.4))     # the cap
    p.drawLine(QPointF(10.8, 21.8), QPointF(13.2, 21.8))
    p.end()
    return QIcon(pixmap)


class Reply(QObject):
    """One answer, fetched in a thread so the window stays alive."""

    # Each with the reply itself: one that was stopped may still have some on the way.
    piece = Signal(object, str)
    done = Signal(object, str)             # '' or what went wrong

    def __init__(self, provider: str, model: str, key: str, messages: list[dict[str, str]]):
        super().__init__()
        self.stopped = False
        self._args = (provider, model, key, messages)

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        problem = ""
        try:
            for text in ai.stream(*self._args):
                if self.stopped:
                    return
                self.piece.emit(self, text)
        except ai.AiError as e:
            problem = str(e)
        except Exception as e:             # never leave the panel waiting
            problem = f"Something went wrong: {e}"
        if not self.stopped:
            self.done.emit(self, problem)


class ChatInput(QLineEdit):
    """Enter sends (it must not reach the study page, where it means Next), Esc closes."""

    send = Signal()
    leave = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not event.isAutoRepeat():
                self.send.emit()
        elif event.key() == Qt.Key_Escape:
            self.leave.emit()
        else:
            super().keyPressEvent(event)


class ChatPanel(QWidget):
    closed = Signal()

    def __init__(self, store: Store, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.messages: list[dict[str, str]] = []
        self.reply: Reply | None = None
        self.answer = ""                   # the answer coming in
        self.problem = ""
        self.show_question = False

        self.title = QLabel()
        self.title.setObjectName("subtitle")
        close = QPushButton("✕")
        close.setObjectName("quiet")
        close.setToolTip("Close the chat (Esc)")
        close.setFocusPolicy(Qt.NoFocus)
        close.clicked.connect(self.close_chat)
        top = QHBoxLayout()
        top.addWidget(self.title, 1)
        top.addWidget(close)

        self.view = QTextBrowser()
        font = self.view.font()
        font.setPointSize(11)
        self.view.setFont(font)
        self.view.setOpenLinks(False)      # links in an answer do nothing
        self.view.setFocusPolicy(Qt.ClickFocus)
        self.view.anchorClicked.connect(self._anchor)

        self.input = ChatInput()
        self.input.setPlaceholderText("Ask more about this card")
        self.input.setMaxLength(2000)
        self.input.send.connect(self.send)
        self.input.leave.connect(self.close_chat)
        self.button = QPushButton("Send")
        self.button.setFocusPolicy(Qt.NoFocus)
        self.button.clicked.connect(self._button)
        row = QHBoxLayout()
        row.addWidget(self.input, 1)
        row.addWidget(self.button)
        note = QLabel("AI answers can contain mistakes.")
        note.setObjectName("muted")
        note.setAlignment(Qt.AlignCenter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.view, 1)
        layout.addLayout(row)
        layout.addWidget(note)
        self.setMinimumWidth(280)

        # Pieces arrive faster than it is worth drawing them.
        self.redraw = QTimer(self, singleShot=True, interval=80)
        self.redraw.timeout.connect(self._draw)

    # --- the conversation ----------------------------------------------------
    def begin(self, question: str) -> None:
        """A new conversation, starting with the question about the card."""
        self.reset()
        self.show()
        self._ask(question)

    def reset(self) -> None:
        self._stop()
        self.messages, self.answer, self.problem, self.show_question = [], "", "", False
        self.input.clear()
        self.view.clear()

    def close_chat(self) -> None:
        self.reset()
        self.hide()
        self.closed.emit()

    def send(self) -> None:
        text = self.input.text().strip()
        if text and self.reply is None:
            self.input.clear()
            self._ask(text)

    def _ask(self, text: str) -> None:
        provider, model = ai.get_model(self.store)
        self.title.setText(ai.model_name(provider, model))
        if self.problem and self.messages and self.messages[-1]["role"] == "user":
            self.messages.pop()            # the last question got no answer
        self.problem = ""
        self.messages.append({"role": "user", "content": text})
        key = ai.get_key(provider)
        if not key:
            self._finish("There is no key yet. Add one in the AI chat settings.")
            return
        reply = self.reply = Reply(provider, model, key, [dict(m) for m in self.messages])
        reply.piece.connect(self._piece)
        reply.done.connect(self._done)
        reply.start()
        self.button.setText("Stop")
        self._draw()

    def _button(self) -> None:
        if self.reply is None:
            self.send()
        else:
            self._stop()
            self._finish("Stopped.")

    def _stop(self) -> None:
        if self.reply is not None:
            self.reply.stopped = True
            self.reply = None
        self.redraw.stop()
        self.button.setText("Send")

    def _piece(self, reply: Reply, text: str) -> None:
        if reply is not self.reply:
            return
        self.answer += text
        if not self.redraw.isActive():
            self.redraw.start()

    def _done(self, reply: Reply, problem: str) -> None:
        if reply is self.reply:
            self._finish(problem)

    def _finish(self, problem: str) -> None:
        self.reply = None
        self.problem = problem
        if self.answer.strip():
            self.messages.append({"role": "assistant", "content": self.answer})
        elif not problem:
            self.problem = "No answer came. Try again."
        self.answer = ""
        self.redraw.stop()
        self.button.setText("Send")
        self._draw()

    # --- drawing ---------------------------------------------------------------
    def _anchor(self, url) -> None:
        if url.toString() == "vocab:question":
            self.show_question = not self.show_question
            self._draw()

    def _draw(self) -> None:
        bar = self.view.verticalScrollBar()
        at_end, before = bar.value() >= bar.maximum() - 8, bar.value()
        self.view.clear()
        # The text is English, also when a paragraph begins with a Hebrew word.
        option = QTextOption()
        option.setTextDirection(Qt.LeftToRight)
        self.view.document().setDefaultTextOption(option)
        cursor = QTextCursor(self.view.document())
        for i, m in enumerate(self.messages):
            if m["role"] == "assistant":
                self._answer(cursor, m["content"])
            elif i == 0:
                self._line(cursor, FIRST, C.accent, bold=True)
                link = "Hide the question" if self.show_question else "Show the whole question"
                self._block(cursor)
                cursor.insertHtml(f'<a href="vocab:question" style="color:{C.link}; font-size:9pt;">'
                                  f'{link}</a>')
                if self.show_question:
                    for line in m["content"].split("\n"):
                        self._line(cursor, line, C.muted)
            else:
                self._line(cursor, m["content"], C.accent, bold=True, space=14)
        if self.reply is not None:
            self._answer(cursor, self.answer) if self.answer else self._line(cursor, "Thinking…", C.muted)
        if self.problem:
            self._line(cursor, self.problem, C.muted if self.problem == "Stopped." else C.bad)
        self._fonts()
        bar.setValue(bar.maximum() if at_end else before)

    def _fonts(self) -> None:
        """Hebrew and Greek words in the fonts of the study page, and larger."""
        doc = self.view.document()
        for pattern, families, size in SCRIPTS:
            fmt = QTextCharFormat()
            fmt.setFontFamilies(families)
            fmt.setFontPointSize(size)
            found = doc.find(pattern)
            while not found.isNull():
                found.mergeCharFormat(fmt)
                found = doc.find(pattern, found)

    @staticmethod
    def _block(cursor: QTextCursor, space: int = 4) -> None:
        """A new paragraph without the format of the one before (lists, bold)."""
        if not cursor.document().isEmpty():
            cursor.insertBlock()
        fmt = QTextBlockFormat()
        fmt.setTopMargin(space)
        cursor.setBlockFormat(fmt)
        cursor.setCharFormat(QTextCharFormat())

    def _line(self, cursor: QTextCursor, text: str, colour: str, bold: bool = False, space: int = 4) -> None:
        self._block(cursor, space)
        weight = "font-weight:600;" if bold else ""
        cursor.insertHtml(f'<span style="color:{colour}; {weight}">{html.escape(text)}</span>')

    def _answer(self, cursor: QTextCursor, text: str) -> None:
        self._block(cursor, 8)
        cursor.insertMarkdown(text, QTextDocument.MarkdownNoHTML)
        cursor.movePosition(QTextCursor.End)


class AiSettings(QDialog):
    """Which AI, which model, and the key."""

    def __init__(self, store: Store, parent: QWidget | None = None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("AI chat settings")
        self.setMinimumWidth(460)
        intro = QLabel("The chat in Vocab uses your own <b>API key</b> from Anthropic or OpenAI. "
                       "They charge your account a small amount for each question; an ordinary Claude or "
                       "ChatGPT subscription is a separate thing.")
        intro.setWordWrap(True)
        self.provider = QComboBox()
        for pid, p in ai.PROVIDERS.items():
            self.provider.addItem(p.name, pid)
        self.model = QComboBox()
        self.model.setEditable(True)       # models come and go: any id can be typed
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.setToolTip("Choose a model, or type the id of another one")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.get_key = QLabel()
        self.get_key.setOpenExternalLinks(True)
        self.remove = QPushButton("Remove key")
        self.remove.setAutoDefault(False)
        self.remove.clicked.connect(self._remove)
        key_row = QHBoxLayout()
        key_row.addWidget(self.key, 1)
        key_row.addWidget(self.remove)
        form = QFormLayout()
        form.addRow("AI", self.provider)
        form.addRow("Model", self.model)
        form.addRow("Key", key_row)
        form.addRow("", self.get_key)
        self.privacy = QLabel()
        self.privacy.setWordWrap(True)
        self.privacy.setObjectName("muted")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {C.bad};")
        self.status.hide()
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for part in (intro, form, self.privacy, self.status, self.buttons):
            layout.addLayout(part) if part is form else layout.addWidget(part)

        provider, model = ai.get_model(store)
        self.provider.currentIndexChanged.connect(lambda _: self._provider_changed())
        self.provider.setCurrentIndex(self.provider.findData(provider))
        self._provider_changed(model)

    def _provider_changed(self, model: str | None = None) -> None:
        pid = self.provider.currentData()
        p = ai.PROVIDERS[pid]
        self.model.clear()
        for mid, name in p.models:
            self.model.addItem(name, mid)
        if model:
            at = self.model.findData(model)
            self.model.setCurrentIndex(at) if at >= 0 else self.model.setEditText(model)
        self.get_key.setText(f'<a href="{p.key_page}">Get a key</a>')
        self.privacy.setText("The key is kept in this computer's password store. Only the card, your answer and "
                             f"your questions are sent, and only when you ask. {p.note}")
        self.status.hide()
        self._key_state()

    def _key_state(self) -> None:
        saved = bool(ai.get_key(self.provider.currentData()))
        self.key.clear()
        self.key.setPlaceholderText("Saved (paste a new key to replace it)" if saved else "Paste your key")
        self.remove.setVisible(saved)

    def _remove(self) -> None:
        ai.set_key(self.provider.currentData(), "")
        self._key_state()

    def _model_id(self) -> str:
        text = self.model.currentText().strip()
        at = self.model.findText(text)
        return self.model.itemData(at) if at >= 0 else text

    def save(self) -> None:
        pid, model, key = self.provider.currentData(), self._model_id(), self.key.text().strip()
        if not model or not (key or ai.get_key(pid)):
            self.status.setText("Paste a key first." if model else "Choose a model.")
            self.status.show()
            return
        ai.set_model(self.store, pid, model)
        if key and not ai.set_key(pid, key):
            self.status.setText("This computer's password store can't be used, so the key is only kept "
                                "until you close Vocab.")
            self.status.show()
            self.key.clear()
            self.buttons.button(QDialogButtonBox.Cancel).setText("Close")
            self.buttons.button(QDialogButtonBox.Cancel).clicked.connect(self.accept)
            return
        self.accept()
