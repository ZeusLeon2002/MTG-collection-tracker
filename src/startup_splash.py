"""Small translucent startup screen shown while the main window is prepared."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap, QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget


class StartupSplash(QWidget):
    def __init__(self, icon_path: Path, parent=None):
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(440, 280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        panel = QFrame()
        panel.setObjectName('splashPanel')
        panel.setStyleSheet('''
            QFrame#splashPanel { background: rgba(18, 18, 20, 224); border: 1px solid rgba(210, 178, 100, 115); border-radius: 24px; }
            QLabel { color: #eeeeee; background: transparent; }
            QProgressBar { height: 9px; border: 0; border-radius: 4px; background: rgba(255,255,255,35); }
            QProgressBar::chunk { border-radius: 4px; background: #c9a85d; }
        ''')
        content = QVBoxLayout(panel)
        content.setContentsMargins(26, 22, 26, 24)
        content.setSpacing(16)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(icon_path))
        if not pixmap.isNull():
            self.icon.setPixmap(pixmap.scaled(112, 112, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        content.addWidget(self.icon, 1)
        self.message = QLabel('Starting application…')
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setStyleSheet('font-size: 13px; font-weight: 600;')
        content.addWidget(self.message)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        content.addWidget(self.progress)
        layout.addWidget(panel)
        screen = QGuiApplication.primaryScreen()
        if screen:
            bounds = screen.availableGeometry()
            self.move(bounds.center() - self.rect().center())

    def set_progress(self, value: int, message: str):
        self.progress.setValue(max(0, min(100, int(value))))
        self.message.setText(message)
        self.update()
