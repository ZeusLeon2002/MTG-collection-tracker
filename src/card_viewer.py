"""Full-screen card viewer with a blurred snapshot of the application."""
import threading
from pathlib import Path
import math
from PySide6.QtCore import QEasingCurve, QPointF, QRect, QRectF, QSize, Qt, Signal, Slot, QTimer, QPropertyAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette, QPixmap, QPolygonF, QTransform
from PySide6.QtWidgets import QDialog, QGraphicsBlurEffect, QLabel, QToolButton, QVBoxLayout, QWidget
from image_service import load_preview, load_second_face, load_standard_card_back
from card_skeleton import card_skeleton
from app_paths import RESOURCE_DIR
from foil_effect import paint_foil
import card_browser
from appearance import mono_icon
from i18n import translate_tree, tr


def _make_card_back(size=QSize(744, 1040)):
    """Draw a neutral, app-local card reverse for ordinary single-faced cards."""
    image = QPixmap(size)
    image.fill(QColor('#101a2b'))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size.width(), size.height())
    gradient.setColorAt(0, QColor('#172942'))
    gradient.setColorAt(0.5, QColor('#263954'))
    gradient.setColorAt(1, QColor('#101827'))
    painter.fillRect(QRectF(image.rect()), gradient)
    outer = QRectF(22, 22, size.width() - 44, size.height() - 44)
    painter.setPen(QColor('#c8a85e'))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(outer, 42, 42)
    inner = outer.adjusted(16, 16, -16, -16)
    painter.setPen(QColor('#64728a'))
    painter.drawRoundedRect(inner, 32, 32)
    center = QPointF(size.width() / 2, size.height() / 2)
    radius = size.width() * 0.23
    painter.setPen(QColor('#d7bd7c'))
    painter.setBrush(QColor('#172437'))
    painter.drawEllipse(center, radius, radius)
    painter.setPen(QColor('#8998ad'))
    painter.drawEllipse(center, radius * 0.76, radius * 0.76)
    colors = ('#f5f0db', '#4e9bd0', '#8b6ba8', '#d85b51', '#5c9a65')
    dot_radius = radius * 0.17
    orbit = radius * 0.54
    for index, color in enumerate(colors):
        angle = math.radians(-90 + index * 72)
        point = QPointF(center.x() + math.cos(angle) * orbit, center.y() + math.sin(angle) * orbit)
        painter.setPen(QColor('#101827'))
        painter.setBrush(QColor(color))
        painter.drawEllipse(point, dot_radius, dot_radius)
    painter.end()
    return image


def _local_card_back():
    """Return a user supplied card-back asset, if present."""
    assets = RESOURCE_DIR / 'assets'
    for filename in ('card_back.png', 'card_back.jpg', 'card-back.png', 'card-back.jpg'):
        path = assets / filename
        if path.is_file():
            image = QPixmap(str(path))
            if not image.isNull():
                return image
    return None

class PreviewLabel(QLabel):
    clicked = Signal()

    def set_foil(self, enabled):
        self.foil = bool(enabled)
        if self.foil and (not hasattr(self, 'foil_timer')):
            self.foil_timer = QTimer(self)
            self.foil_timer.setInterval(45)
            self.foil_timer.timeout.connect(self.update)
        if hasattr(self, 'foil_timer'):
            self.foil_timer.start() if self.foil else self.foil_timer.stop()
        self.update()

    def paintEvent(self, event):
        if self.text() == 'Loading image…':
            size = self.size().boundedTo(QSize(190, 266))
            dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
            image = card_skeleton(size, dark)
            painter = QPainter(self)
            painter.drawPixmap((self.width() - size.width()) // 2, (self.height() - size.height()) // 2, image)
            painter.end()
        else:
            super().paintEvent(event)
        if getattr(self, 'foil', False) and self.pixmap() and (not self.pixmap().isNull()):
            source = self.pixmap()
            size = source.size().scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio)
            rect = self.contentsRect()
            target = rect.adjusted((rect.width() - size.width()) // 2, (rect.height() - size.height()) // 2, -(rect.width() - size.width()) // 2, -(rect.height() - size.height()) // 2)
            painter = QPainter(self)
            paint_foil(painter, target, card_browser.FOIL_INTENSITY)
            painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
        else:
            super().mousePressEvent(event)

class CardImageLabel(QLabel):
    angle_changed = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.angle = 0.0
        self.pitch = 0.0
        self.drag_position = None
        self.back_pixmap = QPixmap()
        self.back_is_card_back = True
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_foil(self, enabled):
        self.foil = bool(enabled)
        if self.foil and (not hasattr(self, 'foil_timer')):
            self.foil_timer = QTimer(self)
            self.foil_timer.setInterval(45)
            self.foil_timer.timeout.connect(self.update)
        if hasattr(self, 'foil_timer'):
            self.foil_timer.start() if self.foil else self.foil_timer.stop()

    def set_back_pixmap(self, pixmap, is_card_back=False):
        self.back_pixmap = QPixmap(pixmap)
        self.back_is_card_back = is_card_back
        self.update()

    def set_angle(self, angle):
        self.angle = float(angle) % 360.0
        self.update()
        self.angle_changed.emit(self.angle)

    def paintEvent(self, event):
        front = self.pixmap()
        if front is None or front.isNull():
            return
        radians = math.radians(self.angle)
        back_visible = math.cos(radians) < 0
        pixmap = self.back_pixmap if back_visible and not self.back_pixmap.isNull() else front
        center = QPointF(self.width() / 2, self.height() / 2)
        half_width, half_height = front.width() / 2, front.height() / 2
        yaw, pitch = radians, math.radians(self.pitch)
        cos_yaw, sin_yaw = math.cos(yaw), math.sin(yaw)
        cos_pitch, sin_pitch = math.cos(pitch), math.sin(pitch)
        focal_length = max(front.width(), front.height()) * 2.7
        thickness = max(2.0, min(front.width(), front.height()) * 0.018)
        face_z = -thickness / 2 if back_visible else thickness / 2

        def project(x, y, z):
            rotated_x = x * cos_yaw + z * sin_yaw
            rotated_z = -x * sin_yaw + z * cos_yaw
            rotated_y = y * cos_pitch - rotated_z * sin_pitch
            depth = y * sin_pitch + rotated_z * cos_pitch
            perspective = focal_length / max(focal_length * 0.42, focal_length - depth)
            return QPointF(center.x() + rotated_x * perspective, center.y() + rotated_y * perspective)

        corners = ((-half_width, -half_height), (half_width, -half_height),
                   (half_width, half_height), (-half_width, half_height))
        quad = QPolygonF([project(x, y, face_z) for x, y in corners])
        back_z = thickness / 2 if back_visible else -thickness / 2
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Several offset silhouettes give the card a soft, visible cast shadow.
        for offset, alpha in ((18, 9), (13, 15), (9, 25), (5, 38), (2, 52)):
            shadow = QPolygonF([QPointF(point.x() + offset * 0.55, point.y() + offset) for point in quad])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawPolygon(shadow)

        # Draw the visible card edge between the front and back planes.
        if abs(sin_yaw) > 0.035:
            side_x = -math.copysign(half_width, sin_yaw)
            edge = QPolygonF((
                project(side_x, -half_height, face_z),
                project(side_x, half_height, face_z),
                project(side_x, half_height, back_z),
                project(side_x, -half_height, back_z),
            ))
            edge_gradient = QLinearGradient(edge[0], edge[1])
            edge_gradient.setColorAt(0, QColor('#d5bc7d'))
            edge_gradient.setColorAt(0.42, QColor('#3b3428'))
            edge_gradient.setColorAt(1, QColor('#161719'))
            painter.setBrush(edge_gradient)
            painter.setPen(QColor('#111318'))
            painter.drawPolygon(edge)

        if abs(sin_pitch) > 0.20:
            side_y = math.copysign(half_height, sin_pitch)
            edge = QPolygonF((
                project(-half_width, side_y, face_z),
                project(half_width, side_y, face_z),
                project(half_width, side_y, back_z),
                project(-half_width, side_y, back_z),
            ))
            painter.setBrush(QColor('#292821'))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(edge)

        source_rect = QRectF(0, 0, pixmap.width(), pixmap.height())
        if back_visible:
            source_quad = QPolygonF((source_rect.topRight(), source_rect.topLeft(), source_rect.bottomLeft(), source_rect.bottomRight()))
        else:
            source_quad = QPolygonF((source_rect.topLeft(), source_rect.topRight(), source_rect.bottomRight(), source_rect.bottomLeft()))
        transform = QTransform()
        if not QTransform.quadToQuad(source_quad, quad, transform):
            painter.end()
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setTransform(transform)
        painter.drawPixmap(QPointF(0, 0), pixmap)
        if getattr(self, 'foil', False) and (not back_visible or not self.back_is_card_back):
            paint_foil(painter, source_rect, card_browser.FOIL_INTENSITY, radius=8)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_position is not None:
            current = event.position().toPoint()
            delta = current - self.drag_position
            self.drag_position = current
            self.angle = (self.angle + delta.x() * 0.9) % 360.0
            self.pitch = max(-48.0, min(48.0, self.pitch - delta.y() * 0.45))
            self.update()
            self.angle_changed.emit(self.angle)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_position = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

class CardViewer(QDialog):
    loaded = Signal(object, object)
    back_loaded = Signal(object, object)
    standard_back_loaded = Signal(object, object)

    def __init__(self, parent: QWidget, card_id: str, cache_dir: Path, preview: QPixmap | None=None,
                 foil=False, double_faced=False, origin_rect: QRect | None=None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Full-screen view')
        self.setStyleSheet('QDialog { background: #101010; } QLabel { background: transparent; color: #dddddd; }')
        self.cancel = threading.Event()
        self.finished.connect(lambda _result: self.cancel.set())
        self.source = QPixmap(preview) if preview is not None else QPixmap()
        self.back_source = QPixmap()
        self.showing_back = False
        self.double_faced = double_faced
        self.cache_dir = cache_dir
        self.card_id = card_id
        self.origin_rect = QRect(origin_rect) if origin_rect is not None else QRect()
        self.transition_label = None
        self.transition_animation = None
        self.snapshot = parent.grab()
        self.snapshot = self.snapshot.scaled(parent.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
        self.snapshot.setDevicePixelRatio(1.0)
        self.background = QLabel(self)
        self.background.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.background.setScaledContents(False)
        self.background.setAlignment(Qt.AlignmentFlag.AlignCenter)
        blur = QGraphicsBlurEffect(self.background)
        blur.setBlurRadius(32)
        self.background.setGraphicsEffect(blur)
        self.card = CardImageLabel(self)
        card_policy = self.card.sizePolicy()
        card_policy.setRetainSizeWhenHidden(True)
        self.card.setSizePolicy(card_policy)
        # A small default yaw and pitch make the card read as a physical object
        # immediately, before the user starts dragging it.
        self.card.angle = 11.0
        self.card.pitch = -5.0
        self.card.set_foil(foil)
        self.card.setAlignment(Qt.AlignmentFlag.AlignCenter)
        local_card_back = _local_card_back()
        self.normal_card_back = local_card_back if local_card_back is not None else _make_card_back()
        self.has_local_card_back = local_card_back is not None
        self.card.set_back_pixmap(self.normal_card_back, is_card_back=True)
        self.card.angle_changed.connect(self._angle_changed)
        self.flip_button = QToolButton(self)
        self.flip_button.setIcon(mono_icon('flip', 'dark'))
        self.flip_button.setIconSize(QSize(24, 24))
        self.flip_button.setToolTip('Show back')
        self.flip_button.setAccessibleName('Show back')
        self.flip_button.clicked.connect(self._toggle_face)
        self.flip_button.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.addStretch()
        layout.addWidget(self.card, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.flip_button, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        self.loaded.connect(self._loaded, Qt.ConnectionType.QueuedConnection)
        self.back_loaded.connect(self._back_loaded, Qt.ConnectionType.QueuedConnection)
        self.standard_back_loaded.connect(self._standard_back_loaded, Qt.ConnectionType.QueuedConnection)
        translate_tree(self)
        self._fit()

        def worker():
            try:
                data = load_preview(card_id, cache_dir, self.cancel, size='large')
                if not self.cancel.is_set():
                    self.loaded.emit(data, None)
            except Exception as error:
                if not self.cancel.is_set():
                    try:
                        self.loaded.emit(None, str(error))
                    except RuntimeError:
                        pass
        threading.Thread(target=worker, daemon=True).start()
        if not self.has_local_card_back:
            def standard_back_worker():
                try:
                    data = load_standard_card_back(cache_dir, self.cancel)
                    if data and not self.cancel.is_set():
                        self.standard_back_loaded.emit(data, None)
                except Exception as error:
                    if not self.cancel.is_set():
                        try:
                            self.standard_back_loaded.emit(None, str(error))
                        except RuntimeError:
                            pass
            threading.Thread(target=standard_back_worker, daemon=True).start()
        if self.double_faced:

            def back_worker():
                try:
                    data = load_second_face(card_id, cache_dir, self.cancel, size='large')
                    if not self.cancel.is_set():
                        self.back_loaded.emit(data, None)
                except Exception as error:
                    if not self.cancel.is_set():
                        try:
                            self.back_loaded.emit(None, str(error))
                        except RuntimeError:
                            pass
            threading.Thread(target=back_worker, daemon=True).start()

    def showFullScreen(self):
        if not self.origin_rect.isEmpty() and not self.source.isNull():
            # Hide the final card before the fullscreen window is first drawn;
            # the animated copy will be the only card visible during the zoom.
            self.card.hide()
        super().showFullScreen()
        if not self.origin_rect.isEmpty():
            # Let the window manager finish moving the dialog to the screen
            # bounds before converting the source's global rectangle.
            QTimer.singleShot(80, self._start_zoom_transition)

    def _start_zoom_transition(self):
        if self.cancel.is_set() or self.source.isNull() or self.origin_rect.isEmpty():
            self.card.show()
            return
        start = QRect(self.mapFromGlobal(self.origin_rect.topLeft()), self.origin_rect.size())
        target = self.card.geometry().adjusted(40, 40, -40, -40)
        if start.isEmpty() or target.isEmpty():
            self.card.show()
            return
        label = QLabel(self)
        label.setContentsMargins(0, 0, 0, 0)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setScaledContents(True)
        label.setPixmap(self.source)
        label.setGeometry(start)
        label.show()
        label.raise_()
        self.transition_label = label
        animation = QPropertyAnimation(label, b'geometry', self)
        animation.setDuration(500)
        animation.setStartValue(start)
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(self._finish_zoom_transition)
        self.transition_animation = animation
        animation.start()

    def _finish_zoom_transition(self):
        if self.transition_label is not None:
            self.transition_label.hide()
            self.transition_label.deleteLater()
            self.transition_label = None
        self.card.show()
        if self.flip_button.isVisible():
            self.flip_button.raise_()

    @Slot(object, object)
    def _loaded(self, data, error):
        if self.cancel.is_set():
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.source = pixmap
            if self.transition_label is not None:
                self.transition_label.setPixmap(pixmap)
        self._fit()

    @Slot(object, object)
    def _back_loaded(self, data, _error):
        if self.cancel.is_set():
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.back_source = pixmap
            self.card.set_back_pixmap(pixmap, is_card_back=False)
            self.flip_button.show()
            self._angle_changed(self.card.angle)
            self._fit()

    @Slot(object, object)
    def _standard_back_loaded(self, data, _error):
        if self.cancel.is_set() or self.has_local_card_back or not self.back_source.isNull():
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.normal_card_back = pixmap
            self.card.set_back_pixmap(pixmap, is_card_back=True)
            self._fit()

    def _toggle_face(self):
        if self.back_source.isNull():
            return
        self.showing_back = not self.showing_back
        self.card.set_angle(180.0 if self.showing_back else 0.0)
        self._fit()

    def _angle_changed(self, angle):
        if self.back_source.isNull():
            return
        self.showing_back = math.cos(math.radians(angle)) < 0
        label = tr('Show front' if self.showing_back else 'Show back')
        self.flip_button.setToolTip(label)
        self.flip_button.setAccessibleName(label)

    def _fit(self):
        source = self.source
        shadow_margin = 40
        content_margin = 32
        button_reserve = self.flip_button.sizeHint().height() + 8 if self.double_faced else 0
        available_width = max(1, self.width() - content_margin * 2 - shadow_margin * 2)
        available_height = max(1, self.height() - content_margin * 2 - shadow_margin * 2 - button_reserve)
        if not source.isNull():
            # Reserve this space from the first layout pass for DFCs. Otherwise
            # revealing the flip button briefly makes the layout grow the
            # fullscreen dialog before its next resize can refit the card.
            fitted = source.scaled(available_width, available_height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.card.setPixmap(fitted)
            if not self.back_source.isNull():
                back = self.back_source.scaled(fitted.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.card.set_back_pixmap(back, is_card_back=False)
            else:
                back = self.normal_card_back.scaled(fitted.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
                self.card.set_back_pixmap(back, is_card_back=True)
            self.card.setFixedSize(fitted.width() + 80, fitted.height() + 80)
        else:
            original = card_skeleton(QSize(350, 490), True)
            skeleton = original.scaled(available_width, available_height, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.card.setPixmap(skeleton)
            self.card.setFixedSize(skeleton.width() + 80, skeleton.height() + 80)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, 'background') or not hasattr(self, 'card'):
            return
        self.background.setGeometry(-32, -32, self.width() + 64, self.height() + 64)
        self.background.setPixmap(self.snapshot)
        self.background.lower()
        self._fit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.reject()
        else:
            super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(event)
