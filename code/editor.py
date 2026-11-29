"""Compact editable scenario panel."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QPushButton, QFormLayout, QComboBox,
    QDoubleSpinBox, QSpinBox, QGroupBox, QAbstractItemView, QFileDialog, QMessageBox)
import model
import solver


class Editor(QWidget):
    changed = Signal()
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 24, 22, 16)
        layout.setSpacing(16)
        title = QLabel('数据与参数')
        title.setObjectName('sectionTitle')
        layout.addWidget(title)
        self.tabs = QTabWidget()
        self.gates = self.table(['编号', '类型', '大小', '下机/分'])
        self.gates.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.flights = self.table(['航班', '机型', '到达', '离开', '人数', '儿童', '老年', '晚点/分'])
        self.tabs.addTab(self.gates, '机位资源')
        self.tabs.addTab(self.flights, '航班计划')
        layout.addWidget(self.tabs, 1)
        row = QHBoxLayout()
        for text, callback in [('＋ 新增', self.add_row), ('删除', self.remove_rows), ('导入', self.import_rows), ('模板', self.template)]:
            button = QPushButton(text)
            button.setProperty('quiet', True)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        self.summary = QLabel()
        self.summary.setObjectName('muted')
        layout.addWidget(self.summary)
        line = QWidget()
        line.setFixedHeight(1)
        line.setObjectName('rule')
        layout.addWidget(line)
        form = QFormLayout()
        form.setVerticalSpacing(14)
        self.algorithm = QComboBox()
        for key, name in solver.ALGORITHMS.items(): self.algorithm.addItem(name, key)
        self.algorithm.setCurrentIndex(2)
        self.version = QComboBox()
        self.version.addItem('原始版', 1)
        self.version.addItem('改进版', 2)
        self.version.setCurrentIndex(1)
        self.budget = QDoubleSpinBox()
        self.budget.setRange(0, 120)
        self.budget.setValue(2)
        self.budget.setSingleStep(.5)
        self.budget.setSuffix(' 秒 / 次')
        form.addRow('算法', self.algorithm)
        form.addRow('版本', self.version)
        form.addRow('时间预算', self.budget)
        layout.addLayout(form)
        self.advanced_toggle = QPushButton('高级参数  ›')
        self.advanced_toggle.setProperty('quiet', True)
        self.advanced_toggle.setCheckable(True)
        layout.addWidget(self.advanced_toggle)
        self.advanced = QWidget()
        advanced_form = QFormLayout(self.advanced)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        self.seed = QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setValue(20261129)
        self.strategy = QComboBox()
        for key, value in solver.STRATEGIES.items(): self.strategy.addItem(value, key)
        advanced_form.addRow('随机种子', self.seed)
        advanced_form.addRow('初始策略', self.strategy)
        layout.addWidget(self.advanced)
        self.advanced.hide()
        self.advanced_toggle.toggled.connect(self.advanced.setVisible)
        for table in (self.gates, self.flights): table.itemChanged.connect(self.on_change)
        for combo in (self.algorithm, self.version, self.strategy): combo.currentIndexChanged.connect(self.changed)
        for spin in (self.budget, self.seed): spin.valueChanged.connect(self.changed)

    def table(self, headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(44)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        table.setShowGrid(False)
        for i in range(len(headers)): table.setColumnWidth(i, 94 if i else 112)
        return table

    def fill(self, case):
        translations = {'bridge': '靠桥', 'remote': '远端', 'large': '大', 'small': '小'}
        for table, rows, fields in ((self.gates, case['gates'], model.GATE_FIELDS),
                                    (self.flights, case['flights'], model.FLIGHT_FIELDS)):
            table.blockSignals(True)
            table.setRowCount(len(rows))
            for r, data in enumerate(rows):
                for c, field in enumerate(fields):
                    value = data.get(field, 0)
                    value = model.format_time(value) if field in ('arrival', 'departure') else translations.get(value, str(value))
                    item = QTableWidgetItem(value)
                    if c: item.setTextAlignment(Qt.AlignCenter)
                    table.setItem(r, c, item)
            table.blockSignals(False)
        self.update_summary()

    def options(self):
        return dict(algorithm=self.algorithm.currentData(), version=self.version.currentData(),
                    seconds=self.budget.value(), seed=self.seed.value(), strategy=self.strategy.currentData())

    def set_options(self, options):
        for widget, key in ((self.algorithm, 'algorithm'), (self.version, 'version'), (self.strategy, 'strategy')):
            index = widget.findData(options.get(key, model.DEFAULT_OPTIONS[key]))
            widget.setCurrentIndex(max(0, index))
        self.budget.setValue(options.get('seconds', 2))
        self.seed.setValue(options.get('seed', 20261129))

    def read(self, name):
        output = {'name': name, 'gates': [], 'flights': []}
        translations = {'靠桥': 'bridge', '远端': 'remote', '大': 'large', '小': 'small'}
        for table, key, fields in ((self.gates, 'gates', model.GATE_FIELDS), (self.flights, 'flights', model.FLIGHT_FIELDS)):
            for r in range(table.rowCount()):
                item = {}
                for c, field in enumerate(fields):
                    cell = table.item(r, c)
                    value = cell.text().strip() if cell else ''
                    try:
                        if field in ('arrival', 'departure'): value = model.parse_time(value)
                        elif field in ('passengers', 'children', 'elderly', 'delay', 'deplane_minutes'): value = int(value or 0)
                        else: value = translations.get(value, value)
                    except ValueError:
                        self.tabs.setCurrentWidget(table)
                        table.setCurrentCell(r, c)
                        raise ValueError(f'{"机位" if key == "gates" else "航班"}表第 {r + 1} 行，“{table.horizontalHeaderItem(c).text()}”格式无效')
                    item[field] = value
                output[key].append(item)
        output = model.normalize(output)
        model.validate(output)
        return output

    def set_dynamic(self, enabled):
        for column in (5, 6, 7): self.flights.setColumnHidden(column, not enabled)

    def update_summary(self):
        self.summary.setText(f'{self.gates.rowCount()} 个机位    {self.flights.rowCount()} 架航班')

    def on_change(self):
        self.update_summary()
        self.changed.emit()

    def add_row(self):
        table = self.tabs.currentWidget()
        n = table.rowCount() + 1
        existing = {table.item(r, 0).text() for r in range(table.rowCount()) if table.item(r, 0)}
        prefix, digits = ('G', 2) if table is self.gates else ('F', 3)
        while f'{prefix}{n:0{digits}d}' in existing: n += 1
        values = [f'G{n:02d}', '远端', '大', '28'] if table is self.gates else [f'F{n:03d}', '小', '08:00', '09:00', '100', '0', '0', '0']
        table.blockSignals(True)
        row = table.rowCount()
        table.insertRow(row)
        for c, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignCenter if c else Qt.AlignLeft | Qt.AlignVCenter)
            table.setItem(row, c, item)
        table.blockSignals(False)
        table.scrollToBottom()
        self.on_change()

    def remove_rows(self):
        table = self.tabs.currentWidget()
        for row in sorted({index.row() for index in table.selectedIndexes()}, reverse=True): table.removeRow(row)
        self.on_change()

    def import_rows(self):
        key = 'gates' if self.tabs.currentWidget() is self.gates else 'flights'
        path, _ = QFileDialog.getOpenFileName(self, '导入机位表' if key == 'gates' else '导入航班表', '', '表格 (*.csv *.xlsx)')
        if not path: return
        try:
            rows = model.import_table(path, key)
            # Other table may contain a draft: preserve its visible contents.
            table = self.tabs.currentWidget()
            fields = model.GATE_FIELDS if key == 'gates' else model.FLIGHT_FIELDS
            translations = {'bridge': '靠桥', 'remote': '远端', 'large': '大', 'small': '小'}
            table.blockSignals(True)
            table.setRowCount(len(rows))
            for r, row in enumerate(rows):
                for c, field in enumerate(fields):
                    value = row.get(field, 0)
                    value = model.format_time(value) if field in ('arrival', 'departure') else translations.get(value, str(value))
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(Qt.AlignCenter if c else Qt.AlignLeft | Qt.AlignVCenter)
                    table.setItem(r, c, item)
            table.blockSignals(False)
            self.on_change()
        except Exception as error: QMessageBox.warning(self, '导入未完成', str(error))

    def template(self):
        key = 'gates' if self.tabs.currentWidget() is self.gates else 'flights'
        path, _ = QFileDialog.getSaveFileName(self, '保存模板', f'{key}.xlsx', 'Excel (*.xlsx);;CSV (*.csv)')
        if path:
            try: model.write_template(path, key)
            except Exception as error: QMessageBox.warning(self, '模板未保存', str(error))
