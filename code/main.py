"""Windows desktop entry point. multiprocessing freeze support must run first."""
import multiprocessing
import sys
from pathlib import Path


def configure_app(app):
    from PySide6.QtGui import QFont, QFontDatabase
    # Windows' offscreen platform has no automatic font enumeration.
    if not QFontDatabase.families():
        for filename in ('msyh.ttc', 'msyhbd.ttc', 'segoeui.ttf', 'consola.ttf'):
            path = Path('C:/Windows/Fonts') / filename
            if path.exists(): QFontDatabase.addApplicationFont(str(path))
    app.setFont(QFont('Microsoft YaHei UI', 9))
    asset_root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
    app.setStyleSheet((asset_root / 'theme.qss').read_text(encoding='utf-8'))


def main():
    from PySide6.QtGui import QFont, QIcon, QPixmap, QPainter, QColor
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    from window import MainWindow
    from graphics import plane
    app = QApplication(sys.argv)
    app.setApplicationName('停机位调度实验台')
    app.setOrganizationName('GateLab')
    configure_app(app)
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor('#287D88'))
    painter.drawRoundedRect(0, 0, 64, 64, 13, 13)
    plane(painter, 32, 30, 1, '#FFFFFF', 30)
    painter.end()
    app.setWindowIcon(QIcon(pixmap))
    window = MainWindow()
    if len(sys.argv) > 1 and Path(sys.argv[1]).is_file():
        import model
        try:
            case, options, results = model.load_scene(sys.argv[1])
            window.path = sys.argv[1]
            window.load_case(case, options, results)
        except Exception as error: QMessageBox.warning(window, '场景无法打开', str(error))
    window.show()
    return app.exec()


if __name__ == '__main__':
    multiprocessing.freeze_support()
    sys.exit(main())
