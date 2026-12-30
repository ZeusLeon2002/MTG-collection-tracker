"""Shared animated foil overlay for card images."""
import time
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QGradient, QLinearGradient, QPainter, QPainterPath

def paint_foil(painter: QPainter, rect, intensity=55, phase=None, radius=7):
    if rect.isEmpty() or intensity <= 0:
        return
    phase = time.monotonic() % 2.4 / 2.4 if phase is None else phase
    target = QRectF(rect)
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(target, radius, radius)
    painter.setClipPath(clip)
    # Move the gradient by exactly one repeat vector per cycle. Matching the
    # first and last colors makes both the spatial seam and the time loop
    # continuous, so phase 1 looks identical to phase 0.
    vector_x = target.width() * 0.82
    vector_y = target.height()
    x = target.left() - vector_x + phase * vector_x
    y = target.top() - vector_y + phase * vector_y
    gradient = QLinearGradient(x, y, x + vector_x, y + vector_y)
    gradient.setSpread(QGradient.Spread.RepeatSpread)
    colors = (
        (0.00, '#66ff587d'),
        (0.16, '#66ffd65a'),
        (0.32, '#6649e8a5'),
        (0.48, '#666cdb75'),
        (0.64, '#666c87ff'),
        (0.82, '#66d36aff'),
        (1.00, '#66ff587d'),
    )
    for stop, color in colors:
        tint = QColor(color)
        tint.setAlpha(round(tint.alpha() * max(0, min(100, intensity)) / 100))
        gradient.setColorAt(stop, tint)
    painter.fillRect(target, gradient)
    painter.restore()
