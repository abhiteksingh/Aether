from PyQt5.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QAbstractButton, QApplication, QCheckBox, QComboBox, QDateEdit, QDialog, QFrame, QLabel, QLayout, QMenu, QPushButton, QScrollArea, QSizePolicy, QWidget

WHITE, PAGE, BLACK, MINT = "#fdfdfb", "#eff4f2", "#14191b", "#a8e4dc"
GREY, LINE, WARNING, DANGER = "#4f5a5c", "#b9c5c3", "#7a4a10", "#a3261b"

STYLE = f"""
    * {{ font-family: 'Segoe UI'; font-size: 14px; color: {BLACK}; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QPushButton {{ background: {BLACK}; color: white; border: 2px solid {BLACK}; border-radius: 18px; padding: 0 16px; min-height: 32px; font-weight: 600; }}
    QPushButton:hover {{ background: #2d3639; }}
    QPushButton:disabled {{ background: #a9b4b6; border-color: #a9b4b6; }}
    QPushButton[quiet="true"] {{ background: transparent; color: {BLACK}; border-color: {LINE}; }}
    QPushButton[quiet="true"]:hover {{ background: #e4ebe9; }}
    QPushButton[danger="true"] {{ background: transparent; color: {DANGER}; border-color: #dba9a3; }}
    QPushButton[danger="true"]:hover {{ background: #fbeae8; }}
    QPushButton::menu-indicator {{ image: none; }}
    QPushButton:focus {{ border-color: #2f9c8e; }}
    QLineEdit, QComboBox, QDateEdit {{ background: white; border: 2px solid {LINE}; border-radius: 18px; padding: 0 14px; min-height: 32px;
                                       selection-background-color: {MINT}; selection-color: {BLACK}; }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus {{ border-color: #2f9c8e; }}
    QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 30px; }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{ image: none; }}
    QComboBox QAbstractItemView {{ background: white; border: 1px solid {LINE}; selection-background-color: {MINT}; selection-color: {BLACK}; outline: none; }}
    #bar {{ background: {BLACK}; border-radius: 25px; }}
    #bar QLineEdit {{ background: transparent; color: white; border: none; padding: 0 4px 0 18px; font-size: 15px; }}
    QListWidget {{ background: transparent; border: none; }}
    QPlainTextEdit {{ background: {PAGE}; border: none; border-radius: 14px; padding: 8px; selection-background-color: {MINT}; selection-color: {BLACK}; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; }}
    QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 28px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
"""

MENU_STYLE = f"""
    QMenu {{ background: {WHITE}; color: {BLACK}; border: 1px solid {LINE}; border-radius: 14px; padding: 6px; font-family: 'Segoe UI'; font-size: 14px; }}
    QMenu::item {{ padding: 8px 22px 8px 14px; border-radius: 9px; }}
    QMenu::item:selected {{ background: {MINT}; }}
    QMenu::separator {{ height: 1px; background: #dbe1e0; margin: 5px 10px; }}
"""


def new_menu(parent: QWidget | None = None) -> QMenu:
    menu = QMenu(parent)
    menu.setWindowFlags(menu.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WA_TranslucentBackground)
    menu.setStyleSheet(MENU_STYLE)
    return menu


def allow_name_wrap(text: str) -> str:
    return "".join(c + "\u200b" if c in "_-." else c for c in text)


def layout_height(layout, width: int) -> int:
    return layout.heightForWidth(width) if layout.hasHeightForWidth() else layout.sizeHint().height()


def scroll_area(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.NoFocus)
    area.setWidget(content)
    return area


def paint_card(painter: QPainter, card: QRectF, corner: int) -> QPainterPath:
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    for spread in range(SHADOW - 4, 0, -2):
        painter.setBrush(QColor(12, 24, 26, 7))
        painter.drawRoundedRect(card.adjusted(-spread, 4 - spread, spread, 4 + spread), corner + spread, corner + spread)
    shape = QPainterPath()
    shape.addRoundedRect(card, corner, corner)
    painter.fillPath(shape, QColor(WHITE))
    return shape


SHADOW = 18
EDGE = 8


def place_card(size: QSize, aether: QRect, screen: QRect) -> tuple[QRect, QPoint]:
    width, height = min(size.width(), screen.width() - 2 * EDGE), min(size.height(), screen.height() - 2 * EDGE)
    left_end, right_end = screen.left() + EDGE, screen.right() + 1 - EDGE
    top = max(screen.top() + EDGE, min(aether.bottom() + 1, screen.bottom() + 1 - EDGE) - height)
    if aether.left() - width >= left_end:
        return QRect(aether.left() - width, top, width, height), aether.topLeft()
    if aether.right() + 1 + width <= right_end:
        return QRect(aether.right() + 1, top, width, height), aether.topLeft()
    to_right = min(left_end + width, screen.right() + 1 - aether.width())
    to_left = max(right_end - width - aether.width(), screen.left())
    if to_right - aether.left() <= aether.left() - to_left:
        return QRect(left_end, top, width, height), QPoint(to_right, aether.top())
    return QRect(right_end - width, top, width, height), QPoint(to_left, aether.top())


ICONS = {
    "close": "M7 7 L17 17 M17 7 L7 17",
    "back": "M19 12 L5 12 M11 6 L5 12 L11 18",
    "send": "M12 19 L12 5 M6 11 L12 5 L18 11",
    "next": "M9 6 L15 12 L9 18",
    "more": "M5 12 L5.1 12 M12 12 L12.1 12 M19 12 L19.1 12",
    "file": "M7 3 L14 3 L19 8 L19 21 L7 21 L7 3 M14 3 L14 8 L19 8",
    "snip": "M4 8 L4 4 L8 4 M16 4 L20 4 L20 8 M20 16 L20 20 L16 20 M8 20 L4 20 L4 16 M8 12 L16 12",
    "bell": "M6 16 L6 11 Q6 5 12 5 Q18 5 18 11 L18 16 L20 18 L4 18 L6 16 M10 21 L14 21",
    "check": "M6 12.5 L10.5 17 L18 8",
    "face": "M4 12 Q6.5 8 9 12 M15 12 Q17.5 8 20 12 M10 15 Q12 16.5 14 15",
}


def draw_icon(painter: QPainter, name: str, area: QRectF, colour: str = BLACK):
    path, words = QPainterPath(), ICONS[name].split()
    while words:
        kind, count = words[0][0], 4 if words[0][0] == "Q" else 2
        numbers = [float(word.lstrip("MLQ")) for word in words[:count]]
        words = words[count:]
        {"M": path.moveTo, "L": path.lineTo, "Q": path.quadTo}[kind](*numbers)
    painter.save()
    painter.translate(area.topLeft())
    painter.scale(area.width() / 24, area.height() / 24)
    painter.setPen(QPen(QColor(colour), 3 if name == "more" else 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.restore()


class DrawnButton(QAbstractButton):
    def __init__(self, icon: str, text: str, on_click, parent=None):
        super().__init__(parent)
        self.icon_name = icon
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: on_click())

    def start_painting(self) -> QPainter:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        return painter

    def font_of(self, size: int, weight=QFont.Normal) -> QFont:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class IconButton(DrawnButton):
    def __init__(self, icon: str, text: str, on_click, colour: str = "", size: int = 32, parent=None):
        super().__init__(icon, text, on_click, parent)
        self.colour = colour
        self.setFixedSize(size, size)
        self.setToolTip(text)

    def paintEvent(self, event):
        painter = self.start_painting()
        active = self.underMouse() or self.hasFocus()
        if self.colour or active:
            painter.setBrush(QColor(self.colour or "#dfe7e5").darker(108 if self.colour and active else 100))
            painter.drawEllipse(self.rect())
        draw_icon(painter, self.icon_name, QRectF(self.rect()).adjusted(6, 6, -6, -6))


class CloseButton(IconButton):
    def __init__(self, on_click, text: str = "Close (Esc)", parent=None):
        super().__init__("close", text, on_click, parent=parent)


class Tile(DrawnButton):
    def __init__(self, icon: str, text: str, is_main: bool, on_click, parent=None):
        super().__init__(icon, text, on_click, parent)
        self.is_main = is_main
        self.setFixedHeight(92)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(120, 92)

    def paintEvent(self, event):
        painter = self.start_painting()
        painter.setBrush(QColor(MINT if self.is_main else WHITE).darker(105 if self.underMouse() else 100))
        if self.hasFocus():
            painter.setPen(QPen(QColor("#2f9c8e"), 2))
        elif not self.is_main:
            painter.setPen(QPen(QColor(LINE), 1.5))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 20, 20)
        draw_icon(painter, self.icon_name, QRectF(self.width() / 2 - 13, 18, 26, 26))
        painter.setPen(QColor(BLACK))
        painter.setFont(self.font_of(14, QFont.DemiBold))
        painter.drawText(self.rect().adjusted(0, 50, 0, -16), Qt.AlignCenter, self.text())


class LinkRow(DrawnButton):
    def __init__(self, icon: str, on_click, parent=None):
        super().__init__(icon, "", on_click, parent)
        self.detail = ""
        self.setFixedHeight(54)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(200, 54)

    def set_words(self, title: str, detail: str):
        self.setText(" ".join(title.split()))
        self.detail = detail
        self.setAccessibleName(f"{self.text()}, {detail}")
        self.update()

    def paintEvent(self, event):
        painter = self.start_painting()
        if self.underMouse() or self.hasFocus():
            painter.setBrush(QColor(PAGE))
            painter.drawRoundedRect(self.rect(), 14, 14)
        draw_icon(painter, self.icon_name, QRectF(3, 16, 22, 22))
        draw_icon(painter, "next", QRectF(self.width() - 26, 17, 20, 20))
        for top, words, size, weight, colour in ((6, self.text(), 15, QFont.DemiBold, BLACK), (28, self.detail, 13, QFont.Normal, GREY)):
            painter.setPen(QColor(colour))
            painter.setFont(self.font_of(size, weight))
            space = QRect(38, top, self.width() - 72, 21)
            painter.drawText(space, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine,
                             painter.fontMetrics().elidedText(words, Qt.ElideMiddle, space.width()))


class Face(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(36, 23)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(BLACK))
        painter.drawRoundedRect(self.rect(), 11, 11)
        draw_icon(painter, "face", QRectF(6, 0, 24, 23), "#7bf0e4")


class OneLine(QLabel):
    def __init__(self, text: str, style: str, cut=Qt.ElideRight, parent=None):
        super().__init__(parent)
        self.cut = cut
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet(style)
        self.setText(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def paintEvent(self, event):
        if self.wordWrap():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine,
                         self.fontMetrics().elidedText(self.text(), self.cut, self.width()))


class _Arrow:
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(BLACK), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 20, self.height() / 2
        painter.drawPolyline(QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2))

    def wheelEvent(self, event):
        event.ignore()


class Choice(_Arrow, QComboBox):
    pass


class DayPicker(_Arrow, QDateEdit):
    pass


class MenuButton(_Arrow, QPushButton):
    pass


class CheckBox(QCheckBox):
    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 36, 28)

    def hitButton(self, spot):
        return self.rect().contains(spot)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(1, self.height() / 2 - 11, 22, 22)
        painter.setPen(QPen(QColor("#2f9c8e" if self.hasFocus() else BLACK if self.isChecked() else LINE), 2))
        painter.setBrush(QColor(MINT if self.isChecked() else "white"))
        painter.drawRoundedRect(box, 7, 7)
        if self.isChecked():
            draw_icon(painter, "check", box)
        painter.setPen(QColor(BLACK))
        painter.drawText(self.rect().adjusted(34, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, self.text())


class _Card:
    KIND = Qt.Tool

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Aether")
        self.setWindowFlags(self.KIND | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        self.left_page = 0
        self.aether = None
        self.aside = None
        self.drag_from = None
        self.was_dragged = False

    def card_area(self) -> QRect:
        return self.geometry().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)

    def stop_growing(self):
        self.layout().setSizeConstraint(QLayout.SetNoConstraint)
        self.setMinimumSize(0, 0)

    def set_card_area(self, area: QRect):
        self.stop_growing()
        self.setGeometry(area.adjusted(-SHADOW, -SHADOW, SHADOW, SHADOW))

    def place_beside(self, aether, size: QSize):
        self.aether = aether
        home = aether.home_area()
        area, spot = place_card(size, home, QApplication.desktop().availableGeometry(home.center()))
        self.aside = spot if spot != home.topLeft() else None
        self.set_card_area(area)

    def measure(self):
        self.stop_growing()
        widgets = [self, *self.findChildren(QWidget)]
        for widget in widgets:
            widget.ensurePolished()
        for widget in widgets:
            if widget.layout():
                widget.layout().invalidate()
                widget.layout().activate()

    def resize_card(self, size: QSize):
        area = self.card_area()
        self.set_card_area(self.keep_on_screen(QRect(area.left(), area.bottom() + 1 - size.height(), size.width(), size.height())))

    def keep_on_screen(self, area: QRect) -> QRect:
        screen = QApplication.desktop().availableGeometry(area.center()).adjusted(EDGE, EDGE, -EDGE, -EDGE)
        area.setHeight(min(area.height(), screen.height()))
        area.moveTop(max(screen.top(), min(area.top(), screen.bottom() + 1 - area.height())))
        area.moveLeft(max(screen.left(), min(area.left(), screen.right() + 1 - area.width())))
        return area

    def showEvent(self, event):
        super().showEvent(event)
        if self.aside and not event.spontaneous():
            self.aether.step_aside(self.aside)

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.aside and not event.spontaneous():
            self.aether.go_home()

    def paintEvent(self, event):
        painter = QPainter(self)
        card = QRectF(self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW))
        shape = paint_card(painter, card, 22)
        if self.left_page:
            page = QPainterPath()
            page.addRect(QRectF(card.left(), card.top(), self.left_page, card.height()))
            painter.fillPath(shape.intersected(page), QColor(PAGE))
            painter.setPen(QPen(QColor(BLACK), 1.2))
            seam = card.left() + self.left_page
            painter.drawLine(QPointF(seam, card.top()), QPointF(seam, card.bottom()))
        painter.setPen(QPen(QColor(12, 24, 26, 45), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(shape)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag_from = event.globalPos() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag_from is not None and event.buttons() == Qt.LeftButton:
            self.move(event.globalPos() - self.drag_from)
            self.was_dragged = True

    def mouseReleaseEvent(self, event):
        self.drag_from = None


class CardWindow(_Card, QWidget):
    pass


class CardDialog(_Card, QDialog):
    KIND = Qt.Dialog
