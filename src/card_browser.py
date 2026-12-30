"""Reusable list/grid views with on-demand thumbnail loading."""
import queue
import threading
import time
from PySide6.QtCore import QEvent, QObject, QRect, QRectF, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap, QTextLayout
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget
from image_service import load_preview
from card_skeleton import card_skeleton
from foil_effect import paint_foil
from appearance import mono_icon
from i18n import set_widget_text, tr
ROW_ROLE = int(Qt.ItemDataRole.UserRole) + 1
IMAGE_READY_ROLE = ROW_ROLE + 1
FOIL_INTENSITY = 55

def set_foil_intensity(value):
    global FOIL_INTENSITY
    FOIL_INTENSITY = max(0, min(100, int(value)))

def _text_lines(text, font, width, maximum):
    layout = QTextLayout(text.replace('\n', ' '), font)
    layout.beginLayout()
    lines = []
    while len(lines) < maximum:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        lines.append((line.textStart(), line.textLength()))
    layout.endLayout()
    if not lines:
        return ['']
    result = [text.replace('\n', ' ')[start:start + length].strip() for start, length in lines]
    end = lines[-1][0] + lines[-1][1]
    if end < len(text):
        result[-1] = result[-1].rstrip() + '…'
    return result

class CardTileDelegate(QStyledItemDelegate):
    """Draw card images and readable metadata without relying on clipped list labels."""

    def sizeHint(self, option, index):
        return QSize(184, 280)

    def paint(self, painter, option, index):
        row = index.data(ROW_ROLE) or {}
        rect = option.rect.adjusted(4, 4, -4, -4)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        palette = option.palette
        background = palette.color(QPalette.ColorRole.Highlight if selected else QPalette.ColorRole.Base)
        foreground = palette.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        if row.get('missing') and not selected:
            foreground = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        elif row.get('inactive') and not selected:
            foreground = QColor('#929292')
        border = palette.color(QPalette.ColorRole.Link) if selected or hovered else palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(border, 1.5 if selected else 1))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(rect), 12, 12)
        image_rect = QRect(rect.center().x() - 58, rect.top() + 8, 116, 162)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon) and (not icon.isNull()):
            pixmap = icon.pixmap(QSize(116, 162))
            painter.drawPixmap(image_rect, pixmap)
            if index.data(IMAGE_READY_ROLE) and row.get('finish') == 'Foil' and (not row.get('proxy')):
                phase = time.monotonic() % 2 / 2 if option.state & QStyle.StateFlag.State_MouseOver else 0.45
                paint_foil(painter, image_rect, FOIL_INTENSITY, phase, 6)
        painter.setPen(foreground)
        if selected:
            painter.setPen(QPen(border, 2))
            painter.drawLine(rect.left() + 12, rect.top() + 5, rect.right() - 12, rect.top() + 5)
        painter.setPen(foreground)
        font = option.font
        font.setBold(True)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        title = str(row.get('display_name') or row.get('name') or row.get('grid_label') or '')
        y = image_rect.bottom() + 7
        for line in _text_lines(title, font, rect.width() - 16, 3):
            painter.drawText(QRect(rect.left() + 8, y, rect.width() - 16, metrics.height()), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, line)
            y += metrics.height()
        font.setBold(False)
        font.setPointSizeF(max(8, font.pointSizeF() - 1))
        painter.setFont(font)
        details = tile_details(row)
        if details:
            status_height = 22 if row.get('status') else 0
            painter.drawText(QRect(rect.left() + 6, rect.bottom() - 33 - status_height, rect.width() - 12, 32), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, details)
        if row.get('status'):
            painter.setPen(QColor(row.get('status_color') or '#54b879'))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRect(rect.left() + 6, rect.bottom() - 24, rect.width() - 12, 20), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, str(row['status']))
        painter.restore()

def tile_details(row):
    parts = []
    if 'owned_quantity' in row:
        if row['owned_quantity']:
            parts.append(tr('Owned ×{count}').format(count=row['owned_quantity']))
        else:
            parts.append(tr('Missing'))
    elif 'quantity' in row:
        parts.append(f'×{row['quantity']}')
    if row.get('finish'):
        parts.append(row['finish'])
    if row.get('proxy'):
        parts.append(tr('Proxy'))
    if row.get('section'):
        parts.append(tr({'main': 'Main', 'commander': 'Commander', 'sideboard': 'Sideboard'}.get(row['section'], '')))
    first = ' · '.join(parts)
    second_parts = [str(row[k]) for k in ('set_code', 'rarity') if row.get(k)]
    if 'free_quantity' in row:
        second_parts.append(tr('{count} available').format(count=row['free_quantity']))
    if row.get('subtitle'):
        second_parts.append(row['subtitle'])
    second = ' · '.join(second_parts)
    return '\n'.join((s for s in (first, second) if s))

class ThumbnailLoader(QObject):
    ready = Signal(str, object)

    def __init__(self, folder, parent=None):
        super().__init__(parent)
        self.folder = folder
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.wanted = {}
        self.pending = set()
        self.cancel = threading.Event()
        threading.Thread(target=self._worker, daemon=True).start()

    def set_visible(self, owner, ids):
        with self.lock:
            self.wanted[owner] = set(ids)
            for card_id in ids:
                if card_id in self.pending:
                    continue
                self.pending.add(card_id)
                self.jobs.put(card_id)

    def release(self, owner):
        with self.lock:
            self.wanted.pop(owner, None)

    def stop(self):
        self.cancel.set()
        self.jobs.put(None)

    def _worker(self):
        while not self.cancel.is_set():
            card_id = self.jobs.get()
            if card_id is None:
                return
            with self.lock:
                needed = any((card_id in ids for ids in self.wanted.values()))
                if not needed:
                    self.pending.discard(card_id)
                    continue
            data = None
            if needed:
                try:
                    data = load_preview(card_id, self.folder, self.cancel, size='small')
                except Exception:
                    pass
            with self.lock:
                self.pending.discard(card_id)
            if needed and (not self.cancel.is_set()):
                try:
                    self.ready.emit(card_id, data)
                except RuntimeError:
                    return

class ImageGrid(QListWidget):
    selected = Signal(object)
    activated = Signal(object)
    context_row = Signal(object, object)

    def __init__(self, loader, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.owner = id(self)
        self.items_by_id = {}
        self.requested = set()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setIconSize(QSize(116, 162))
        self.setGridSize(QSize(184, 280))
        self.setItemDelegate(CardTileDelegate(self))
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QListView.SelectionMode.SingleSelection)
        self.currentItemChanged.connect(self._selected)
        self.itemActivated.connect(lambda item: self.activated.emit(item.data(ROW_ROLE)))
        self.loader.ready.connect(self._ready, Qt.ConnectionType.QueuedConnection)
        self.viewport().installEventFilter(self)
        self.verticalScrollBar().valueChanged.connect(self.schedule)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._visible)
        self.hover_item = None
        self.foil_timer = QTimer(self)
        self.foil_timer.setInterval(40)
        self.foil_timer.timeout.connect(self._animate_foil)

    def _context_menu(self, point):
        item = self.itemAt(point)
        if item:
            self.setCurrentItem(item)
            self.context_row.emit(item.data(ROW_ROLE), self.viewport().mapToGlobal(point))

    def mouseMoveEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if item != self.hover_item:
            self.hover_item = item
            if item and (item.data(ROW_ROLE) or {}).get('finish') == 'Foil':
                self.foil_timer.start()
            else:
                self.foil_timer.stop()
            self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover_item = None
        self.foil_timer.stop()
        self.viewport().update()
        super().leaveEvent(event)

    def _animate_foil(self):
        if self.hover_item is not None:
            self.viewport().update(self.visualItemRect(self.hover_item))

    def set_rows(self, rows):
        self.hover_item = None
        self.foil_timer.stop()
        self.clear()
        self.items_by_id = {}
        self.requested.clear()
        self.loader.release(self.owner)
        dark = self.palette().color(QPalette.ColorRole.Base).lightness() < 128
        placeholder = QIcon(card_skeleton(self.iconSize(), dark))
        for row in rows:
            item = QListWidgetItem(str(row.get('grid_label') or row.get('display_name') or row.get('name') or ''))
            item.setData(ROW_ROLE, row)
            item.setToolTip(tr('\n'.join((str(s) for s in (row.get('display_name') or row.get('name'), tile_details(row)) if s))))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            if row.get('proxy') or row.get('missing') or row.get('inactive'):
                item.setForeground(QBrush(QColor('#999999')))
            self.addItem(item)
            card_id = row.get('card_id')
            if card_id:
                item.setIcon(placeholder)
                self.items_by_id.setdefault(card_id, []).append(item)
        self.schedule()

    def _selected(self, current, _previous):
        if current:
            self.selected.emit(current.data(ROW_ROLE))

    def schedule(self, *_args):
        if hasattr(self, 'timer'):
            self.timer.start()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.schedule()
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.schedule()

    def hideEvent(self, event):
        self.loader.release(self.owner)
        super().hideEvent(event)

    def _visible(self):
        if not self.isVisible():
            return
        ids = []
        rect = self.viewport().rect()
        for card_id, items in self.items_by_id.items():
            if any((self.visualItemRect(item).intersects(rect) for item in items)):
                if card_id not in self.requested:
                    ids.append(card_id)
        self.loader.set_visible(self.owner, ids)

    @Slot(str, object)
    def _ready(self, card_id, data):
        if card_id not in self.items_by_id:
            return
        self.requested.add(card_id)
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            for item in self.items_by_id[card_id]:
                row = item.data(ROW_ROLE)
                image = QPixmap.fromImage(pixmap.toImage().convertToFormat(QImage.Format.Format_Grayscale8)) if row.get('proxy') or row.get('missing') else pixmap
                icon = QIcon(image.scaled(self.iconSize(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                item.setIcon(icon)
                item.setData(IMAGE_READY_ROLE, True)
        else:
            for item in self.items_by_id[card_id]:
                item.setIcon(QIcon())
                item.setToolTip(tr('Image unavailable'))
        self.schedule()

class CardBrowser(QWidget):
    """Keep the table selection as the source of truth in both views."""
    empty_action = Signal(str)

    def __init__(self, table, loader, parent=None):
        super().__init__(parent)
        self.table = table
        self.theme = 'dark'
        self.grid_mode = False
        self.empty_title = 'No cards to display'
        self.empty_detail = 'Try changing your search or filters.'
        self.filtered_empty_title = 'No cards match these filters'
        self.filtered_empty_detail = 'Clear a filter or try a different search.'
        self.grid = ImageGrid(loader)
        self.stack = QStackedWidget()
        self.stack.addWidget(table)
        self.stack.addWidget(self.grid)
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        self.empty_icon = QLabel('✧')
        self.empty_icon.setObjectName('emptyIcon')
        self.empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title_label = QLabel()
        self.empty_title_label.setObjectName('emptyTitle')
        self.empty_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_detail_label = QLabel()
        self.empty_detail_label.setObjectName('emptyDetail')
        self.empty_detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_detail_label.setWordWrap(True)
        empty_layout.addWidget(self.empty_icon)
        empty_layout.addWidget(self.empty_title_label)
        empty_layout.addWidget(self.empty_detail_label)
        self.empty_actions_layout = QHBoxLayout()
        self.empty_actions_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addLayout(self.empty_actions_layout)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.view_button = QToolButton()
        self.view_button.setIconSize(QSize(20, 20))
        self.view_button.clicked.connect(lambda: self.set_mode(not self.grid_mode))
        buttons.addWidget(self.view_button)
        layout.addLayout(buttons)
        layout.addWidget(self.stack)
        self.grid.selected.connect(self._grid_selected)
        model = table.model()
        model.modelReset.connect(self.rebuild)
        model.layoutChanged.connect(self.rebuild)
        model.rowsInserted.connect(self.rebuild)
        model.rowsRemoved.connect(self.rebuild)
        self.set_mode(False)

    def set_empty_state(self, title, detail, filtered_title='No cards match these filters', filtered_detail='Clear a filter or try a different search.', actions=()):
        self.empty_title, self.empty_detail = title, detail
        self.filtered_empty_title, self.filtered_empty_detail = filtered_title, filtered_detail
        while self.empty_actions_layout.count():
            item = self.empty_actions_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text, action_key in actions:
            action = QPushButton()
            set_widget_text(action, text)
            action.setProperty('role', 'primary' if not self.empty_actions_layout.count() else 'quiet')
            action.clicked.connect(lambda _checked=False, key=action_key: self.empty_action.emit(key))
            self.empty_actions_layout.addWidget(action)
        set_widget_text(self.empty_title_label, title)
        set_widget_text(self.empty_detail_label, detail)

    def set_mode(self, grid):
        self.grid_mode = bool(grid)
        self.view_button.setIcon(mono_icon('list' if grid else 'grid', self.theme))
        target = 'list' if grid else 'grid'
        self.view_button.setToolTip(tr(f'Switch to {target}'))
        self.view_button.setAccessibleName(tr(f'Switch to {target}'))
        self.rebuild()

    def set_theme(self, mode):
        self.theme = mode
        self.set_mode(self.grid_mode)

    def rebuild(self, *_args):
        model = self.table.model()
        if model.rowCount() == 0:
            self.grid.set_rows([])
            self.stack.setCurrentIndex(2)
            source_model = model.sourceModel() if hasattr(model, 'sourceModel') else None
            filtered_out = source_model is not None and source_model.rowCount() > 0
            title = self.filtered_empty_title if filtered_out else self.empty_title
            detail = self.filtered_empty_detail if filtered_out else self.empty_detail
            set_widget_text(self.empty_title_label, title)
            set_widget_text(self.empty_detail_label, detail)
            self.empty_actions_layout.parentWidget().setVisible(not filtered_out)
            return
        self.stack.setCurrentIndex(1 if self.grid_mode else 0)
        if not self.grid_mode:
            return
        rows = []
        for i in range(model.rowCount()):
            row = model.index(i, 0).data(ROW_ROLE)
            if row:
                rows.append(dict(row, _table_row=i))
        self.grid.set_rows(rows)

    def _grid_selected(self, row):
        index = self.table.model().index(row['_table_row'], 0)
        self.table.setCurrentIndex(index)
        self.table.selectRow(index.row())
