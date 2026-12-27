"""Monochrome application themes, icons and card-color table delegate."""
import math
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem
from app_paths import RESOURCE_DIR
COLOR_ROLE = int(Qt.ItemDataRole.UserRole) + 3
PALETTES = {'dark': dict(bg='#111111', panel='#1c1c1c', control='#262626', hover='#383838', border='#3e3e3e', text='#eeeeee', muted='#aaaaaa', selection='#484848', accent='#c5a45b'), 'light': dict(bg='#f4f4f4', panel='#ffffff', control='#e9e9e9', hover='#d9d9d9', border='#bcbcbc', text='#171717', muted='#555555', selection='#c7c7c7', accent='#987322')}

def apply_theme(app, mode):
    p = PALETTES.get(mode, PALETTES['dark'])
    suffix = 'light' if mode == 'light' else 'dark'
    arrow_up = (RESOURCE_DIR / 'assets' / f'field-arrow-up-{suffix}.svg').as_posix()
    arrow_down = (RESOURCE_DIR / 'assets' / f'field-arrow-down-{suffix}.svg').as_posix()
    app.setStyleSheet(f'\n        QMainWindow, QDialog, QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 13px; }}\n        QLabel {{ background: transparent; }}\n        QLabel#summary {{ color: {p['text']}; font-size: 16px; font-weight: 600; }}\n        QFrame#preview {{ background: {p['panel']}; border: 1px solid {p['border']}; border-radius: 16px; }}\n        QWidget#previewContents {{ background: {p['panel']}; }}\n        QLabel#image {{ background: {p['control']}; color: {p['muted']}; border-radius: 12px; }}\n        QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QPlainTextEdit {{\n            background: {p['control']}; color: {p['text']}; border: 1px solid {p['border']};\n            border-radius: 10px; padding: 6px 9px;\n        }}\n        QPushButton:hover, QToolButton:hover {{ background: {p['hover']}; }}\n        QPushButton:pressed, QToolButton:pressed {{ background: {p['selection']}; }}\n        QPushButton:disabled, QToolButton:disabled {{ color: {p['muted']}; background: {p['panel']};\n            border-color: {p['panel']}; }}\n        QSpinBox {{ padding-right: 22px; }}\n        QSpinBox::up-button, QSpinBox::down-button {{ width: 20px; border: none;\n            background: transparent; border-radius: 5px; margin: 2px 3px; }}\n        QSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: right top; }}\n        QSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: right bottom; }}\n        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {p['hover']}; }}\n        QSpinBox::up-arrow {{ image: url("{arrow_up}"); width: 10px; height: 7px; }}\n        QSpinBox::down-arrow {{ image: url("{arrow_down}"); width: 10px; height: 7px; }}\n        QComboBox {{ padding-right: 25px; }}\n        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: top right;\n            width: 23px; border: none; border-top-right-radius: 9px; border-bottom-right-radius: 9px; }}\n        QComboBox::drop-down:hover {{ background: {p['hover']}; }}\n        QComboBox::down-arrow {{ image: url("{arrow_down}"); width: 10px; height: 7px; }}\n        QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{\n            border-color: {p['accent']}; }}\n        QTabBar::tab:selected {{ border-bottom: 2px solid {p['accent']}; }}\n        QToolButton[filtersActive="true"] {{ border-color: {p['accent']}; }}\n        QCheckBox::indicator:checked, QRadioButton::indicator:checked {{\n            background: {p['accent']}; border: 1px solid {p['accent']}; }}\n        QFrame#fileDropArea {{ background: {p['panel']}; border: 2px dashed {p['accent']};\n            border-radius: 16px; }}\n        QLabel#fileDropIcon {{ color: {p['accent']}; font-size: 48px; }}\n        QLabel#fileDropTitle {{ font-size: 16px; font-weight: 600; }}\n        QLabel#fileDropDetail {{ color: {p['muted']}; }}\n        QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled, QPlainTextEdit:disabled {{\n            color: {p['muted']}; background: {p['panel']}; border-color: {p['panel']}; }}\n        QListWidget, QTreeWidget {{ background: {p['panel']}; border: 1px solid {p['border']};\n            border-radius: 12px; padding: 5px; selection-background-color: {p['selection']}; }}\n        QTreeWidget::item {{ padding: 5px; }}\n        QTableView {{ background: {p['panel']}; alternate-background-color: {p['control']};\n            border: 1px solid {p['border']}; border-radius: 10px;\n            gridline-color: {p['border']}; selection-background-color: {p['selection']};\n            selection-color: {p['text']}; }}\n        QTabWidget::pane {{ background: {p['bg']}; border: 1px solid {p['border']}; border-radius: 12px; }}\n        QHeaderView::section, QTabBar::tab {{ background: {p['control']}; color: {p['text']};\n            padding: 8px 12px; border: 1px solid {p['border']}; }}\n        QTabBar::tab {{ border-top-left-radius: 10px; border-top-right-radius: 10px; margin-right: 3px; }}\n        QTabBar::tab:selected, QMenu::item:selected {{ background: {p['selection']}; }}\n        QMenu {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border']};\n            border-radius: 10px; padding: 4px; }}\n        QMenu::item {{ padding: 7px 24px; }}\n        QProgressBar {{ border: 1px solid {p['border']}; text-align: center; }}\n        QProgressBar::chunk {{ background: {p['selection']}; }}\n    ')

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
