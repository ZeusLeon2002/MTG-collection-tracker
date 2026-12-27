"""First-run preferences and preparation progress wizard."""
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QProgressBar, QRadioButton, QScrollArea, QVBoxLayout, QWizard, QWizardPage, QWidget
from card_languages import LANGUAGE_NAMES, language_name
from i18n import set_language, translate_tree, tr

class PreparationPage(QWizardPage):

    def __init__(self, wizard):
        super().__init__()
        self.wizard = wizard
        self.setTitle('Preparing the application')
        layout = QVBoxLayout(self)
        self.status = QLabel('Preparation will begin when you reach this step.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat('%p%')
        layout.addWidget(self.progress)
        self.details = QLabel()
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        layout.addStretch()

    def initializePage(self):
        self.wizard.button(QWizard.BackButton).setEnabled(False)
        self.wizard.button(QWizard.BackButton).hide()
        self.wizard.button(QWizard.FinishButton).setEnabled(False)
        QTimer.singleShot(0, self.wizard.begin_preparation)

    def isComplete(self):
        return self.wizard.preparation_complete

class FirstRunWizard(QWizard):
    language_changed = Signal(str)
    preparation_requested = Signal(object)
    preparation_progress = Signal(int, str)
    preparation_finished = Signal(object, object)

    def __init__(self, languages, initial_language='en', parent=None):
        super().__init__(parent)
        self.setWindowTitle('Initial setup')
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoCancelButton, True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowCloseButtonHint)
        self.setModal(True)
        self.resize(670, 590)
        self.preparation_started = False
        self.preparation_complete = False
        self.preparation_progress.connect(self._set_progress, Qt.ConnectionType.QueuedConnection)
        self.preparation_finished.connect(self._finish_progress, Qt.ConnectionType.QueuedConnection)
        language_page = QWizardPage()
        language_page.setTitle('Language')
        language_layout = QVBoxLayout(language_page)
        language_layout.addWidget(QLabel('Choose the application language. You can change it later in Settings.'))
        self.language = QComboBox()
        self.language.addItem('English', 'en')
        self.language.addItem('Spanish', 'es')
        self.language.setCurrentIndex(max(0, self.language.findData(initial_language)))
        self.language.currentIndexChanged.connect(self._language_selected)
        language_layout.addWidget(self.language)
        language_layout.addStretch()
        self.setPage(0, language_page)
        appearance_page = QWizardPage()
        appearance_page.setTitle('Appearance')
        appearance_layout = QVBoxLayout(appearance_page)
        appearance_layout.addWidget(QLabel('Choose how you want the interface to look.'))
        appearance_layout.addWidget(QLabel('Appearance only changes the interface colors; it does not affect cards or images.'))
        appearance_layout.addWidget(QLabel('Theme'))
        self.theme = QComboBox()
        self.theme.addItem('Dark theme', 'dark')
        self.theme.addItem('Light theme', 'light')
        appearance_layout.addWidget(self.theme)
        appearance_layout.addStretch()
        self.setPage(1, appearance_page)
        image_page = QWizardPage()
        image_page.setTitle('Scanner and images')
        image_layout = QVBoxLayout(image_page)
        image_layout.addWidget(QLabel('The data catalog includes every card even if you do not save its images.'))
        image_layout.addWidget(QLabel('The scanner compares local images with the card shown by the camera. More languages use more storage and time.'))
        self.download_all = QRadioButton('Download images for the selected languages now')
        self.download_all.setToolTip('Stores thumbnails locally so the scanner can compare them without downloading them again.')
        self.download_all_description = QLabel('Stores thumbnails locally so the scanner can compare them without downloading them again.')
        self.download_all_description.setWordWrap(True)
        self.download_demand = QRadioButton('Download images when I open each card')
        self.download_demand.setToolTip('Saves storage at first; cards not yet cached will need a connection when opened.')
        self.download_demand_description = QLabel('Saves storage at first; cards not yet cached will need a connection when opened.')
        self.download_demand_description.setWordWrap(True)
        self.download_ask = QRadioButton('Ask before a bulk download')
        self.download_ask.setToolTip('Does not download images during setup. You can review the size before starting a bulk download.')
        self.download_ask_description = QLabel('Does not download images during setup. You can review the size before starting a bulk download.')
        self.download_ask_description.setWordWrap(True)
        self.download_all.setChecked(True)
        for radio, description in ((self.download_all, self.download_all_description), (self.download_demand, self.download_demand_description), (self.download_ask, self.download_ask_description)):
            image_layout.addWidget(radio)
            image_layout.addWidget(description)
        image_layout.addWidget(QLabel('Languages included in image downloads:'))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        list_widget = QWidget()
        list_layout = QVBoxLayout(list_widget)
        self.image_languages = {}
        selected_languages = sorted(set(languages) or set(LANGUAGE_NAMES))
        for code in selected_languages:
            check = QCheckBox(f'{language_name(code, initial_language)} ({code.upper()})')
            check.setChecked(code == 'en')
            self.image_languages[code] = check
            list_layout.addWidget(check)
        list_layout.addStretch()
        scroll.setWidget(list_widget)
        image_layout.addWidget(scroll, 1)
        self.stabilize = QCheckBox('Stabilize camera recognition')
        self.stabilize.setChecked(True)
        self.stabilize.setToolTip('Stabilization combines frames to reduce errors when the camera moves. Confirmation may take slightly longer.')
        image_layout.addWidget(self.stabilize)
        image_layout.addWidget(QLabel('Combines consecutive frames to reduce motion errors; recognition may take slightly longer.'))
        image_layout.addStretch()
        self.setPage(2, image_page)
        self.preparation_page = PreparationPage(self)
        self.setPage(3, self.preparation_page)
        self.setStartId(0)
        self.setButtonText(QWizard.BackButton, 'Back')
        self.setButtonText(QWizard.NextButton, 'Siguiente')
        self.setButtonText(QWizard.FinishButton, 'Finalizar')
        self.button(QWizard.FinishButton).setEnabled(False)
        self._language_list = sorted(set(languages) or set(LANGUAGE_NAMES))
        self._current_language = initial_language
        self._language_selected()

    def _language_selected(self, *_args):
        language = self.language.currentData()
        if not language:
            return
        self._current_language = language
        set_language(language)
        self.language_changed.emit(language)
        translate_tree(self, language)
        self.setButtonText(QWizard.BackButton, tr('Back', language))
        self.setButtonText(QWizard.NextButton, tr('Next', language))
        self.setButtonText(QWizard.FinishButton, tr('Finish setup', language))
        for code, checkbox in self.image_languages.items():
            checkbox.setText(f'{language_name(code, language)} ({code.upper()})')
        self.preparation_page.status.setText(tr('Preparation will begin when you reach this step.', language))

    def options(self):
        if self.download_all.isChecked():
            mode = 'all'
        elif self.download_demand.isChecked():
            mode = 'on_demand'
        else:
            mode = 'ask'
        return {'language': self._current_language, 'image_mode': mode, 'image_languages': sorted((code for code, check in self.image_languages.items() if check.isChecked())), 'theme': self.theme.currentData() or 'dark', 'scanner_stabilize': self.stabilize.isChecked()}

    def begin_preparation(self):
        if self.preparation_started:
            return
        self.preparation_started = True
        options = self.options()
        if not options['image_languages']:
            options['image_languages'] = ['en'] if 'en' in self.image_languages else list(self.image_languages)[:1]
            for code, check in self.image_languages.items():
                check.setChecked(code in options['image_languages'])
        self.preparation_page.status.setText('Starting setup tasks…')
        self.preparation_requested.emit(options)

    def _set_progress(self, value, message):
        self.preparation_page.progress.setValue(max(0, min(100, value)))
        self.preparation_page.status.setText(message)

    def _finish_progress(self, result, error):
        self.preparation_complete = True
        self.preparation_page.progress.setValue(100)
        if error:
            self.preparation_page.status.setText(tr('Setup finished with warnings.', self._current_language))
            self.preparation_page.details.setText(str(error))
        else:
            warnings = result.get('warnings', []) if isinstance(result, dict) else []
            if warnings:
                self.preparation_page.status.setText(tr('Setup finished with warnings.', self._current_language))
                self.preparation_page.details.setText('\n'.join(warnings))
            else:
                self.preparation_page.status.setText(tr('Setup complete.', self._current_language))
                self.preparation_page.details.setText(tr('The catalog, images, and local index are ready.', self._current_language))
        self.preparation_page.completeChanged.emit()
        self.button(QWizard.FinishButton).setEnabled(True)

    def closeEvent(self, event: QCloseEvent):
        if self.preparation_started and (not self.preparation_complete):
            event.ignore()
            return
        super().closeEvent(event)
