"""Build a standalone Windows distribution and, when available, its installer."""
import os
import re
from pathlib import Path
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
CODE = ROOT.parent / 'code'
sys.path.insert(0, str(CODE))


def create_icon(path):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage, QPainter, QColor
    from graphics import plane
    app = QApplication.instance() or QApplication([])
    image = QImage(256, 256, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor('#287D88'))
    painter.drawRoundedRect(0, 0, 256, 256, 48, 48)
    plane(painter, 128, 118, 4, '#FFFFFF', 30)
    painter.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, 'PNG')
    png = bytes(data)
    path.write_bytes(struct.pack('<HHH', 0, 1, 1) + struct.pack('<BBBBHHII', 0, 0, 0, 0, 1, 32, len(png), 22) + png)


def main():
    os.chdir(ROOT)
    output = ROOT / 'artifacts'
    output.mkdir(exist_ok=True)
    icon = CODE / 'gatelab.ico'
    if not icon.exists(): create_icon(icon)
    version = re.search(r'#define AppVersion "([0-9.]+)"', (ROOT / 'installer.iss').read_text(encoding='utf-8')).group(1)
    distribution = output / 'release' / version
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed',
                    '--name', 'GateLab', '--icon', str(icon), '--add-data', str(CODE / 'theme.qss') + ';.',
                    '--add-data', str(CODE / '使用说明.txt') + ';.',
                    '--distpath', str(distribution), '--workpath', str(output / 'build'),
                    '--specpath', str(output), '--exclude-module', 'torch', '--exclude-module', 'numpy',
                    '--exclude-module', 'pandas', '--exclude-module', 'matplotlib',
                    '--exclude-module', 'tkinter', '--exclude-module', 'PySide6.QtQml',
                    '--exclude-module', 'PySide6.QtQuick', '--exclude-module', 'PySide6.QtNetwork',
                    '--hidden-import', 'openpyxl', str(CODE / 'main.py')], check=True)
    import model
    model.save_scene(distribution / 'GateLab' / '示例场景.gatesched', model.demo(), model.DEFAULT_OPTIONS, [])
    shutil.copy2(CODE / '使用说明.txt', distribution / 'GateLab' / '使用说明.txt')
    compiler = next((p for p in [ROOT / 'tools' / 'inno' / 'ISCC.exe',
                                Path('C:/Program Files/Inno Setup 7/ISCC.exe'),
                                Path('C:/Program Files (x86)/Inno Setup 6/ISCC.exe')]
                     if p.exists()), None)
    if compiler:
        subprocess.run([str(compiler), str(ROOT / 'installer.iss')], check=True)
    else:
        print('Standalone application built. Inno Setup not found; compile installer.iss to produce Setup.exe.')


if __name__ == '__main__': main()
