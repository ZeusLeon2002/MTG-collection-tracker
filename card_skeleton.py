"""A card-shaped loading placeholder shared by previews and grids."""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap

def card_skeleton(size: QSize, dark: bool) -> QPixmap:
    pixmap = QPixmap(size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size.width() / 190, size.height() / 266)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor('#353535' if dark else '#dedede'))
    painter.drawRoundedRect(QRectF(1, 1, 188, 264), 10, 10)
    painter.setBrush(QColor('#494949' if dark else '#c9c9c9'))
    painter.drawRoundedRect(QRectF(12, 14, 166, 119), 5, 5)
    painter.drawRoundedRect(QRectF(12, 145, 122, 10), 4, 4)
    painter.drawRoundedRect(QRectF(12, 166, 166, 7), 3, 3)
    painter.drawRoundedRect(QRectF(12, 179, 149, 7), 3, 3)
    painter.drawRoundedRect(QRectF(12, 192, 158, 7), 3, 3)
    painter.end()
    return pixmap
