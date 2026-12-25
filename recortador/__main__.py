"""Punto de entrada: ``python -m recortador [video]``."""

import sys

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtWidgets import QApplication

from .ui import theme
from .ui.window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Recortador")
    app.setStyle("Fusion")
    app.setPalette(theme.palette())
    app.setStyleSheet(theme.STYLE)
    translator = QTranslator(app)
    if translator.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.open_video(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
