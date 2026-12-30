"""Shared download indicator for the main window and scanner."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QWidget
from download_progress import current_activity, format_bytes
from i18n import tr

class DownloadIndicator(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('downloadIndicator')
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)
        self.label = QLabel()
        self.label.setObjectName('activityLabel')
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.bar = QProgressBar()
        self.bar.setObjectName('activityProgress')
        self.bar.setMinimumWidth(140)
        self.bar.setMaximumWidth(260)
        layout.addWidget(self.bar)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.hide()

    def refresh(self):
        state = current_activity()
        self.setVisible(state is not None)
        if state is None:
            return
        label, done, total, unit, detail = state
        label = tr(label)
        unit = tr(unit)
        detail = tr(detail)
        if unit == 'bytes':
            amounts = f'{format_bytes(done)} / {format_bytes(total)}' if total else format_bytes(done)
        else:
            amounts = f'{done:,} / {total:,} {unit}' if total else f'{done:,} {unit}'
        self.label.setText(' · '.join((part for part in (label, amounts, detail) if part)))
        if total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(min(1000, round(done * 1000 / total)))
            self.bar.setFormat('%p%')
        else:
            self.bar.setRange(0, 0)
