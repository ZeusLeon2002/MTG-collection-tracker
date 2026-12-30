"""Continuous, assisted camera scanner for the collection."""
import threading
import time
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
from image_service import load_preview
from card_filters import LanguageFilterButton
from download_widget import DownloadIndicator
from scanner_match import ScanGate, find_tesseract
from scanner_runtime import ScannerRuntime, ScannerSignals
from network_status import network_failed
from scanner_vision import cv2, signature_distance
from i18n import set_widget_text, show_question, show_warning, translate_tree, tr

class CameraView(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QPixmap()
        self.setMinimumSize(360, 260)

    def set_frame(self, image):
        self.image = QPixmap.fromImage(image)
        self.update()

    def clear_frame(self):
        self.image = QPixmap()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if not self.image.isNull():
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            x = (self.width() - size.width()) // 2
            y = (self.height() - size.height()) // 2
            painter.drawPixmap(x, y, self.image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        painter.end()

class ScannerDialog(QDialog):
    inventory_changed = Signal()
    preview_ready = Signal(int, object)

    def __init__(self, store, database_path, image_dir, parent=None, assembly_session=None):
        super().__init__(parent)
        self.store = store
        self.database_path = Path(database_path)
        self.image_dir = Path(image_dir)
        self.assembly_session = assembly_session
        self.setWindowTitle('Scan cards')
        self.resize(1060, 760)
        self.setMinimumSize(800, 600)
        self.signals = ScannerSignals(self)
        self.signals.frame.connect(self._frame, Qt.ConnectionType.QueuedConnection)
        self.signals.result.connect(self._result, Qt.ConnectionType.QueuedConnection)
        self.signals.status.connect(self._status, Qt.ConnectionType.QueuedConnection)
        self.signals.index_status.connect(self._index_status, Qt.ConnectionType.QueuedConnection)
        self.signals.ended.connect(self._ended, Qt.ConnectionType.QueuedConnection)
        self.preview_ready.connect(self._preview_loaded, Qt.ConnectionType.QueuedConnection)
        self.runtime = None
        self.generation = 0
        self.restart_pending = False
        self.closing = False
        self.gate = ScanGate()
        self.signature = b''
        self.last_seen = 0.0
        self.good_frame = False
        self.candidates = []
        self.candidate_source_rows = []
        self.live_candidates = []
        self.manual_mode = False
        self.selected_id = None
        self.preview_id = 0
        self.preview_cancel = threading.Event()
        self.executable = find_tesseract(store.get_preference('scanner_tesseract', ''))
        self._build()
        translate_tree(self)
        self.network_timer = QTimer(self)
        self.network_timer.setInterval(1000)
        self.network_timer.timeout.connect(lambda: self.network_notice.setVisible(network_failed()))
        self.network_timer.start()
        self.network_notice.setVisible(network_failed())
        self.start_camera()

    def _build(self):
        layout = QVBoxLayout(self)
        layout.addWidget(DownloadIndicator(self))
        controls = QHBoxLayout()
        controls.addWidget(QLabel('Camera'))
        self.camera = QComboBox()
        for index in range(6):
            self.camera.addItem(f'Device {index}', index)
        try:
            index = int(self.store.get_preference('scanner_camera', '0'))
        except (ValueError, TypeError):
            index = 0
        self.camera.setCurrentIndex(max(0, self.camera.findData(index)))
        controls.addWidget(self.camera)
        restart = QPushButton('Restart camera')
        restart.clicked.connect(self.restart_camera)
        controls.addWidget(restart)
        ocr = QPushButton('Configure OCR…')
        ocr.clicked.connect(self.configure_ocr)
        controls.addWidget(ocr)
        controls.addWidget(QLabel('Language'))
        self.language_filter = LanguageFilterButton()
        available = [row[0].lower() for row in self.store.connection.execute("SELECT DISTINCT lower(lang) FROM cards WHERE lang != '' ORDER BY lower(lang)")]
        self.language_filter.set_available_languages(available)
        stored_languages = self.store.get_preference('scanner_filter_languages', 'all')
        if stored_languages != 'all':
            self.language_filter.set_selected_languages({code for code in stored_languages.split(',') if code})
        self.language_filter.changed.connect(self._scanner_languages_changed)
        controls.addWidget(self.language_filter)
        self.stabilize = QCheckBox('Stabilize recognition')
        self.stabilize.setChecked(self.store.get_preference('scanner_stabilize', True))
        self.stabilize.setToolTip('Combines aligned frames and prioritizes sharper frames.')
        self.stabilize.toggled.connect(self._set_stabilize)
        controls.addWidget(self.stabilize)
        controls.addStretch()
        layout.addLayout(controls)
        body = QHBoxLayout()
        left = QVBoxLayout()
        self.camera_view = CameraView()
        left.addWidget(self.camera_view, 1)
        self.advice = QLabel('Hold a full card in front of the camera.')
        self.advice.setWordWrap(True)
        left.addWidget(self.advice)
        self.status = QLabel()
        self.status.setWordWrap(True)
        left.addWidget(self.status)
        self.index_status = QLabel('Preparing local visual index…')
        self.index_status.setWordWrap(True)
        left.addWidget(self.index_status)
        self.network_notice = QLabel('Scryfall is offline. Local scanning remains available with saved images.')
        self.network_notice.setWordWrap(True)
        left.addWidget(self.network_notice)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        right.addWidget(QLabel('Best match'))
        self.preview = QLabel('No matches')
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(160, 224)
        right.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.candidate_list = QListWidget()
        self.candidate_list.setMinimumHeight(100)
        self.candidate_list.currentRowChanged.connect(self._candidate_selected)
        right.addWidget(self.candidate_list, 1)
        search = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText('Name | set | number')
        self.query.setToolTip('Search by name or enter name | set | number.')
        self.query.returnPressed.connect(self.manual_search)
        search.addWidget(self.query, 1)
        find = QPushButton('Search')
        find.clicked.connect(self.manual_search)
        search.addWidget(find)
        live = QPushButton('View detection')
        live.clicked.connect(self.show_live)
        search.addWidget(live)
        right.addLayout(search)
        self.finish = QComboBox()
        right.addWidget(self.finish)
        self.assembly_choice = QComboBox()
        self.assembly_choice.setVisible(self.assembly_session is not None)
        right.addWidget(self.assembly_choice)
        add = QPushButton('Add to pending')
        if self.assembly_session is not None:
            set_widget_text(add, 'Confirm deck match')
        add.clicked.connect(self.add_selected)
        right.addWidget(add)
        body.addLayout(right, 2)
        layout.addLayout(body, 3)
        self.pending_label = QLabel('Pending cards · review finish and quantity before saving')
        if self.assembly_session is not None:
            set_widget_text(self.pending_label, 'Deck assembly matches are recorded in the checklist.')
        layout.addWidget(self.pending_label)
        self.pending = QTableWidget(0, 4)
        self.pending.setHorizontalHeaderLabels(['Card', 'Set', 'Finish', 'Quantity'])
        self.pending.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.pending.setMinimumHeight(190)
        self.pending.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.pending, 2)
        actions = QHBoxLayout()
        remove = QPushButton('Remove selected')
        remove.clicked.connect(self.remove_pending)
        self.remove_pending_button = remove
        actions.addWidget(remove)
        actions.addStretch()
        save = QPushButton('Add to collection')
        if self.assembly_session is not None:
            set_widget_text(save, 'Done')
        save.clicked.connect(self.save_pending)
        actions.addWidget(save)
        close = QPushButton('Close')
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        if self.assembly_session is not None:
            self.pending_label.hide()
            self.pending.hide()
            self.remove_pending_button.hide()

    def start_camera(self):
        if self.closing or self.runtime is not None:
            return
        if cv2 is None:
            set_widget_text(self.status, 'Install the OpenCV dependencies to use the scanner.')
            return
        index = self.camera.currentData()
        self.store.set_preference('scanner_camera', str(index))
        self.generation += 1
        self.signature = b''
        self.good_frame = False
        self.gate.previous, self.gate.count = (None, 0)
        self.runtime = ScannerRuntime(self.signals, self.generation, index, self.database_path, self.image_dir, self.executable, self.stabilize.isChecked())
        if not self.executable:
            set_widget_text(self.status, 'OCR is unavailable. The local visual index will be used; install Tesseract to identify printings.')
        else:
            set_widget_text(self.status, 'Opening camera…')
        self.runtime.start()

    def _set_stabilize(self, enabled):
        self.store.set_preference('scanner_stabilize', enabled)
        if self.runtime:
            self.runtime.stabilize = enabled

    def restart_camera(self):
        if self.runtime is None:
            self.start_camera()
        else:
            self.restart_pending = True
            self.runtime.stop()
            set_widget_text(self.status, 'Restarting camera…')

    def configure_ocr(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('Select the Tesseract executable'), '', tr('Executables (tesseract*);;All (*)'))
        if not path:
            return
        self.executable = find_tesseract(path)
        self.store.set_preference('scanner_tesseract', self.executable)
        self.restart_camera()

    @Slot(int, object, object, object)
    def _frame(self, generation, image, signature, advice):
        if generation != self.generation or self.closing:
            return
        self.camera_view.set_frame(image)
        self.signature = signature
        self.last_seen = time.monotonic()
        self.good_frame = bool(signature)
        set_widget_text(self.advice, '\n'.join(advice) if advice else 'Card detected. Keep it in focus.')

    @Slot(int, str)
    def _status(self, generation, message):
        if generation == self.generation and (not self.closing):
            set_widget_text(self.status, message)

    @Slot(int, int, str)
    def _index_status(self, generation, count, message):
        if generation == self.generation and (not self.closing):
            set_widget_text(self.index_status, f'{message} · {count:,}{tr(' images')}')

    @Slot(int)
    def _ended(self, generation):
        if generation != self.generation:
            return
        self.runtime = None
        self.camera_view.clear_frame()
        self.signature = b''
        self.good_frame = False
        if self.restart_pending and (not self.closing):
            self.restart_pending = False
            self.start_camera()

    @Slot(int, object)
    def _result(self, generation, result):
        if generation != self.generation or self.closing:
            return
        if not self.good_frame or time.monotonic() - self.last_seen > 1.0 or signature_distance(self.signature, result.signature) > 24:
            self.gate.observe(None)
            return
        set_widget_text(self.status, result.message)
        if result.candidates:
            self.live_candidates = result.candidates
            if not self.manual_mode:
                self._show_candidates(result.candidates)
        allowed = self._filter_language_rows(result.candidates)
        if result.candidates and (not allowed):
            set_widget_text(self.status, 'No matches in the selected languages.')
        automatic_id = result.automatic_id if any((row['card_id'] == result.automatic_id for row in allowed)) else None
        if self.gate.observe(automatic_id):
            card = next((r for r in allowed if r['card_id'] == automatic_id), None)
            if card:
                if self.assembly_session is not None:
                    choices = self.assembly_session.options_for(card)
                    if len(choices) == 1 and self.assembly_session.record(card, choices[0]):
                        set_widget_text(self.status, tr('Deck match confirmed: {name}.').format(name=card.get('display_name') or card['name']))
                    elif not choices:
                        set_widget_text(self.status, tr('This card does not match an unfinished deck slot.'))
                    else:
                        set_widget_text(self.status, tr('Several deck slots match. Select the intended slot and confirm.'))
                else:
                    finish = 'Normal' if card['nonfoil_available'] else 'Foil'
                    self._append(card, finish, 1)
                    set_widget_text(self.status, f'Added to pending: {card['name']}.')

    def _show_candidates(self, rows):
        old_id = self.selected_id
        self.candidate_source_rows = list(rows)
        rows = self._filter_language_rows(rows)
        old_ids = [r['card_id'] for r in self.candidates]
        self.candidates = rows
        if old_ids == [r['card_id'] for r in rows]:
            return
        self.candidate_list.blockSignals(True)
        self.candidate_list.clear()
        if not rows:
            self.selected_id = None
            self.finish.clear()
            self.preview.clear()
            set_widget_text(self.preview, 'No matches')
        for row in rows:
            score = f' · Match {row['match_score']}%' if 'match_score' in row else ''
            language = f' · {(row.get('lang') or '—').upper()}'
            item = QListWidgetItem(f'{row.get('display_name') or row['name']} · {row['set_code']} {row['collector_number']}{language}{score}')
            self.candidate_list.addItem(item)
        index = next((i for i, row in enumerate(rows) if row['card_id'] == old_id), 0)
        self.candidate_list.setCurrentRow(index if rows else -1)
        self.candidate_list.blockSignals(False)
        if rows:
            self._candidate_selected(index)

    def _filter_language_rows(self, rows):
        languages = self.language_filter.selected_languages()
        if languages is None:
            return list(rows)
        allowed = set(languages)
        return [row for row in rows if str(row.get('lang') or '').lower() in allowed]

    def _scanner_languages_changed(self, languages):
        stored = 'all' if languages is None else ','.join(languages)
        self.store.set_preference('scanner_filter_languages', stored)
        self.gate.observe(None)
        rows = self.live_candidates if not self.manual_mode else self.candidate_source_rows
        self._show_candidates(rows)

    def _candidate_selected(self, index):
        if not 0 <= index < len(self.candidates):
            return
        card = self.candidates[index]
        if self.assembly_session is not None:
            self.assembly_choice.clear()
            for requirement_index, copy_id in self.assembly_session.options_for(card):
                requirement = self.assembly_session.rows[requirement_index]
                label = f"{requirement.get('display_name') or requirement['name']} · {requirement['set_code']} {requirement['collector_number']} · {requirement['finish']} · {'Proxy' if requirement['proxy'] else 'Exact'} · {self.assembly_session.found[requirement_index]}/{requirement['quantity']}"
                if copy_id is not None:
                    detail = next((copy for copy in self.assembly_session.copy_details.get(requirement_index, []) if copy['copy_id'] == copy_id), {})
                    label += f" · Copy #{copy_id}"
                    if detail.get('condition'):
                        label += f" · {detail['condition']}"
                    if detail.get('location'):
                        label += f" · {detail['location']}"
                self.assembly_choice.addItem(label, (requirement_index, copy_id))
        if card['card_id'] == self.selected_id:
            return
        self.selected_id = card['card_id']
        self.finish.clear()
        for finish, key in (('Normal', 'nonfoil_available'), ('Foil', 'foil_available')):
            if card[key]:
                self.finish.addItem(finish)
        self.preview_cancel.set()
        self.preview_cancel = threading.Event()
        self.preview_id += 1
        token, cancel, card_id = (self.preview_id, self.preview_cancel, card['card_id'])
        set_widget_text(self.preview, 'Loading…')

        def worker():
            try:
                data = load_preview(card_id, self.image_dir, cancel)
            except Exception:
                data = None
            if not cancel.is_set():
                try:
                    self.preview_ready.emit(token, data)
                except RuntimeError:
                    pass
        threading.Thread(target=worker, daemon=True).start()

    @Slot(int, object)
    def _preview_loaded(self, token, data):
        if token != self.preview_id or self.closing:
            return
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.preview.setPixmap(pixmap.scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            set_widget_text(self.preview, 'Image unavailable')

    def manual_search(self):
        query = self.query.text().strip()
        if query:
            parts = [part.strip() for part in query.split('|')]
            if len(parts) > 1 and parts[0] and parts[1]:
                rows = [dict(row) for row in self.store.find_import_cards(parts[0], parts[1], parts[2] if len(parts) > 2 else '')]
            else:
                rows = [dict(r) for r in self.store.search_cards(query, limit=100, languages=self.language_filter.selected_languages())]
            rows = self._filter_language_rows(rows)
            if rows:
                self.manual_mode = True
                self._show_candidates(rows)
            else:
                set_widget_text(self.status, 'No cards matched that search.')

    def show_live(self):
        self.manual_mode = False
        if self.live_candidates:
            self._show_candidates(self.live_candidates)

    def add_selected(self):
        index = self.candidate_list.currentRow()
        if not 0 <= index < len(self.candidates):
            return
        card = self.candidates[index]
        if self.assembly_session is not None:
            requirement_index = self.assembly_choice.currentData()
            if requirement_index is None:
                set_widget_text(self.status, tr('No unfinished deck slot matches this printing.'))
                return
            if self.assembly_session.record(card, requirement_index):
                self.gate.mark_added(card['card_id'])
                set_widget_text(self.status, tr('Deck match confirmed: {name}.').format(name=card.get('display_name') or card['name']))
            return
        if not self.finish.currentText():
            return
        self._append(card, self.finish.currentText(), 1)
        self.gate.mark_added(card['card_id'])
        set_widget_text(self.status, f'Added to pending: {card['name']}.')

    def _append(self, card, finish, qty):
        for row in range(self.pending.rowCount()):
            item = self.pending.item(row, 0)
            combo = self.pending.cellWidget(row, 2)
            spin = self.pending.cellWidget(row, 3)
            if item and item.data(Qt.ItemDataRole.UserRole) == card['card_id'] and isinstance(combo, QComboBox) and (combo.currentText() == finish) and isinstance(spin, QSpinBox):
                spin.setValue(spin.value() + qty)
                return
        row = self.pending.rowCount()
        self.pending.insertRow(row)
        name = QTableWidgetItem(card.get('display_name') or card['name'])
        name.setData(Qt.ItemDataRole.UserRole, card['card_id'])
        name.setFlags(name.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.pending.setItem(row, 0, name)
        edition = QTableWidgetItem(f'{card['set_code']} {card['collector_number']} · {(card.get('lang') or '—').upper()}')
        edition.setFlags(edition.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.pending.setItem(row, 1, edition)
        combo = QComboBox()
        for label, key in (('Normal', 'nonfoil_available'), ('Foil', 'foil_available')):
            if card[key]:
                combo.addItem(label)
        combo.setCurrentText(finish)
        self.pending.setCellWidget(row, 2, combo)
        spin = QSpinBox()
        spin.setRange(1, 9999)
        spin.setValue(qty)
        self.pending.setCellWidget(row, 3, spin)

    def remove_pending(self):
        rows = sorted({index.row() for index in self.pending.selectedIndexes()}, reverse=True)
        for row in rows:
            self.pending.removeRow(row)

    def save_pending(self):
        if self.assembly_session is not None:
            self.accept()
            return
        entries = []
        for row in range(self.pending.rowCount()):
            item = self.pending.item(row, 0)
            combo = self.pending.cellWidget(row, 2)
            spin = self.pending.cellWidget(row, 3)
            if item and isinstance(combo, QComboBox) and isinstance(spin, QSpinBox):
                entries.append((item.data(Qt.ItemDataRole.UserRole), combo.currentText(), spin.value()))
        if not entries:
            return
        try:
            self.store.add_cards_batch(entries)
        except ValueError as error:
            show_warning(self, 'Could not save', str(error))
            return
        self.pending.setRowCount(0)
        self.inventory_changed.emit()
        set_widget_text(self.status, 'Cards saved to the collection.')

    def _confirm_close(self):
        if self.pending.rowCount() and (not self.closing):
            return show_question(self, 'Pending cards', 'There are unsaved cards. Close and discard them?', QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Discard
        return True

    def _stop(self):
        self.closing = True
        self.preview_cancel.set()
        if self.runtime:
            self.runtime.stop()

    def closeEvent(self, event):
        if not self._confirm_close():
            event.ignore()
            return
        self._stop()
        event.accept()
        self.done(QDialog.DialogCode.Rejected)

    def reject(self):
        if not self._confirm_close():
            return
        self._stop()
        super().reject()
