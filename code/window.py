"""Single-window scheduling workbench and cancellable process lifecycle."""
import copy
import csv
import multiprocessing as mp
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSplitter, QFrame, QSlider, QComboBox, QScrollArea, QFileDialog,
    QMessageBox, QDialog, QTableWidget, QTableWidgetItem, QHeaderView, QMenu,
    QAbstractItemView, QTextBrowser)
import model
import solver
from editor import Editor
from graphics import Airport, Gantt


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('停机位调度实验台')
        screen = self.screen().availableGeometry()
        self.resize(min(1520, screen.width() - 40), min(960, screen.height() - 50))
        self.setMinimumSize(1100, 700)
        self.case = model.demo()
        self.path, self.result = None, None
        self.results, self.dirty = [], False
        self.process, self.connection = None, None
        self.loading, self.compare_job = False, False
        self.play_clock = 0.0
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        toolbar = QFrame()
        toolbar.setObjectName('toolbar')
        bar = QHBoxLayout(toolbar)
        bar.setContentsMargins(26, 10, 26, 10)
        name = QLabel('停机位调度实验台')
        name.setObjectName('appName')
        bar.addWidget(name)
        bar.addStretch()
        for text, callback, shortcut in [('新建', self.new_scene, 'Ctrl+N'), ('载入示例', self.load_demo, ''),
                                          ('打开', self.open_scene, 'Ctrl+O'), ('保存', self.save_scene, 'Ctrl+S')]:
            button = QPushButton(text)
            button.setProperty('quiet', True)
            button.clicked.connect(callback)
            bar.addWidget(button)
            if shortcut:
                action = QAction(self)
                action.setShortcut(QKeySequence(shortcut))
                action.triggered.connect(callback)
                self.addAction(action)
        bar.addSpacing(15)
        self.dynamic = QPushButton('动态')
        self.static = QPushButton('静态')
        for button in (self.static, self.dynamic):
            button.setCheckable(True)
            button.setProperty('mode', True)
            bar.addWidget(button)
        self.static.setChecked(True)
        self.dynamic.toggled.connect(self.mode_changed)
        self.static.clicked.connect(lambda: (self.dynamic.setChecked(False), self.static.setChecked(True)))
        layout.addWidget(toolbar)
        self.horizontal = QSplitter(Qt.Horizontal)
        self.editor = Editor()
        self.editor.setObjectName('editor')
        self.editor.setMinimumWidth(360)
        left = QFrame()
        left.setObjectName('sidebar')
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 16)
        left_layout.addWidget(self.editor, 1)
        self.solve_button = QPushButton('一键求解')
        self.solve_button.setObjectName('primary')
        self.solve_button.setMinimumHeight(50)
        self.solve_button.clicked.connect(lambda: self.stop_job() if self.process else self.start_solve())
        solve_row = QHBoxLayout()
        solve_row.setContentsMargins(22, 0, 22, 0)
        solve_row.addWidget(self.solve_button)
        left_layout.addLayout(solve_row)
        self.horizontal.addWidget(left)
        self.right = QWidget()
        right_layout = QVBoxLayout(self.right)
        right_layout.setContentsMargins(26, 0, 26, 8)
        right_layout.setSpacing(0)
        metrics = QHBoxLayout()
        metrics.setContentsMargins(0, 8, 0, 8)
        self.metric_labels, self.metric_values = [], []
        for index, title in enumerate(('乘客加权总时间', '航班靠桥率', '求解耗时', '解的状态')):
            if index:
                rule = QFrame()
                rule.setFrameShape(QFrame.VLine)
                rule.setObjectName('metricRule')
                metrics.addWidget(rule)
                metrics.addSpacing(16)
            column = QVBoxLayout()
            label, value = QLabel(title), QLabel('—')
            label.setObjectName('muted')
            value.setObjectName('metricStatus' if index == 3 else 'metricValue')
            column.addWidget(label)
            column.addWidget(value)
            metrics.addLayout(column, 1)
            self.metric_labels.append(label)
            self.metric_values.append(value)
        right_layout.addLayout(metrics)
        self.vertical = QSplitter(Qt.Vertical)
        airport_panel = QWidget()
        airport_layout = QVBoxLayout(airport_panel)
        airport_layout.setContentsMargins(0, 0, 0, 0)
        airport_layout.setSpacing(0)
        heading = QHBoxLayout()
        heading.addWidget(self.heading('机场运行示意'))
        heading.addStretch()
        airport_layout.addLayout(heading)
        self.airport = Airport()
        airport_scroll = QScrollArea()
        airport_scroll.setWidgetResizable(True)
        airport_scroll.setFrameShape(QFrame.NoFrame)
        airport_scroll.setWidget(self.airport)
        airport_layout.addWidget(airport_scroll, 1)
        self.vertical.addWidget(airport_panel)
        gantt_panel = QWidget()
        gantt_layout = QVBoxLayout(gantt_panel)
        gantt_layout.setContentsMargins(0, 0, 0, 0)
        gantt_layout.setSpacing(8)
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 9, 0, 9)
        self.play = QPushButton('播放')
        self.play.setFixedWidth(68)
        self.play.setCheckable(True)
        self.play.clicked.connect(self.toggle_play)
        controls.addWidget(self.play)
        self.prev = QPushButton('上一事件')
        self.next = QPushButton('下一事件')
        self.prev.clicked.connect(lambda: self.next_event(-1))
        self.next.clicked.connect(lambda: self.next_event(1))
        controls.addWidget(self.prev)
        controls.addWidget(self.next)
        self.clock = QLabel('08:00')
        self.clock.setObjectName('clock')
        self.clock.setMinimumWidth(72)
        controls.addWidget(self.clock)
        self.timeline = QSlider(Qt.Horizontal)
        self.timeline.valueChanged.connect(self.set_time)
        controls.addWidget(self.timeline, 1)
        self.speed = QComboBox()
        for speed in (1, 4, 12, 30): self.speed.addItem(f'{speed}×', speed)
        self.speed.setCurrentIndex(2)
        self.speed.setFixedWidth(84)
        controls.addWidget(self.speed)
        gantt_layout.addLayout(controls)
        self.event_label = QLabel('静态模式，按到达与离场事件回放')
        self.event_label.setObjectName('eventLabel')
        gantt_layout.addWidget(self.event_label)
        gantt_head = QHBoxLayout()
        gantt_head.addWidget(self.heading('机位占用甘特图'))
        gantt_head.addStretch()
        for label, factor in [('−', .8), ('＋', 1.25)]:
            button = QPushButton(label)
            button.setFixedSize(36, 34)
            button.setProperty('compact', True)
            button.clicked.connect(lambda checked=False, factor=factor: self.zoom_gantt(factor))
            gantt_head.addWidget(button)
        gantt_layout.addLayout(gantt_head)
        self.gantt = Gantt()
        self.gantt_scroll = QScrollArea()
        self.gantt_scroll.setFrameShape(QFrame.NoFrame)
        self.gantt_scroll.setWidgetResizable(True)
        self.gantt_scroll.setWidget(self.gantt)
        gantt_layout.addWidget(self.gantt_scroll, 1)
        self.vertical.addWidget(gantt_panel)
        self.vertical.setSizes([460, 320])
        right_layout.addWidget(self.vertical, 1)
        self.horizontal.addWidget(self.right)
        self.horizontal.setSizes([410, 1110])
        self.horizontal.setStretchFactor(1, 1)
        layout.addWidget(self.horizontal, 1)
        bottom = QFrame()
        bottom.setObjectName('statusbar')
        status = QHBoxLayout(bottom)
        status.setContentsMargins(24, 10, 24, 10)
        self.status = QLabel('已载入示例，可直接求解或编辑数据')
        self.status.setObjectName('muted')
        status.addWidget(self.status, 1)
        self.compare_button = QPushButton('算法比较')
        self.compare_button.clicked.connect(self.compare_dialog)
        self.export_button = QPushButton('导出结果')
        export_menu = QMenu(self)
        export_menu.addAction('分配明细 CSV', self.export_csv)
        export_menu.addAction('甘特图 PNG', self.export_gantt)
        export_menu.addAction('另存完整场景', lambda: self.save_scene(save_as=True))
        self.export_button.setMenu(export_menu)
        self.details_button = QPushButton('分配明细')
        self.details_button.clicked.connect(self.details_dialog)
        for button in (self.details_button, self.compare_button, self.export_button):
            button.setProperty('quiet', True)
            status.addWidget(button)
        help_button = QPushButton('使用说明')
        help_button.setProperty('quiet', True)
        help_button.clicked.connect(self.help_dialog)
        status.addWidget(help_button)
        layout.addWidget(bottom)
        self.editor.changed.connect(self.invalidate)
        self.airport.selected.connect(self.select_flight)
        self.gantt.selected.connect(self.select_flight)
        self.poller = QTimer(self)
        self.poller.setInterval(60)
        self.poller.timeout.connect(self.poll_job)
        self.player = QTimer(self)
        self.player.setInterval(100)
        self.player.timeout.connect(self.tick)
        self.load_case(self.case, model.DEFAULT_OPTIONS, [])

    def heading(self, title):
        label = QLabel(title)
        label.setObjectName('sectionTitle')
        label.setMinimumHeight(32)
        return label

    def options(self): return dict(self.editor.options(), dynamic=self.dynamic.isChecked())

    def mode_changed(self, enabled):
        self.static.setChecked(not enabled)
        self.editor.set_dynamic(enabled)
        self.metric_labels[0].setText('年龄加权总时间' if enabled else '乘客加权总时间')
        self.invalidate()

    def invalidate(self):
        if self.loading: return
        self.dirty = True
        self.results = []
        self.result = None
        self.pause()
        self.airport.active_id = self.gantt.active_id = None
        self.update_filename()
        self.refresh_result()
        self.status.setText('输入或参数已修改，请重新求解')

    def update_filename(self):
        title = (Path(self.path).stem if self.path else self.case['name']).replace('\u00b7', ' ')
        self.setWindowTitle(f'{title}{" *" if self.dirty else ""} — 停机位调度实验台')

    def load_case(self, case, options, results):
        self.loading = True
        self.pause()
        self.case = model.normalize(case)
        self.editor.fill(self.case)
        self.editor.set_options(options)
        self.dynamic.setChecked(options.get('dynamic', False))
        self.static.setChecked(not self.dynamic.isChecked())
        self.editor.set_dynamic(self.dynamic.isChecked())
        self.results = results
        self.result = next((r for r in reversed(results) if r.get('gate_ids')), None)
        start, end = model.bounds(self.case)
        self.timeline.setRange(max(0, int(start)), int(end))
        self.timeline.setValue(max(0, int(start)))
        self.airport.active_id = self.gantt.active_id = None
        self.refresh_result()
        self.loading, self.dirty = False, False
        self.update_filename()

    def confirm_discard(self):
        if self.process:
            QMessageBox.information(self, '求解正在运行', '请先停止求解，再切换场景。')
            return False
        if not self.dirty: return True
        choice = QMessageBox.question(self, '保存场景', '当前场景尚未保存，是否保存？',
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if choice == QMessageBox.Cancel: return False
        if choice == QMessageBox.Save: return self.save_scene()
        return True

    def new_scene(self):
        if not self.confirm_discard(): return
        case = model.demo()
        case.update(name='未命名场景', gates=case['gates'][:1], flights=case['flights'][:1])
        self.path = None
        self.load_case(case, model.DEFAULT_OPTIONS, [])
        self.dirty = True
        self.update_filename()
        self.status.setText('新场景，在左侧添加机位和航班')

    def load_demo(self):
        if not self.confirm_discard(): return
        self.path = None
        self.load_case(model.demo(), model.DEFAULT_OPTIONS, [])
        self.status.setText('已载入示例：14 个机位，56 架航班，11 个晚点事件')

    def open_scene(self):
        if not self.confirm_discard(): return
        path, _ = QFileDialog.getOpenFileName(self, '打开场景或实验案例', '', '场景 (*.gatesched *.json)')
        if not path: return
        try:
            case, options, results = model.load_scene(path)
            self.path = path
            self.load_case(case, options, results)
            self.status.setText('场景已打开')
        except Exception as error: self.error('打开未完成', error)

    def save_scene(self, checked=False, save_as=False):
        try:
            case = self.editor.read(self.case['name'])
            path = self.path if not save_as else None
            if not path or Path(path).suffix.lower() != '.gatesched':
                path, _ = QFileDialog.getSaveFileName(self, '保存完整场景', f'{case["name"]}.gatesched', '调度场景 (*.gatesched)')
            if not path: return False
            model.save_scene(path, case, self.options(), self.results)
            self.case, self.path, self.dirty = case, path, False
            self.update_filename()
            self.status.setText('场景已保存，输入、参数与结果均已保留')
            return True
        except Exception as error:
            self.error('保存未完成', error)
            return False

    def start_solve(self, compare=False):
        if self.process: return
        try:
            case = self.editor.read(self.case['name'])
            options = self.options()
            self.pause()
            self.case = case
            start, end = model.bounds(case)
            self.timeline.setRange(max(0, int(start)), int(end))
            self.results, self.result = [], None
            self.refresh_result()
            self.timeline.setValue(max(0, int(start)))
            self.compare_job = compare
            parent, child = mp.get_context('spawn').Pipe(duplex=False)
            self.connection = parent
            self.process = mp.get_context('spawn').Process(target=solver.worker, args=(child, case, options, compare), daemon=True)
            self.process.start()
            child.close()
            self.started = time.monotonic()
            self.editor.setEnabled(False)
            self.dynamic.setEnabled(False)
            self.static.setEnabled(False)
            self.compare_button.setEnabled(False)
            self.solve_button.setText('停止求解')
            self.status.setText('正在求解，可以随时停止')
            self.poller.start()
        except Exception as error:
            self.finish_job()
            self.error('求解未启动', error)

    def poll_job(self):
        try:
            while self.connection and self.connection.poll():
                kind, payload = self.connection.recv()
                if kind == 'result':
                    self.results.append(payload)
                    self.dirty = True
                    self.update_filename()
                    if payload['gate_ids']:
                        self.result = payload
                        self.refresh_result()
                    self.status.setText(f'已完成 {len(self.results)} / {4 if self.compare_job else 1} 个算法')
                elif kind == 'error':
                    self.finish_job()
                    self.error('求解未完成', payload)
                    return
                elif kind == 'done':
                    self.finish_job()
                    if self.result:
                        self.status.setText('求解完成，全部航班已分配，未发现冲突')
                    else:
                        status = self.results[-1]['status'] if self.results else 'not_found'
                        self.metric_values[3].setText(solver.STATUSES[status])
                        self.status.setText('求解结束，' + solver.STATUSES[status])
                    return
            if self.process and not self.process.is_alive():
                self.finish_job()
                self.status.setText('求解进程已退出，未收到完整结果')
            elif self.process:
                elapsed = time.monotonic() - self.started
                self.status.setText(f'正在{"比较算法" if self.compare_job else "求解"}，{elapsed:.1f} 秒，已完成 {len(self.results)} 项')
        except (EOFError, OSError) as error:
            self.finish_job()
            self.status.setText(f'求解进程连接已关闭：{error}')

    def finish_job(self):
        self.poller.stop()
        if self.process:
            self.process.join(.3)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(2)
            self.process.close()
        if self.connection: self.connection.close()
        self.process, self.connection = None, None
        self.editor.setEnabled(True)
        self.dynamic.setEnabled(True)
        self.static.setEnabled(True)
        self.compare_button.setEnabled(True)
        self.solve_button.setText('一键求解')

    def stop_job(self):
        self.finish_job()
        self.status.setText('已停止求解，已完成的算法结果保留')

    def refresh_result(self):
        self.airport.set_data(self.case, self.result)
        self.gantt.set_data(self.case, self.result)
        has_result = self.result is not None
        for widget in (self.play, self.prev, self.next, self.timeline, self.details_button): widget.setEnabled(has_result)
        if not has_result:
            for value in self.metric_values: value.setText('—')
            self.event_label.setText('求解后可播放航班到达、停靠与离场过程')
            return
        r = self.result
        self.metric_labels[0].setText('年龄加权总时间' if r['dynamic'] else '乘客加权总时间')
        self.metric_values[0].setText(f'{r["total_cost"]:,.0f}')
        self.metric_values[0].setToolTip('单位：人分钟；动态模式按固定年龄系数加权')
        gates = {g['gate_id']: g for g in self.case['gates']}
        bridge = [i for i, gid in enumerate(r['gate_ids']) if gates[gid]['kind'] == 'bridge']
        self.metric_values[1].setText(f'{len(bridge) / len(r["gate_ids"]):.1%}')
        people = sum(f['passengers'] for f in self.case['flights'])
        ratio = sum(self.case['flights'][i]['passengers'] for i in bridge) / people
        self.metric_values[1].setToolTip(f'按最终方案统计；乘客靠桥率 {ratio:.1%}')
        self.metric_values[2].setText(f'{r["elapsed"]:.2f} 秒')
        self.metric_values[3].setText(solver.STATUSES[r['status']])
        self.metric_values[3].setToolTip('动态方案仅说明各时点可行，不作全程最优声明。' if r['dynamic'] else '状态由算法结束原因决定。')
        self.set_time(self.timeline.value())

    def set_time(self, minute):
        self.play_clock = float(minute)
        self.clock.setText(model.format_time(minute))
        self.airport.set_time(minute)
        self.gantt.minute = minute
        self.gantt.update()
        if self.result:
            events = [e for e in self.result['events'] if e['time'] <= minute]
            if events:
                event = events[-1]
                self.event_label.setText(f'{model.format_time(event["time"])}  {"、".join(event["affected"])} 晚点揭示    调整 {event["changes"]} 架航班')
            else:
                self.event_label.setText('动态模式，晚点在计划到达时揭示，已到达航班保持原机位' if self.result['dynamic'] else '静态模式，回放当前分配方案')

    def toggle_play(self, checked):
        if checked:
            if self.timeline.value() >= self.timeline.maximum(): self.timeline.setValue(self.timeline.minimum())
            self.play.setText('暂停')
            self.last_tick = time.monotonic()
            self.player.start()
        else: self.pause()

    def pause(self):
        if hasattr(self, 'player'): self.player.stop()
        if hasattr(self, 'play'):
            self.play.setChecked(False)
            self.play.setText('播放')

    def tick(self):
        now = time.monotonic()
        value = self.play_clock + (now - self.last_tick) * self.speed.currentData()
        self.last_tick = now
        self.timeline.setValue(min(self.timeline.maximum(), int(value)))
        self.play_clock = value
        self.airport.set_time(value)
        self.gantt.minute = value
        self.gantt.update()
        if value >= self.timeline.maximum(): self.pause()

    def next_event(self, direction=1):
        self.pause()
        if not self.result: return
        times = {self.timeline.minimum(), self.timeline.maximum()}
        for snapshot in self.result['snapshots']:
            for f in snapshot['case']['flights']: times.update((f['arrival'], f['departure']))
        times.update(e['time'] for e in self.result['events'])
        current = self.timeline.value()
        candidates = [t for t in times if t > current] if direction > 0 else [t for t in times if t < current]
        if candidates: self.timeline.setValue(min(candidates) if direction > 0 else max(candidates))

    def select_flight(self, fid):
        self.airport.active_id = self.gantt.active_id = fid
        snapshot = self.airport.snapshot
        if snapshot:
            i = next(i for i, f in enumerate(snapshot['case']['flights']) if f['flight_id'] == fid)
            f = snapshot['case']['flights'][i]
            self.status.setText(f'{fid}    {snapshot["gate_ids"][i]}    {model.format_time(f["arrival"])}–{model.format_time(f["departure"])}    {f["passengers"]} 人')
        self.airport.update()
        self.gantt.update()

    def zoom_gantt(self, factor):
        self.gantt.zoom = min(5, max(1, self.gantt.zoom * factor))
        self.gantt.resize_chart()

    def select_result(self, index):
        result = self.results[index]
        if not result['gate_ids']:
            self.status.setText(solver.STATUSES[result['status']])
            return
        self.pause()
        self.result = result
        self.refresh_result()
        self.status.setText(f'当前方案：{solver.ALGORITHMS[result["algorithm"]]}，{solver.STATUSES[result["status"]]}')

    def result_table(self, headers, rows):
        table = QTableWidget(rows, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.horizontalHeader().setFixedHeight(46)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(48)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setFocusPolicy(Qt.NoFocus)
        table.setWordWrap(False)
        return table

    def compare_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('算法比较')
        dialog.resize(980, 400)
        dialog.setMinimumWidth(820)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        table = self.result_table(['算法', '版本', '目标值', '较贪心改善', '耗时', '状态'], len(self.results))
        table.setToolTip('点击结果行，在主窗口查看对应方案。')
        baseline = next((r['total_cost'] for r in self.results if r['algorithm'] == 'greedy' and r['total_cost']), None)
        table.setRowCount(len(self.results))
        for i, r in enumerate(self.results):
            cost = r['total_cost']
            cells = [solver.ALGORITHMS[r['algorithm']], '改进版' if r['version'] == 2 else '原始版',
                     f'{cost:,.1f}' if cost is not None else '—',
                     f'{(baseline - cost) / baseline:.1%}' if baseline and cost is not None else '—',
                     f'{r["elapsed"]:.3f} 秒', solver.STATUSES[r['status']]]
            for c, value in enumerate(cells):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter if c == 0 else Qt.AlignCenter)
                table.setItem(i, c, item)
        table.cellClicked.connect(lambda row, column: self.select_result(row))
        layout.addWidget(table, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        run = QPushButton('运行四类算法')
        run.setObjectName('primary')
        run.clicked.connect(lambda: (dialog.accept(), self.start_solve(compare=True)))
        actions.addWidget(run)
        layout.addLayout(actions)
        dialog.exec()

    def assignment_rows(self):
        if not self.result: raise ValueError('请先求解，得到可行方案后再导出')
        case = self.result['final_case']
        gates = {g['gate_id']: g for g in case['gates']}
        return [[f['flight_id'], gid, '大' if f['size'] == 'large' else '小', model.format_time(f['arrival']),
                 model.format_time(f['departure']), f['passengers'], gates[gid]['deplane_minutes'],
                 model.contribution(f, gates[gid], self.result['dynamic'])]
                for f, gid in zip(case['flights'], self.result['gate_ids'])]

    def details_dialog(self):
        if not self.result: return
        dialog = QDialog(self)
        dialog.setWindowTitle('分配明细')
        dialog.resize(1100, 640)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        rows = self.assignment_rows()
        table = self.result_table(['航班', '机位', '机型', '到达', '离开', '人数', '下机时间', '目标贡献'], len(rows))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                display = f'{value:,.1f}'.rstrip('0').rstrip('.') if c == 7 else str(value)
                item = QTableWidgetItem(display)
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter if c == 0 else Qt.AlignCenter)
                table.setItem(r, c, item)
        layout.addWidget(table)
        dialog.exec()

    def export_csv(self):
        try:
            rows = self.assignment_rows()
            path, _ = QFileDialog.getSaveFileName(self, '导出最终分配', '分配结果.csv', 'CSV (*.csv)')
            if not path: return
            with open(path, 'w', newline='', encoding='utf-8-sig') as stream:
                writer = csv.writer(stream)
                writer.writerow(['航班', '机位', '机型', '到达', '离开', '人数', '下机时间/分钟', '目标贡献/人分钟'])
                writer.writerows(rows)
            self.status.setText('分配明细已导出')
        except Exception as error: self.error('导出未完成', error)

    def export_gantt(self):
        if not self.result:
            self.error('尚无结果', '请先求解')
            return
        path, _ = QFileDialog.getSaveFileName(self, '导出当前时点的完整甘特图', '机位甘特图.png', 'PNG (*.png)')
        if path:
            if self.gantt.grab().save(path): self.status.setText('当前时点的完整甘特图已导出')
            else: self.error('导出未完成', '无法写入图片，请检查保存位置')

    def help_dialog(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('使用说明')
        dialog.resize(740, 640)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        asset_root = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
        browser.setPlainText((asset_root / '使用说明.txt').read_text(encoding='utf-8'))
        layout.addWidget(browser)
        dialog.exec()

    def error(self, title, error):
        self.status.setText(str(error))
        QMessageBox.warning(self, title, str(error))

    def closeEvent(self, event):
        if self.process:
            answer = QMessageBox.question(self, '结束求解', '求解仍在运行，停止并关闭？', QMessageBox.Yes | QMessageBox.No)
            if answer != QMessageBox.Yes: event.ignore(); return
            self.stop_job()
        if not self.confirm_discard(): event.ignore(); return
        self.pause()
        event.accept()
