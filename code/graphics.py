"""Qt painter views: shared flight selection and deterministic timeline rendering."""
import math
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QPainterPath
from PySide6.QtWidgets import QWidget, QToolTip
import model

INK, MUTED, TEAL, GRID = '#283640', '#7B8790', '#287D88', '#E5EAED'


def text(painter, rect, value, color=INK, size=10, bold=False, align=Qt.AlignCenter):
    painter.setPen(QColor(color))
    painter.setFont(QFont('Microsoft YaHei UI', max(10, size + 1), QFont.DemiBold if bold else QFont.Normal))
    painter.drawText(QRectF(rect), align, value)


def plane(painter, x, y, scale=1, color=TEAL, rotation=0):
    painter.save()
    painter.translate(x, y)
    painter.rotate(rotation)
    painter.scale(scale, scale)
    shape = QPainterPath()
    shape.moveTo(0, -22)
    shape.cubicTo(4, -20, 4, -11, 4, -5)
    shape.lineTo(20, 6)
    shape.lineTo(20, 10)
    shape.lineTo(4, 4)
    shape.lineTo(3, 17)
    shape.lineTo(10, 21)
    shape.lineTo(10, 24)
    shape.lineTo(0, 21)
    shape.lineTo(-10, 24)
    shape.lineTo(-10, 21)
    shape.lineTo(-3, 17)
    shape.lineTo(-4, 4)
    shape.lineTo(-20, 10)
    shape.lineTo(-20, 6)
    shape.lineTo(-4, -5)
    shape.cubicTo(-4, -11, -4, -20, 0, -22)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawPath(shape)
    painter.restore()


class Airport(QWidget):
    selected = Signal(str)
    def __init__(self):
        super().__init__()
        self.case, self.result, self.snapshot = None, None, None
        self.minute, self.active_id = 0, None
        self.hitboxes = []
        self.setMinimumHeight(235)
        self.setMouseTracking(True)

    def set_data(self, case, result):
        self.case, self.result = case, result
        self.set_time(self.minute)

    def set_time(self, minute):
        self.minute = minute
        self.snapshot = model.snapshot_at(self.result, minute) if self.result and self.result['snapshots'] else None
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor('#FFFFFF'))
        self.hitboxes = []
        if not self.case: return
        case = self.snapshot['case'] if self.snapshot else self.case
        gates = case['gates']
        width, height = self.width(), self.height()
        p.setPen(QPen(QColor('#E2E8EB'), 1))
        p.setBrush(QColor('#EDF2F5'))
        p.drawRoundedRect(QRectF(24, 18, width - 48, 40), 6, 6)
        text(p, QRectF(40, 18, width - 80, 40), '航站楼', '#607686', 11)
        # Each group wraps to retain legibility for larger imported scenes.
        bridge = [g for g in gates if g['kind'] == 'bridge']
        remote = [g for g in gates if g['kind'] == 'remote']
        slots = max(3, int((width - 48) / 112))
        rows_b = max(1, math.ceil(len(bridge) / slots))
        rows_r = max(1, math.ceil(len(remote) / slots))
        spacing = max(126, (height - 94) / (rows_b + rows_r))
        self.setMinimumHeight(max(260, int((rows_b + rows_r) * 126 + 94)))
        positions = {}
        for group, start_row in ((bridge, 0), (remote, rows_b)):
            for index, gate in enumerate(group):
                row, column = divmod(index, slots)
                n = min(slots, len(group) - row * slots)
                x = 30 + (width - 60) * (column + .5) / max(1, n)
                y = 94 + (row + start_row) * spacing
                positions[gate['gate_id']] = (x, y)
        if bridge and remote:
            y = 94 + (rows_b - 1) * spacing + 76 + (spacing - 98) / 2
            pen = QPen(QColor('#CCD8DD'), 1, Qt.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(30, y), QPointF(width - 30, y))
        assignments = self.snapshot['gate_ids'] if self.snapshot else []
        occupied = {}
        for i, f in enumerate(case['flights']):
            if assignments and f['arrival'] <= self.minute < f['departure']: occupied[assignments[i]] = f
        for gate in gates:
            x, y = positions[gate['gate_id']]
            flight = occupied.get(gate['gate_id'])
            selected = flight and flight['flight_id'] == self.active_id
            rect = QRectF(x - 47, y - 22, 94, 98)
            p.setPen(QPen(QColor(TEAL if selected else '#D0DCE1'), 1.6 if selected else 1))
            p.setBrush(QColor('#E7F1F2' if flight else '#F3F6F7'))
            p.drawRoundedRect(rect, 7, 7)
            if gate['kind'] == 'bridge':
                p.setPen(QPen(QColor('#C5D3D9'), 3))
                p.drawLine(QPointF(x + 25, y - 22), QPointF(x + 25, y - 34))
            if flight:
                fraction = min(1, (self.minute - flight['arrival']) / 4)
                p.save()
                p.setClipRect(QRectF(x - 46, y - 21, 92, 48))
                plane(p, x, y + (1 - fraction) * 10, .74, TEAL if selected else '#456A7B')
                p.restore()
                if flight.get('delay', 0) and self.result and self.result['dynamic']:
                    p.setBrush(QColor('#B87B35'))
                    p.setPen(Qt.NoPen)
                    p.drawEllipse(QPointF(x + 29, y - 9), 3, 3)
                self.hitboxes.append((rect, flight['flight_id']))
            else: text(p, QRectF(x - 32, y - 5, 64, 22), '空闲', '#ABB6BC', 9)
            text(p, QRectF(x - 45, y + 30, 90, 21), gate['gate_id'], '#526774', 10, True)
            if flight: text(p, QRectF(x - 45, y + 53, 90, 21), flight['flight_id'], INK, 9)
        active = len(occupied)
        text(p, QRectF(20, height - 24, width - 40, 20), f'占用 {active} / {len(gates)}    路径与移动仅作示意', MUTED, 8, align=Qt.AlignRight)

    def mousePressEvent(self, event):
        for rect, fid in self.hitboxes:
            if rect.contains(event.position()): self.selected.emit(fid); return


class Gantt(QWidget):
    selected = Signal(str)
    def __init__(self):
        super().__init__()
        self.case, self.result, self.active_id = None, None, None
        self.minute, self.zoom = 0, 1.0
        self.hitboxes = []
        self.setMouseTracking(True)

    def set_data(self, case, result):
        self.case, self.result = case, result
        self.resize_chart()

    def resize_chart(self):
        if self.case:
            self.setMinimumSize(int(820 * self.zoom), 58 + len(self.case['gates']) * 46)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor('white'))
        self.hitboxes = []
        if not self.case: return
        start, end = model.bounds(self.case)
        span = max(60, end - start)
        left, top, row_h = 84, 44, 46
        chart_w = self.width() - left - 24
        x_at = lambda t: left + (t - start) / span * chart_w
        step = 30 if chart_w / span > 1 else 60
        for minute in range(int(start // step * step), int(end + step), step):
            x = x_at(minute)
            if x < left or x > self.width() - 12: continue
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(x, top), QPointF(x, self.height()))
            text(p, QRectF(x - 30, 5, 60, 24), model.format_time(minute), MUTED, 8)
        gate_y = {}
        for r, g in enumerate(self.case['gates']):
            y = top + r * row_h
            gate_y[g['gate_id']] = y
            if r % 2 == 0: p.fillRect(QRectF(left, y, chart_w, row_h), QColor('#F8FAFB'))
            text(p, QRectF(9, y, 61, row_h), g['gate_id'], '#536875', 9, True)
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(left, y + row_h), QPointF(self.width() - 20, y + row_h))
        snapshot = model.snapshot_at(self.result, self.minute) if self.result and self.result['snapshots'] else None
        if snapshot:
            for index, (f, gid) in enumerate(zip(snapshot['case']['flights'], snapshot['gate_ids'])):
                if f['arrival'] >= self.minute: continue
                y = gate_y[gid] + 8
                visible_end = min(f['departure'], self.minute)
                bar_width = x_at(visible_end) - x_at(f['arrival'])
                rect = QRectF(x_at(f['arrival']), y, bar_width, 30)
                selected = f['flight_id'] == self.active_id
                p.setBrush(QColor(TEAL if selected else '#7294A4'))
                delayed = self.result['dynamic'] and f.get('delay', 0) and f['arrival'] != self.case['flights'][index]['arrival']
                p.save()
                p.setClipRect(QRectF(x_at(f['arrival']), y - 2, bar_width, 34))
                p.setPen(QPen(QColor('#B87B35' if delayed else TEAL if selected else '#7294A4'), 2 if delayed or selected else 0))
                p.drawRoundedRect(rect, 3, 3)
                if rect.width() > 62: text(p, rect, f['flight_id'], 'white', 8)
                p.restore()
                self.hitboxes.append((rect, f, gid))
        else:
            text(p, QRectF(left, top + 12, chart_w, max(45, self.height() - top - 24)),
                 '求解后显示航班占用区间', MUTED, 10)
        if start <= self.minute <= end:
            x = x_at(self.minute)
            p.setPen(QPen(QColor(TEAL), 1.3))
            p.drawLine(QPointF(x, top - 6), QPointF(x, self.height()))

    def mousePressEvent(self, event):
        for rect, f, _ in self.hitboxes:
            if rect.contains(event.position()): self.selected.emit(f['flight_id']); return

    def mouseMoveEvent(self, event):
        for rect, f, gid in self.hitboxes:
            if rect.contains(event.position()):
                QToolTip.showText(event.globalPosition().toPoint(), f"{f['flight_id']}  →  {gid}\n{model.format_time(f['arrival'])} — {model.format_time(f['departure'])}\n{f['passengers']} 位乘客", self)
                return
        QToolTip.hideText()
