"""Live Teensy 4.0 scope. Requires numpy, pyqtgraph, PySide6 and pyserial.
Run with Python 3.9+ or double-click on Windows. The Teensy needs the
accompanying ReadFourChannels.ino sketch. Close any other serial monitor.
"""
import csv
import os
import re
import binascii
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from collections import deque

os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
import numpy as np
import pyqtgraph as pg
import serial
from serial.tools import list_ports

TARGET_SERIAL = os.environ.get("FORCESCOPE_SERIAL", "")
# FS1 and F mode preserves the fractional zero measured over 1000 samples.
N_PER_MILLICOUNT = (3300.0 / 4095) * (0.1 / 1.25) / 1000
FINGERS = ("Thumb", "Index", "Middle")
COLORS = ("#0065cf", "#008069", "#bb4a20")
WINDOWS = (0.1, 0.5, 1, 2, 5, 10, 20)
MASK = (1 << 32) - 1


class Recorder:
    """Write all frames from the serial thread, independently of screen updates."""
    def __init__(self):
        self.lock = threading.Lock()
        self.file = None
        self.status = ""
        self.count = 0

    def start(self, path):
        with self.lock:
            handle = open(path, "x", newline="", encoding="utf-8")
            try:
                self.writer = csv.writer(handle)
                self.writer.writerow(("timestamp_utc","time_s","frame","thumb_N","index_N","middle_N"))
                handle.flush()
            except Exception:
                handle.close()
                raise
            self.name = Path(path).name
            self.count = self.lost = 0
            self.status = "Waiting for samples"
            self.file = handle

    def append(self, batch):
        with self.lock:
            if self.file is None:
                return
            try:
                if self.count == 0:
                    self.first = batch[0][0]
                    self.anchor = time.time_ns() // 1000 - (batch[-1][0] - self.first)
                    self.next_flush = time.monotonic() + 1
                for t,n,a,b,c in batch:
                    us = t - self.first
                    sec, sub = divmod(self.anchor + us, 1000000)
                    stamp = datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
                    self.writer.writerow((f"{stamp}.{sub:06d}Z", f"{us/1e6:.6f}", n,
                                          *(f"{v*N_PER_MILLICOUNT:.6f}" for v in (a,b,c))))
                    if self.count:
                        self.lost += ((n-self.previous) & MASK) - 1
                    self.previous = n
                    self.count += 1
                if time.monotonic() >= self.next_flush:
                    self.file.flush()
                    self.next_flush = time.monotonic() + 1
                self.status = f"Recording   ·   {us/1e6:.1f} s   ·   {self.count:,} rows   ·   {self.lost} missed   ·   {self.name}"
            except OSError as err:
                self._finish(f"Write failed ({err})")

    def _finish(self, reason):
        if self.file is not None:
            try:
                self.file.close()
            except OSError as err:
                reason = f"Save failed ({err})"
            self.file = None
            self.status = f"{reason}   ·   {self.count:,} rows   ·   {self.lost} missed   ·   {self.name}"

    def finish(self, reason="Saved"):
        with self.lock:
            self._finish(reason)


class Reader(threading.Thread):
    """Keep reading independently of window repaints and file dialogs."""
    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.recorder = Recorder()
        self.zero_request = threading.Event()
        self.zero_status = ""
        self.zero_time = 0.0
        self.lock = threading.Lock()
        self.pending = deque(maxlen=24000)
        self.message = "Looking for the Teensy…"
        self.port = ""
        self.session = 0
        self.received = self.missing = self.invalid = 0
        self.last = 0.0
        self.rate = 0.0

    def run(self):
        while not self.stop.is_set():
            try:
                options = [p for p in list_ports.comports()
                           if (p.vid, p.pid) == (0x16C0, 0x0483)
                           and (not TARGET_SERIAL or p.serial_number == TARGET_SERIAL)]
                if len(options) != 1:
                    self.message = "Waiting for the Teensy 4.0 USB connection"
                    if len(options) > 1:
                        self.message = "Multiple boards. Set FORCESCOPE_SERIAL to select one."
                else:
                    self.port = options[0].device
                    self.message = f"Connecting to {self.port}…"
                    with serial.Serial(self.port, 115200, timeout=0.08, write_timeout=0.25) as dev:
                        try:
                            self.receive(dev)
                        finally:
                            self.recorder.finish("Stream stopped")
                            if dev.is_open:
                                dev.write(b"N")  # Restore three-column force CSV.
            except (OSError, serial.SerialException):
                self.message = f"{self.port} unavailable. Close other serial monitors. Retrying…"
            self.stop.wait(1)

    def receive(self, dev):
        time.sleep(0.06)
        dev.reset_input_buffer()
        legacy = os.environ.get("FORCESCOPE_LEGACY") == "1"
        dev.write(b"F" if legacy else b"R")
        prev_id = prev_us = None
        elapsed = 0
        carry = b""
        start = time.monotonic()
        self.zero_request.clear()
        self.zero_status = ""
        deadline = 0
        with self.lock:
            self.pending.clear()
            self.session += 1
            self.received = self.missing = self.invalid = 0
            self.last = self.rate = 0.0
        while not self.stop.is_set():
            if self.zero_request.is_set():
                self.zero_request.clear()
                dev.write(b"Z")
                deadline = time.monotonic() + 3
            chunk = dev.read(max(256, min(8192, dev.in_waiting)))
            now = time.monotonic()
            if deadline and now > deadline:
                self.zero_status = "Zero not confirmed. Check firmware."
                deadline = 0
            rows = (carry + chunk).split(b"\n")
            carry = rows.pop()
            if len(carry) > 64:
                carry = b"!" + carry[-63:]
            batch = []
            for row in rows:
                if legacy:
                    row = row.rstrip(b"\r")
                else:
                    start_at = row.rfind(b"$")
                    body, _, check = row[start_at+1:].partition(b"*")
                    if start_at != 0 and prev_id is not None:
                        self.invalid += 1
                    if start_at < 0:
                        continue
                    if not body.startswith(b"FS1,") or check != b"%04X" % binascii.crc_hqx(body, 65535):
                        self.invalid += 1
                        continue
                    row = body[4:]
                if row == b"ZEROED":
                    if batch:
                        self.recorder.append(batch)
                    self.recorder.finish("Zero changed")
                    with self.lock:
                        self.received += len(batch)
                        batch.clear()
                        self.pending.clear()
                        self.session += 1
                    deadline = 0
                    self.zero_time = now
                    self.zero_status = "Zeroed"
                    continue
                try:
                    if not re.fullmatch(rb"\d{1,10},\d{1,10},-?\d{1,7},-?\d{1,7},-?\d{1,7}", row):
                        raise ValueError()
                    number, us, a, b, c = map(int, row.split(b","))
                    if not (0 <= number <= MASK and 0 <= us <= MASK
                            and max(abs(a), abs(b), abs(c)) <= 8190000):
                        raise ValueError()
                except ValueError:
                    if prev_id is not None:
                        self.invalid += 1
                    continue
                if prev_id is not None:
                    gap = (number - prev_id) & MASK
                    dt = (us - prev_us) & MASK
                    if not gap or not dt or gap >= 2**31 or dt >= 2**31:
                        self.invalid += 1
                        continue
                    if dt > 10000000 or gap > 10000:
                        self.message = "Reconnecting after a timing change…"
                        return
                    self.missing += gap - 1
                    elapsed += dt
                batch.append((elapsed, number, a, b, c))
                prev_id, prev_us = number, us
            if batch:
                self.recorder.append(batch)
                with self.lock:
                    self.pending.extend(batch)
                    self.received += len(batch)
                    self.last = now
                    self.rate = (self.received - 1) * 1e6 / elapsed if elapsed else 0
                self.message = ""
            if now - max(start, self.last) > 2.5:
                self.message = "No samples. Check USB and firmware version (R or legacy F)."
                return


class Scope(W.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Finger forces  |  Teensy 4.0")
        self.setMinimumSize(780, 530)
        screen = W.QApplication.primaryScreen().availableGeometry()
        self.resize(min(1170, int(screen.width()*.91)), min(785, int(screen.height()*.91)))
        self.setStyleSheet("""
          QWidget {background:#f4f7fb; color:#152b44; font:14px 'Segoe UI';}
          QLabel#head {font-size:24px; font-weight:700; letter-spacing:-0.6px;}
          QLabel#sub {color:#50637a; font-size:13px;}
          QLabel#label {font-weight:600; color:#4b6178; font-size:13px;}
          QFrame#card {background:white; border:1px solid #dce5ef; border-radius:9px;}
          QFrame#card QLabel {background:transparent;}
          QPushButton,QComboBox {background:white; border:1px solid #c9d6e5;
             border-radius:6px; padding:6px 12px; font-weight:600;}
          QPushButton:hover,QComboBox:hover {background:#e8f1ff; border-color:#9bbde2;}
          QPushButton:disabled {color:#8699ad;}
          QPushButton#freeze {background:#143c67; color:white; border:1px solid #143c67;}
          QPushButton#freeze:hover {background:#195088;}
          QPushButton#freeze:checked {background:#08775e; border-color:#08775e;}
          QComboBox QAbstractItemView {background:white; selection-background-color:#dae9fb;
             selection-color:#123455; padding:5px;}
        """)
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(23, 16, 23, 12)
        layout.setSpacing(10)
        title = W.QHBoxLayout()
        head = W.QLabel("Finger forces")
        head.setObjectName("head")
        title.addWidget(head)
        title.addStretch()
        self.state = W.QLabel("Connecting")
        title.addWidget(self.state)
        self.info = W.QLabel()
        self.info.setObjectName("label")
        title.addSpacing(9)
        title.addWidget(self.info)
        layout.addLayout(title)
        tools = W.QHBoxLayout()
        self.span = W.QComboBox()
        self.span.addItems([f"{s:g} s" for s in WINDOWS])
        self.span.setCurrentIndex(WINDOWS.index(5))
        self.scale = W.QComboBox()
        self.scale.addItems(["Per finger", "Shared"])
        for caption, widget in (("Window", self.span), ("Scale", self.scale)):
            item = W.QLabel(caption)
            item.setObjectName("label")
            tools.addWidget(item)
            tools.addWidget(widget)
            tools.addSpacing(8)
            widget.currentIndexChanged.connect(self.reset_scale)
        tools.addStretch()
        self.zero = W.QPushButton("Zero all fingers")
        self.zero.setEnabled(False)
        self.zero.setToolTip("Unload all fingers, then click and keep them unloaded for one second.")
        self.zero.setStyleSheet("QPushButton:enabled {background:#00745b;color:white; border-color:#00745b;}")
        self.zero.clicked.connect(self.start_zero)
        tools.addWidget(self.zero)
        self.save = W.QPushButton("Save window as CSV")
        self.save.clicked.connect(self.export)
        self.save.setEnabled(False)
        tools.addWidget(self.save)
        self.pause = W.QPushButton("Freeze")
        self.pause.setObjectName("freeze")
        self.pause.setCheckable(True)
        self.pause.setMinimumWidth(94)
        self.pause.setToolTip("Freeze the display while acquisition continues (Space)")
        self.pause.setShortcut(G.QKeySequence("Space"))
        self.pause.toggled.connect(self.freeze)
        tools.addWidget(self.pause)
        layout.addLayout(tools)
        recording = W.QHBoxLayout()
        self.record = W.QPushButton("Start recording")
        self.record.setEnabled(False)
        self.record.setMinimumWidth(155)
        self.record.setStyleSheet("QPushButton:enabled {background:#ae263d;color:white;border-color:#ae263d;}")
        self.record.clicked.connect(self.toggle_record)
        recording.addWidget(self.record)
        self.record_info = W.QLabel("Continuous CSV   ·   1,000 Hz   ·   UTC and elapsed time")
        self.record_info.setObjectName("label")
        self.record_info.setMinimumWidth(10)
        recording.addWidget(self.record_info, 1)
        layout.addLayout(recording)
        self.plots, self.traces, self.values = [], [], []
        for i, color in enumerate(COLORS):
            card = W.QFrame()
            card.setObjectName("card")
            line = W.QHBoxLayout(card)
            line.setContentsMargins(15, 8, 11, 8)
            left = W.QVBoxLayout()
            left.setSpacing(3)
            name = W.QLabel(FINGERS[i])
            name.setStyleSheet(f"font-size:17px;font-weight:700;color:{color}")
            value = W.QLabel("—")
            value.setFixedWidth(150)
            value.setStyleSheet("font: bold 20px 'Consolas'; color:#172f49")
            channel = W.QLabel(f"ANA{i+1}   ·   A{3-i} − A0")
            channel.setObjectName("sub")
            left.addStretch()
            left.addWidget(name)
            left.addWidget(value)
            left.addWidget(channel)
            left.addStretch()
            line.addLayout(left)
            self.values.append(value)
            graph = pg.PlotWidget(background="white")
            graph.setMinimumHeight(78)
            graph.setMenuEnabled(False)
            graph.hideButtons()
            graph.setMouseEnabled(x=False, y=False)
            graph.disableAutoRange()
            graph.setXRange(-5, 0, padding=0)
            graph.setYRange(-2, 2, padding=0)
            graph.showGrid(x=True, y=True, alpha=0.23)
            for orient in ("left", "bottom"):
                axis = graph.getAxis(orient)
                axis.enableAutoSIPrefix(False)
                axis.setPen("#b1c2d6")
                axis.setTextPen("#50657d")
                axis.setStyle(tickLength=-3, tickFont=G.QFont("Segoe UI", 9))
            graph.getAxis("left").setWidth(57)
            graph.getAxis("bottom").setStyle(showValues=(i == 2))
            graph.getAxis("bottom").setHeight(24 if i == 2 else 4)
            graph.getPlotItem().layout.setContentsMargins(0, 4, 14, 3)
            graph.addItem(pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen("#afbdd0", width=1)))
            curve = graph.plot(pen=pg.mkPen(color, width=1), connect="finite")
            self.plots.append(graph)
            self.traces.append(curve)
            line.addWidget(graph, 1)
            layout.addWidget(card, 1)
        footer = W.QHBoxLayout()
        note = self.note = W.QLabel()
        note.setObjectName("sub")
        footer.addWidget(note)
        footer.addStretch()
        legend = W.QLabel("Time relative to the newest sample (s)")
        legend.setObjectName("sub")
        footer.addWidget(legend)
        layout.addLayout(footer)
        self.data = np.empty((0,5), dtype=np.int64)
        self.visible = self.data
        self.frozen = None
        self.session = -1
        self.reset_scale()
        self.reader = Reader()
        self.reader.start()
        self.timer = C.QTimer(self)
        self.timer.setTimerType(C.Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.update_view)
        self.timer.start(33)

    def toggle_record(self):
        recorder = self.reader.recorder
        if recorder.file is not None:
            recorder.finish()
        else:
            name = "FingerForces_" + time.strftime("%Y%m%d_%H%M%S") + ".csv"
            path, _ = W.QFileDialog.getSaveFileName(self, "Start recording to a new CSV",
                str(Path.home() / "Documents" / name), "CSV files (*.csv)",
                options=W.QFileDialog.Option.DontConfirmOverwrite)
            if not path:
                return
            if not path.lower().endswith(".csv"):
                path += ".csv"
            try:
                if self.reader.message or time.monotonic() - self.reader.last > 0.65:
                    raise OSError("The live connection was lost. Reconnect and try again.")
                recorder.start(path)
            except FileExistsError:
                W.QMessageBox.warning(self, "File already exists", "Choose a new file name to keep the existing recording.")
            except OSError as err:
                W.QMessageBox.warning(self, "Recording could not start", str(err))
        self.update_view()

    def start_zero(self):
        self.zero.setEnabled(False)
        self.reader.zero_status = "Zeroing"
        self.reader.zero_request.set()
        self.update_view()

    def reset_scale(self, *_):
        self.ranges = [None] * 3
        self.redraw = True

    def freeze(self, checked):
        self.frozen = self.data.copy() if checked else None
        self.pause.setText("Resume" if checked else "Freeze")
        self.reset_scale()

    def update_view(self):
        r = self.reader
        with r.lock:
            new = list(r.pending)
            r.pending.clear()
            session = r.session
        if self.session != session:
            self.session = session
            self.data = np.empty((0,5), dtype=np.int64)
            self.reset_scale()
        if new:
            self.data = np.concatenate((self.data, np.asarray(new,dtype=np.int64)))[-21000:]
        live = bool(r.last and time.monotonic() - r.last < 0.65 and not r.message)
        busy = r.zero_status == "Zeroing" and live
        recording = r.recorder.file is not None
        self.record.setEnabled(recording or (live and not busy))
        self.record.setText("Stop recording" if recording else "Start recording")
        if r.recorder.status:
            self.record_info.setText(r.recorder.status)
        self.zero.setEnabled(live and not busy and not recording and self.frozen is None)
        self.pause.setEnabled(not busy)
        self.zero.setText("Zeroing…" if busy else "Zero all fingers")
        if busy:
            self.note.setText("Zeroing all three fingers. Keep them unloaded…")
        elif r.zero_status == "Zeroed" and time.monotonic() - r.zero_time < 3:
            self.note.setText("All three fingers zeroed. You can apply force now.")
        elif r.zero_status.startswith("Zero not"):
            self.note.setText(r.zero_status)
        else:
            self.note.setText("Force (N)   ·   A0 reference   ·   Moving median (5)")
        if live:
            tag, color = ("Frozen", "#925319") if self.frozen is not None else ("Live", "#00745b")
            protocol = "Legacy F (no CRC)" if os.environ.get("FORCESCOPE_LEGACY") == "1" else "FS1 · CRC-16"
            status = f"{protocol}   /   {r.port}     {r.rate:,.0f} Hz per finger     {r.missing:,} missed"
            if r.invalid:
                status += f"   {r.invalid} invalid"
        else:
            tag, color = "Waiting", "#99621a"
            status = r.message or "No recent samples"
        if self.state.text() != tag:
            self.state.setText(tag)
            self.state.setStyleSheet(f"font-weight:700; color:{color};")
        self.info.setText(status)
        if not self.redraw and (not new or self.frozen is not None):
            return
        self.redraw = False
        source = self.data if self.frozen is None else self.frozen
        self.save.setEnabled(bool(source.size) and not recording)
        if not source.size:
            self.visible = source
            for i in range(3):
                self.traces[i].clear()
                self.values[i].setText("—")
            return
        window = WINDOWS[self.span.currentIndex()]
        start = source[-1,0] - int(window*1e6)
        self.visible = source[np.searchsorted(source[:,0], start):]
        x = (self.visible[:,0] - source[-1,0]) * 1e-6
        y = self.visible[:,2:5] * N_PER_MILLICOUNT
        lo, hi = y.min(axis=0), y.max(axis=0)
        if self.scale.currentIndex() == 1:
            lo[:] = lo.min()
            hi[:] = hi.max()
        # Break traces at lost frames instead of interpolating across missing data.
        gaps = np.flatnonzero(np.diff(self.visible[:,0]) > 1500) + 1
        if len(gaps):
            x = np.insert(x, gaps, x[gaps])
            y = np.insert(y, gaps, np.nan, axis=0)
        for i in range(3):
            value = y[-1,i]
            self.values[i].setText(f"{value:.2f} N")
            # Expand immediately on a new peak. Hysteresis keeps scales steady at rest.
            center = 0.5 * (hi[i] + lo[i])
            radius = max(1.0, 0.65 * (hi[i]-lo[i]))
            prior = self.ranges[i]
            if (prior is None or lo[i] < prior[0] or hi[i] > prior[1]
                    or radius * 3.5 < prior[1] - prior[0]):
                step = 10 ** np.floor(np.log10(radius / 2))
                center = round(center / step) * step
                radius = np.ceil((radius + abs(center - 0.5*(hi[i]+lo[i]))) / step) * step
                self.ranges[i] = (center-radius, center+radius)
                self.plots[i].setYRange(*self.ranges[i], padding=0)
                self.plots[i].setXRange(-window, 0, padding=0)
            self.traces[i].setData(x, y[:,i], connect="finite")

    def export(self):
        sample = self.visible.copy()
        if not sample.size:
            return
        path, _ = W.QFileDialog.getSaveFileName(
            self, "Save visible samples", "FingerForces_" + time.strftime("%Y%m%d_%H%M%S") + ".csv",
            "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as file:
                out = csv.writer(file)
                out.writerow(("time_s", "frame", "thumb_N", "index_N", "middle_N"))
                for t,n,a,b,c in sample:
                    out.writerow((f"{(t-sample[0,0])/1e6:.6f}", n,
                                  *(f"{v*N_PER_MILLICOUNT:.6f}" for v in (a,b,c))))
        except OSError as err:
            W.QMessageBox.warning(self, "Could not save samples", str(err))

    def closeEvent(self, event):
        self.timer.stop()
        self.reader.stop.set()
        self.reader.join(1)
        self.reader.recorder.finish()
        event.accept()


if __name__ == "__main__":
    app = W.QApplication(sys.argv)
    window = Scope()
    window.show()
    sys.exit(app.exec())
