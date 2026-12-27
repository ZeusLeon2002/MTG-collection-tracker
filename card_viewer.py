"""Full-screen card viewer with a blurred snapshot of the application."""
import threading
from pathlib import Path
from PySide6.QtCore import QSize, Qt, Signal, Slot, QTimer
from PySide6.QtGui import QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QDialog, QGraphicsBlurEffect, QLabel, QToolButton, QVBoxLayout, QWidget
from image_service import load_preview, load_second_face
from card_skeleton import card_skeleton
from foil_effect import paint_foil
import card_browser
from appearance import mono_icon
from i18n import translate_tree, tr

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
    clicked = Signal()

    def set_foil(self, enabled):
        self.foil = bool(enabled)
        if self.foil and (not hasattr(self, 'foil_timer')):
            self.foil_timer = QTimer(self)
            self.foil_timer.setInterval(45)
            self.foil_timer.timeout.connect(self.update)
        if hasattr(self, 'foil_timer'):
            self.foil_timer.start() if self.foil else self.foil_timer.stop()

    def paintEvent(self, event):
        super().paintEvent(event)
        pixmap = self.pixmap()
        if getattr(self, 'foil', False) and pixmap and (not pixmap.isNull()):
            size = pixmap.size().scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio)
            rect = self.contentsRect()
            target = rect.adjusted((rect.width() - size.width()) // 2, (rect.height() - size.height()) // 2, -(rect.width() - size.width()) // 2, -(rect.height() - size.height()) // 2)
            painter = QPainter(self)
            paint_foil(painter, target, card_browser.FOIL_INTENSITY)
            painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        event.accept()

class CardViewer(QDialog):
    loaded = Signal(object, object)
    back_loaded = Signal(object, object)

    def __init__(self, parent: QWidget, card_id: str, cache_dir: Path, preview: QPixmap | None=None, foil=False, double_faced=False):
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
        self.snapshot = parent.grab()
        self.background = QLabel(self)
        self.background.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.background.setScaledContents(True)
        blur = QGraphicsBlurEffect(self.background)
        blur.setBlurRadius(32)
        self.background.setGraphicsEffect(blur)
        self.card = CardImageLabel(self)
        self.card.set_foil(foil)
        self.card.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.card.clicked.connect(self._toggle_face)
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

    @Slot(object, object)
    def _loaded(self, data, error):
        if self.cancel.is_set():
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.source = pixmap
        self._fit()

    @Slot(object, object)
    def _back_loaded(self, data, _error):
        if self.cancel.is_set():
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.back_source = pixmap
            self.flip_button.show()
            self.flip_button.setToolTip(tr('Show front'))
            self.flip_button.setAccessibleName(tr('Show front'))
            self._fit()

    def _toggle_face(self):
        if self.back_source.isNull():
            return
        self.showing_back = not self.showing_back
        self.flip_button.setToolTip(tr('Show front' if self.showing_back else 'Show back'))
        self.flip_button.setAccessibleName(self.flip_button.toolTip())
        self._fit()

    def _fit(self):
        source = self.back_source if self.showing_back else self.source
        if not source.isNull():
            available_height = self.height() - (160 if self.flip_button.isVisible() else 88)
            self.card.setPixmap(source.scaled(max(1, self.width() - 64), max(1, available_height), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self.card.setPixmap(card_skeleton(QSize(190, 266), True))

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
