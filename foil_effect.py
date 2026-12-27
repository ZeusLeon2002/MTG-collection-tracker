"""Shared animated foil overlay for card images."""
import time
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath

def paint_foil(painter: QPainter, rect, intensity=55, phase=None, radius=7):
    if rect.isEmpty() or intensity <= 0:
        return
    phase = time.monotonic() % 2.4 / 2.4 if phase is None else phase
    target = QRectF(rect)
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(target, radius, radius)
    painter.setClipPath(clip)
    x = target.left() - target.width() * 0.7 + phase * target.width() * 1.7
    gradient = QLinearGradient(x, target.top(), x + target.width() * 0.75, target.bottom())
    for stop, color in ((0, '#66ff587d'), (0.25, '#66ffd65a'), (0.5, '#6649e8a5'), (0.75, '#666c87ff'), (1, '#66d36aff')):
        tint = QColor(color)
        tint.setAlpha(round(tint.alpha() * max(0, min(100, intensity)) / 100))
        gradient.setColorAt(stop, tint)
    painter.fillRect(target, gradient)
    painter.restore()
