import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMenu, QWizard

from i18n import set_language, translate_tree
from setup_wizard import FirstRunWizard


class SetupWizardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_first_run_defaults_to_english_and_selected_images(self):
        set_language("en")
        wizard = FirstRunWizard(["en", "es", "ja"])
        try:
            self.assertEqual(wizard.options()["language"], "en")
            self.assertEqual(wizard.options()["image_languages"], ["en"])
            self.assertEqual(wizard.page(0).title(), "Language")
            self.assertEqual(wizard.button(QWizard.NextButton).text(), "Next")
            self.assertFalse(wizard.windowFlags() & Qt.WindowType.WindowCloseButtonHint)
            wizard.language.setCurrentIndex(wizard.language.findData("es"))
            self.assertEqual(wizard.page(0).title(), "Idioma")
            self.assertEqual(wizard.button(QWizard.NextButton).text(), "Siguiente")
            self.assertEqual(wizard.options()["language"], "es")
        finally:
            wizard.close()
            set_language("en")

    def test_dynamic_context_menu_is_translated(self):
        set_language("es")
        menu = QMenu()
        menu.addAction("View card full size")
        menu.addAction("Add to a deck…")
        translate_tree(menu)
        self.assertEqual([action.text() for action in menu.actions()],
                         ["Ver carta ampliada", "Añadir a un mazo…"])
        set_language("en")
        translate_tree(menu)
        self.assertEqual([action.text() for action in menu.actions()],
                         ["View card full size", "Add to a deck…"])


if __name__ == "__main__":
    unittest.main()
