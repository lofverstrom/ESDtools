"""
preview.py

A page of the apps in miniature, drawn in the theme being built: a sidebar
like Plot Studio's and Climate Analysis's, and a page with cards,
buttons, fields, a segmented control, a switch, a slider, tabs, info panels,
a menu and a tooltip. It uses the apps' own style sheet (theme.build_qss
with the theme's colors), so what it shows is what the apps will look like.

In Pick mode (the default) a click selects the part under it (`picked`,
with its role: roles.py); in Try mode the controls work as usual.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSlider, QTabWidget, QVBoxLayout, QWidget,
)

from esdtools.tools.theme_builder.roles import ROLES
from esdtools.ui import icons


#: Every part tagged with a role, as made (the preview's _find looks here).
_TAGGED: List[QWidget] = []


def _role(widget: QWidget, role: str) -> QWidget:
    widget.setProperty("role", role)
    _TAGGED.append(widget)
    return widget


class PreviewSwitch(QAbstractButton):
    """The apps' toggle switch, painted in the preview's colors."""

    W, H = 34, 20

    def __init__(self, checked: bool = True, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(self.W, self.H)
        self.on_color, self.off_color = "#2563EB", "#C9D2DF"

    def set_colors(self, on: str, off: str):
        self.on_color, self.off_color = on, off
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.on_color if self.isChecked() else self.off_color))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 4
        x = r.right() - d - 2 if self.isChecked() else r.left() + 2
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, r.top() + 2, d, d))


class _Outline(QWidget):
    """The dashed ring around the picked part (it lets clicks through)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.color = "#FF9F1C"
        self.hide()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(self.color), 2, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)


class _Picker(QObject):
    """Turns a click on any part of the preview into picking its role."""

    def __init__(self, preview: "Preview"):
        super().__init__(preview)
        self.preview = preview

    def eventFilter(self, obj, event):
        if not self.preview.pick_mode:
            return False
        kind = event.type()
        if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            widget = obj
            while widget is not None and widget is not self.preview:
                role = widget.property("role")
                if role:
                    self.preview.pick(str(role), widget)
                    return True
                widget = widget.parentWidget()
            return True
        if kind in (QEvent.MouseButtonRelease, QEvent.KeyPress):
            return True                      # nothing acts while picking (scrolling does)
        return False


class Preview(QFrame):
    """`picked(role)`: a part was clicked in Pick mode."""

    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.pick_mode = True
        self.tokens: Dict[str, str] = {}
        #: (widget, icon name, token, size): icons to redraw in the theme's colors.
        self._icons: List[Tuple[QWidget, str, str, int]] = []
        self._switches: List[PreviewSwitch] = []
        self._styled: List[Tuple[QWidget, str]] = []   # (widget, style with $TOKENS)
        first = len(_TAGGED)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._build_sidebar())
        # The page scrolls rather than squeezing its parts into each other
        # when the window is short.
        from PySide6.QtWidgets import QScrollArea
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self._build_page())
        self.scroll.verticalScrollBar().valueChanged.connect(lambda _v: self._place_outline())
        row.addWidget(self.scroll, 1)
        #: This preview's parts (taken from the list the builders fill).
        self._tagged = _TAGGED[first:]
        del _TAGGED[first:]
        self._outline = _Outline(self)
        self._selected: Optional[QWidget] = None
        self._picker = _Picker(self)
        for w in [self] + self.findChildren(QWidget):
            w.installEventFilter(self._picker)
        self.set_pick_mode(True)

    # -- building ------------------------------------------------------------------
    def _icon_label(self, name: str, token: str, size: int) -> QLabel:
        label = QLabel()
        label.setFixedSize(size + 4, size + 4)
        label.setAlignment(Qt.AlignCenter)
        self._icons.append((label, name, token, size))
        return label

    def _nav(self, icon_name: str, text: str, checked: bool = False) -> QPushButton:
        btn = QPushButton("   " + text)
        btn.setObjectName("Nav")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setFixedHeight(40)
        self._icons.append((btn, icon_name, "SIDEBAR_BRIGHT" if checked else "SIDEBAR_TEXT", 20))
        return _role(btn, "nav_active" if checked else "nav")

    def _build_sidebar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Sidebar")
        bar.setFixedWidth(180)
        _role(bar, "sidebar")
        col = QVBoxLayout(bar)
        col.setContentsMargins(12, 16, 12, 14)
        col.setSpacing(6)
        logo = QWidget()
        _role(logo, "logo")
        lr = QHBoxLayout(logo)
        lr.setContentsMargins(8, 0, 0, 0)
        lr.setSpacing(10)
        lr.addWidget(self._icon_label("waves", "LOGO_ACCENT", 26))
        name = QLabel("My app")
        name.setObjectName("Logo")
        lr.addWidget(name)
        lr.addStretch()
        col.addWidget(logo)
        col.addSpacing(10)
        group = QButtonGroup(self)
        for icon_name, text, checked in (("database", "Load Data", True),
                                         ("sliders", "Pre-process", False),
                                         ("chart", "Plot", False)):
            btn = self._nav(icon_name, text, checked)
            group.addButton(btn)
            col.addWidget(btn)
        rule = QFrame()
        rule.setObjectName("SidebarDivider")
        rule.setFixedHeight(1)
        col.addSpacing(4)
        col.addWidget(rule)
        col.addSpacing(4)
        for icon_name, text in (("settings", "Settings"), ("book", "How to")):
            btn = self._nav(icon_name, text)
            group.addButton(btn)
            col.addWidget(btn)
        col.addSpacing(12)
        heading = QLabel("LAYERS")
        heading.setObjectName("SidebarHeading")
        col.addWidget(heading)
        col.addStretch(1)
        return bar

    def _card(self, role: str = "card") -> Tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        _role(card, role)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        return card, lay

    def _section(self, lay: QVBoxLayout, icon_name: str, text: str):
        row = QHBoxLayout()
        row.setSpacing(9)
        row.addWidget(_role(self._icon_label(icon_name, "TEXT", 18), "title"))
        title = QLabel(text)
        title.setObjectName("SectionTitle")
        row.addWidget(_role(title, "title"))
        row.addStretch()
        lay.addLayout(row)

    def _build_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("PageBody")
        _role(page, "page")
        col = QVBoxLayout(page)
        col.setContentsMargins(14, 12, 14, 14)
        col.setSpacing(10)

        # Header card: title, note, Remove and the primary button.
        card, lay = self._card()
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(_role(self._icon_label("layers", "TEXT", 26), "title"))
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title = QLabel("Layer 1")
        title.setObjectName("PageTitle")
        texts.addWidget(_role(title, "title"))
        note = QLabel("Near-surface air temperature")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        texts.addWidget(_role(note, "muted"))
        head.addLayout(texts)
        head.addStretch()
        remove = QPushButton("Remove")
        remove.setObjectName("Danger")
        remove.setFixedHeight(36)
        head.addWidget(_role(remove, "danger"))
        go = QPushButton("Plot  →")
        go.setObjectName("Primary")
        go.setFixedHeight(38)
        head.addWidget(_role(go, "primary"))
        lay.addLayout(head)
        col.addWidget(card)

        # Controls.
        row = QHBoxLayout()
        row.setSpacing(12)
        card, lay = self._card()
        self._section(lay, "sliders", "Controls")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        label = QLabel("File")
        label.setObjectName("FieldLabel")
        grid.addWidget(_role(label, "title"), 0, 0)
        edit = QLineEdit("tas_Amon.nc")
        edit.setFixedHeight(36)
        grid.addWidget(_role(edit, "field"), 0, 1)
        browse = QPushButton("Browse")
        browse.setObjectName("Ghost")
        browse.setFixedHeight(36)
        grid.addWidget(_role(browse, "ghost"), 0, 2)
        label = QLabel("Variable")
        label.setObjectName("FieldLabel")
        grid.addWidget(_role(label, "title"), 1, 0)
        combo = QComboBox()
        combo.addItems(["tas  (near-surface air temperature)", "pr  (precipitation)"])
        combo.setFixedHeight(36)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        grid.addWidget(_role(combo, "field"), 1, 1, 1, 2)
        label = QLabel("Plot as")
        label.setObjectName("FieldLabel")
        grid.addWidget(_role(label, "title"), 2, 0)
        seg = QWidget()
        _role(seg, "segment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sgroup = QButtonGroup(self)
        for i, text in enumerate(("Map", "Section", "Hovmöller")):
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setFixedHeight(30)
            b.setProperty("pos", "first" if i == 0 else "last" if i == 2 else "mid")
            sgroup.addButton(b)
            sl.addWidget(b)
        sl.addStretch()
        grid.addWidget(seg, 2, 1, 1, 2)
        label = QLabel("Sync time")
        label.setObjectName("FieldLabel")
        grid.addWidget(_role(label, "title"), 3, 0)
        switches = QWidget()
        sw = QHBoxLayout(switches)
        sw.setContentsMargins(0, 0, 0, 0)
        sw.setSpacing(10)
        for on in (True, False):
            s = PreviewSwitch(on)
            self._switches.append(s)
            sw.addWidget(_role(s, "switch"))
        sw.addStretch()
        grid.addWidget(switches, 3, 1)
        label = QLabel("Opacity")
        label.setObjectName("FieldLabel")
        grid.addWidget(_role(label, "title"), 4, 0)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(65)
        grid.addWidget(_role(slider, "slider"), 4, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        row.addWidget(card, 3)

        # Info panels and status.
        card, lay = self._card()
        self._section(lay, "info", "Notes")
        for role, state, text in (("info", "", "12 variables · time 780, lat 96, lon 192"),
                                  ("warning", "warning", "Times could not be decoded."),
                                  ("error", "error", "Could not open this file.")):
            panel = QFrame()
            panel.setObjectName("InfoPanel")
            if state:
                panel.setProperty("state", state)
            pl = QVBoxLayout(panel)
            pl.setContentsMargins(10, 8, 10, 8)
            t = QLabel(text)
            t.setWordWrap(True)
            if role == "info":
                t.setObjectName("InfoText")
            else:
                t.setObjectName("Caption")
                t.setProperty("state", state)
            pl.addWidget(t)
            lay.addWidget(_role(panel, role))
        ok = QLabel("✓  Colormap applied to Layer 1")
        self._styled.append((ok, "color: $SUCCESS; font-weight: 600;"))
        lay.addWidget(_role(ok, "success"))
        lay.addStretch()
        row.addWidget(card, 2)
        col.addLayout(row)

        # Tabs, the add card, a menu and a tooltip.
        row = QHBoxLayout()
        row.setSpacing(12)
        tabs = QTabWidget()
        for name in ("Map", "Overlays", "Figure"):
            body = QLabel(f"The {name} tab's settings.")
            body.setObjectName("Muted")
            body.setContentsMargins(12, 12, 12, 12)
            tabs.addTab(body, name)
        tabs.setFixedHeight(104)
        row.addWidget(_role(tabs, "tabs"), 3)
        add = QFrame()
        add.setObjectName("AddCard")
        _role(add, "add")
        al = QHBoxLayout(add)
        al.setContentsMargins(14, 10, 14, 10)
        plus = QPushButton()
        plus.setObjectName("RoundAdd")
        plus.setFixedSize(30, 30)
        self._icons.append((plus, "plus", "ON_ACCENT", 18))
        al.addWidget(plus)
        at = QVBoxLayout()
        t = QLabel("Add another layer")
        t.setObjectName("AddTitle")
        at.addWidget(t)
        s = QLabel("From the same file or another")
        s.setObjectName("Muted")
        at.addWidget(s)
        al.addLayout(at)
        al.addStretch()
        row.addWidget(add, 2)
        col.addLayout(row)

        row = QHBoxLayout()
        row.setSpacing(12)
        menu = QFrame()
        _role(menu, "menu")
        self._styled.append((menu, "QFrame { background: $CARD_BG; border: 1px solid "
                                   "$FIELD_BORDER; border-radius: 8px; }"))
        ml = QVBoxLayout(menu)
        ml.setContentsMargins(6, 6, 6, 6)
        ml.setSpacing(2)
        for i, text in enumerate(("Rename…", "Duplicate")):
            item = QLabel(text)
            item.setContentsMargins(12, 5, 12, 5)
            style = "color: $TEXT; border: none; border-radius: 4px;"
            if i == 1:
                style += " background: $ACCENT_ROW;"
            self._styled.append((item, style))
            ml.addWidget(item)
        row.addWidget(menu)
        tip = QLabel("Open the Plot page  (Ctrl/⌘+Enter)")
        tip.setContentsMargins(8, 6, 8, 6)
        self._styled.append((tip, "background: $TOOLTIP_BG; color: $TOOLTIP_TEXT; "
                                  "border-radius: 4px; font-size: 12px;"))
        row.addWidget(_role(tip, "tooltip"), 0, Qt.AlignTop)
        row.addStretch()
        scroll = QFrame()
        scroll.setFixedSize(10, 90)
        _role(scroll, "scroll")
        self._styled.append((scroll, "QFrame { background: $SCROLL; border-radius: 4px; }"))
        row.addWidget(scroll, 0, Qt.AlignTop)
        col.addLayout(row)
        col.addStretch(1)
        return page

    # -- the theme ----------------------------------------------------------------
    def set_tokens(self, tokens: Dict[str, str], qss: str):
        """Show the theme: its style sheet, and the colors drawn by hand."""
        self.tokens = dict(tokens)
        self.setStyleSheet(qss)
        for widget, name, token, size in self._icons:
            color = tokens.get(token, "#888888")
            if isinstance(widget, QLabel):
                widget.setPixmap(icons.pixmap(name, color, size))
            else:
                widget.setIcon(icons.icon(name, color, size))
        for switch in self._switches:
            switch.set_colors(tokens.get("ACCENT", "#2563EB"), tokens.get("SWITCH_OFF", "#C9D2DF"))
        for widget, style in self._styled:
            text = style
            for key in sorted(tokens, key=len, reverse=True):
                text = text.replace(f"${key}", tokens[key])
            widget.setStyleSheet(text)
        # The outline in a color that stands out from the page.
        page = tokens.get("PAGE_BG", "#FFFFFF")
        from esdtools.core import color_math as cm
        self._outline.color = "#FF7A00" if cm.is_light(page) else "#FFC24D"
        self._place_outline()

    # -- picking ------------------------------------------------------------------
    def set_pick_mode(self, on: bool):
        self.pick_mode = bool(on)
        self.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        # Try it shows no outline: it is plainly not picking.
        self._place_outline()

    def pick(self, role: str, widget: Optional[QWidget] = None):
        if role not in ROLES:
            return
        self._selected = widget or self._find(role)
        self._place_outline()
        self.picked.emit(role)

    def _find(self, role: str) -> Optional[QWidget]:
        for w in self._tagged:
            if w.property("role") == role:
                return w
        return None

    def _place_outline(self):
        w = self._selected
        if w is None or not self.pick_mode or not self.isVisible():
            self._outline.hide()
            return
        from PySide6.QtCore import QRect
        top_left = w.mapTo(self, w.rect().topLeft())
        # A little outside the part, but never past the preview's edges (the
        # sidebar and the page touch them), so the whole ring shows.
        ring = QRect(top_left.x() - 4, top_left.y() - 4, w.width() + 8, w.height() + 8)
        clip = self.rect()
        view = self.scroll.viewport() if hasattr(self, "scroll") else None
        if view is not None and view.isAncestorOf(w):
            # A part of the scrolling page: only where it shows.
            clip = QRect(view.mapTo(self, view.rect().topLeft()), view.size())
        ring = ring.intersected(clip)
        if ring.width() < 8 or ring.height() < 8:
            self._outline.hide()
            return
        self._outline.setGeometry(ring)
        self._outline.show()
        self._outline.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        self._place_outline()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_outline()
