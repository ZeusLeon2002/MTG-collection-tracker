"""Monochrome application themes, icons and card-color table delegate."""
import math
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem
from app_paths import RESOURCE_DIR
COLOR_ROLE = int(Qt.ItemDataRole.UserRole) + 3
PALETTES = {
    'dark': dict(bg='#101316', panel='#171b1f', control='#20262b', hover='#2a3238', border='#30383e', text='#eee9df', muted='#a3aaa9', selection='#3a4246', accent='#c5a45b', accent_text='#171510', accent_hover='#d4b86f', accent_soft='#30291b', row_hover='#22292d'),
    'light': dict(bg='#f1eee7', panel='#fbfaf7', control='#ece8df', hover='#e3ded2', border='#d3ccbd', text='#24231f', muted='#68665f', selection='#e7dfce', accent='#987322', accent_text='#fffdf8', accent_hover='#80601d', accent_soft='#f0e8d4', row_hover='#f2efe7'),
}

def apply_theme(app, mode):
    p = PALETTES.get(mode, PALETTES['dark'])
    palette = app.palette()
    for role, color in (
        (QPalette.ColorRole.Window, p['bg']), (QPalette.ColorRole.Base, p['panel']),
        (QPalette.ColorRole.AlternateBase, p['control']), (QPalette.ColorRole.Button, p['control']),
        (QPalette.ColorRole.Text, p['text']), (QPalette.ColorRole.WindowText, p['text']),
        (QPalette.ColorRole.ButtonText, p['text']), (QPalette.ColorRole.Highlight, p['selection']),
        (QPalette.ColorRole.HighlightedText, p['text']), (QPalette.ColorRole.Link, p['accent']),
    ):
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(p['muted']))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(p['muted']))
    app.setPalette(palette)
    suffix = 'light' if mode == 'light' else 'dark'
    arrow_up = (RESOURCE_DIR / 'assets' / f'field-arrow-up-{suffix}.svg').as_posix()
    arrow_down = (RESOURCE_DIR / 'assets' / f'field-arrow-down-{suffix}.svg').as_posix()
    app.setStyleSheet(f'''
        QWidget {{ color: {p['text']}; font-family: "Inter", "Segoe UI", sans-serif; font-size: 13px; }}
        QMainWindow, QDialog {{ background: {p['bg']}; }}
        QLabel {{ background: transparent; }}
        QLabel#summary {{ color: {p['text']}; background: {p['accent_soft']}; border: 1px solid {p['accent']};
            border-radius: 12px; padding: 8px 14px; font-size: 14px; font-weight: 650; }}
        QLabel#viewTitle {{ color: {p['text']}; font-size: 20px; font-weight: 700; }}
        QFrame#topbar {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 16px; }}
        QFrame#networkBanner {{ background: {p['accent_soft']}; border: 1px solid {p['accent']}; border-radius: 10px; }}
        QWidget#downloadIndicator {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 10px; }}
        QLabel#activityLabel {{ color: {p['muted']}; }}
        QProgressBar#activityProgress {{ min-height: 14px; }}
        QFrame#preview {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 16px; }}
        QWidget#previewContents {{ background: {p['panel']}; }}
        QLabel#image {{ background: {p['control']}; color: {p['muted']}; border-radius: 12px; }}
        QLabel#emptyIcon {{ color: {p['accent']}; font-size: 36px; font-weight: 300; }}
        QLabel#emptyTitle {{ color: {p['text']}; font-size: 19px; font-weight: 650; }}
        QLabel#emptyDetail {{ color: {p['muted']}; font-size: 13px; }}
        QLabel#sectionLabel {{ color: {p['muted']}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
        QLabel#status {{ color: {p['muted']}; padding: 4px 8px; }}
        QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox,
        QPlainTextEdit, QTextEdit {{ background: {p['control']}; color: {p['text']};
            border: 1px solid {p['border']}; border-radius: 10px; padding: 7px 11px; }}
        QPushButton, QToolButton {{ min-height: 20px; }}
        QPushButton:hover, QToolButton:hover {{ background: {p['hover']}; border-color: {p['accent']}; }}
        QPushButton:pressed, QToolButton:pressed {{ background: {p['selection']}; }}
        QPushButton[role="primary"] {{ background: {p['accent']}; color: {p['accent_text']}; border-color: {p['accent']}; font-weight: 700; }}
        QPushButton[role="primary"]:hover {{ background: {p['accent_hover']}; border-color: {p['accent_hover']}; }}
        QPushButton[role="quiet"] {{ background: transparent; border-color: transparent; }}
        QPushButton[role="quiet"]:hover {{ background: {p['hover']}; border-color: {p['border']}; }}
        QPushButton[role="danger"] {{ color: #df8178; border-color: #8a4039; }}
        QPushButton:disabled, QToolButton:disabled {{ color: {p['muted']}; background: {p['panel']}; border-color: {p['panel']}; }}
        QSpinBox, QDoubleSpinBox {{ padding-right: 24px; }}
        QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
            width: 20px; border: none; background: transparent; border-radius: 5px; margin: 2px 3px; }}
        QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: right top; }}
        QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: right bottom; }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover,
        QDoubleSpinBox::down-button:hover {{ background: {p['hover']}; }}
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{arrow_up}"); width: 10px; height: 7px; }}
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{arrow_down}"); width: 10px; height: 7px; }}
        QComboBox {{ padding-right: 25px; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right; width: 23px;
            border: none; border-top-right-radius: 9px; border-bottom-right-radius: 9px; }}
        QComboBox::drop-down:hover {{ background: {p['hover']}; }}
        QComboBox::down-arrow {{ image: url("{arrow_down}"); width: 10px; height: 7px; }}
        QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus,
        QTextEdit:focus {{ border-color: {p['accent']}; }}
        QTabWidget::pane {{ background: {p['bg']}; border: 1px solid {p['border']}; border-radius: 12px; top: -1px; }}
        QSplitter::handle {{ background: {p['border']}; }}
        QSplitter::handle:hover {{ background: {p['accent']}; }}
        QTabBar::tab {{ background: transparent; color: {p['muted']}; padding: 10px 15px; border: none;
            border-bottom: 2px solid transparent; margin-right: 5px; font-weight: 600; }}
        QTabBar::tab:hover {{ color: {p['text']}; background: {p['hover']}; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
        QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; }}
        QToolButton[filtersActive="true"] {{ border-color: {p['accent']}; color: {p['accent']}; background: {p['accent_soft']}; }}
        QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {p['accent']}; border: 1px solid {p['accent']}; }}
        QFrame#fileDropArea {{ background: {p['panel']}; border: 2px dashed {p['accent']}; border-radius: 16px; }}
        QLabel#fileDropIcon {{ color: {p['accent']}; font-size: 48px; }}
        QLabel#fileDropTitle {{ font-size: 16px; font-weight: 600; }}
        QLabel#fileDropDetail {{ color: {p['muted']}; }}
        QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled,
        QPlainTextEdit:disabled {{ color: {p['muted']}; background: {p['panel']}; border-color: {p['panel']}; }}
        QListWidget, QTreeWidget {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 12px;
            padding: 5px; selection-background-color: {p['selection']}; outline: 0; }}
        QTreeWidget::item {{ padding: 7px 8px; border-bottom: 1px solid {p['border']}; }}
        QTreeWidget::item:hover, QListWidget::item:hover {{ background: {p['row_hover']}; }}
        QTableView {{ background: {p['panel']}; alternate-background-color: {p['control']}; border: 1px solid {p['border']};
            border-radius: 10px; gridline-color: transparent; selection-background-color: {p['selection']};
            selection-color: {p['text']}; outline: 0; }}
        QTableView::item {{ padding: 7px 8px; border-bottom: 1px solid {p['border']}; }}
        QTableView::item:hover {{ background: {p['row_hover']}; }}
        QHeaderView::section {{ background: {p['control']}; color: {p['muted']}; padding: 9px 10px;
            border: none; border-bottom: 1px solid {p['accent']}; font-size: 11px; font-weight: 700; }}
        QMenu {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 5px; }}
        QMenu::item {{ padding: 8px 26px; border-radius: 6px; }}
        QMenu::item:selected {{ background: {p['selection']}; color: {p['text']}; }}
        QMenu::separator {{ height: 1px; background: {p['border']}; margin: 4px 9px; }}
        QProgressBar {{ background: {p['control']}; color: {p['text']}; border: 1px solid {p['border']};
            border-radius: 7px; text-align: center; min-height: 12px; }}
        QProgressBar::chunk {{ background: {p['accent']}; border-radius: 6px; }}
        QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 5px; min-height: 28px; }}
        QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QToolTip {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['accent']}; padding: 6px 8px; }}
    ''')

def mono_icon(kind, mode):
    color_key = 'accent' if kind in {'import', 'export'} else 'text'
    color = QColor(PALETTES[mode][color_key])
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if kind == 'logo':
        painter.drawRoundedRect(QRectF(9, 7, 19, 26), 3, 3)
        painter.drawLine(QPointF(30, 11), QPointF(33, 29))
        painter.drawLine(QPointF(33, 29), QPointF(15, 36))
        painter.drawPolygon(QPolygonF([QPointF(18.5, 13), QPointF(23, 20), QPointF(18.5, 27), QPointF(14, 20)]))
    elif kind == 'settings':
        points = []
        for i in range(32):
            angle = 2 * math.pi * i / 32 - math.pi / 2
            radius = 15 if i % 4 in (1, 2) else 12
            points.append(QPointF(20 + radius * math.cos(angle), 20 + radius * math.sin(angle)))
        painter.drawPolygon(QPolygonF(points))
        painter.drawEllipse(QPointF(20, 20), 5, 5)
    elif kind == 'theme':
        painter.drawEllipse(QRectF(8, 8, 24, 24))
        painter.setBrush(color)
        painter.drawPie(QRectF(8, 8, 24, 24), 90 * 16, 180 * 16)
    elif kind == 'grid':
        for x in (8, 21):
            for y in (8, 21):
                painter.drawRoundedRect(QRectF(x, y, 10, 10), 2, 2)
    elif kind == 'list':
        for y in (9, 18, 27):
            painter.drawEllipse(QRectF(7, y - 2, 4, 4))
            painter.drawLine(QPointF(15, y), QPointF(33, y))
    elif kind == 'filter':
        painter.drawPolyline(QPolygonF([QPointF(6, 9), QPointF(34, 9), QPointF(24, 20), QPointF(24, 31), QPointF(17, 35), QPointF(17, 20), QPointF(6, 9)]))
    elif kind == 'flip':
        painter.drawArc(QRectF(8, 8, 24, 24), 35 * 16, 230 * 16)
        painter.drawPolyline(QPolygonF([QPointF(29, 7), QPointF(34, 9), QPointF(32, 14)]))
        painter.drawPolyline(QPolygonF([QPointF(11, 33), QPointF(6, 31), QPointF(8, 26)]))
    elif kind == 'import':
        painter.drawLine(QPointF(20, 5), QPointF(20, 24))
        painter.drawPolyline(QPolygonF([QPointF(12, 17), QPointF(20, 25), QPointF(28, 17)]))
        painter.drawLine(QPointF(8, 24), QPointF(8, 34))
        painter.drawLine(QPointF(8, 34), QPointF(32, 34))
        painter.drawLine(QPointF(32, 34), QPointF(32, 24))
    elif kind == 'export':
        painter.drawLine(QPointF(20, 25), QPointF(20, 6))
        painter.drawPolyline(QPolygonF([QPointF(12, 14), QPointF(20, 6), QPointF(28, 14)]))
        painter.drawLine(QPointF(8, 24), QPointF(8, 34))
        painter.drawLine(QPointF(8, 34), QPointF(32, 34))
        painter.drawLine(QPointF(32, 34), QPointF(32, 24))
    painter.end()
    return QIcon(pixmap)

class ColorDelegate(QStyledItemDelegate):
    COLORS = {'W': '#f4e6b6', 'U': '#4595d2', 'B': '#37333b', 'R': '#d94e42', 'G': '#4d965f'}
    NAMES = {'W': 'Blanco', 'U': 'Azul', 'B': 'Negro', 'R': 'Rojo', 'G': 'Verde'}

    def sizeHint(self, option, index):
        return QSize(88, max(26, super().sizeHint(option, index).height()))

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        identity = index.data(COLOR_ROLE) or ''
        opt.text = ''
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        colors = [self.COLORS[c] for c in 'WUBRG' if c in identity] or ['#999999']
        diameter, gap = (12, 3)
        width = len(colors) * diameter + (len(colors) - 1) * gap
        x = option.rect.center().x() - width / 2
        y = option.rect.center().y() - diameter / 2
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor('#aaaaaa'), 1))
        for color in colors:
            painter.setBrush(QColor(color))
            painter.drawEllipse(QRectF(x, y, diameter, diameter))
            x += diameter + gap
        painter.restore()
