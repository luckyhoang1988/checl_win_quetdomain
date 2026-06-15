"""Trang Sửa lỗi Windows — chạy SFC/DISM/CHKDSK, log realtime, tổng kết PASS/WARN/FAIL."""
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core import elevation
from app.core.worker import Worker
from app.services import repair_service
from app.ui.pages.base import BasePage


class RepairPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_REPAIR.strip(), parent)
        self._worker: Worker | None = None
        is_admin = elevation.is_admin()

        buttons = QWidget()
        btn_layout = QHBoxLayout(buttons)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        self._run_btn = QPushButton(S.REPAIR_RUN_BTN)
        self._run_btn.clicked.connect(self._start_repair)
        btn_layout.addWidget(self._run_btn)
        self._restore_btn = QPushButton(S.REPAIR_RESTORE_BTN)
        self._restore_btn.clicked.connect(self._start_restore)
        self._restore_btn.setEnabled(False)  # bật khi DISM ScanHealth báo repairable
        btn_layout.addWidget(self._restore_btn)
        btn_layout.addStretch()
        self.add(buttons)

        self._status = QLabel("" if is_admin else S.REPAIR_NEED_ADMIN)
        self._status.setObjectName("muted" if is_admin else "adminWarn")
        self.add(self._status)
        if not is_admin:
            self._run_btn.setEnabled(False)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._summary = QTreeWidget()
        self._summary.setColumnCount(3)
        self._summary.setHeaderLabels([S.HEALTH_COL_ITEM, S.HEALTH_COL_STATUS, S.HEALTH_COL_DETAIL])
        self._summary.setRootIsDecorated(False)
        self._summary.setColumnWidth(0, 220)
        self._summary.setColumnWidth(1, 120)
        self._summary.setMaximumHeight(170)
        self.add(self._summary)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(5000)  # giới hạn để DISM không làm phình RAM
        self._layout.addWidget(self._log, 1)

    def _start_repair(self):
        self._launch(repair_service.run_repair)

    def _start_restore(self):
        self._launch(repair_service.run_dism_restore)

    def _launch(self, fn):
        self._run_btn.setEnabled(False)
        self._restore_btn.setEnabled(False)
        self._bar.setValue(0)
        self._summary.clear()
        self._log.clear()
        self._status.setText(S.REPAIR_RUNNING)

        self._worker = Worker(fn, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._log.appendPlainText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(lambda tb: self._status.setText(S.REPAIR_ERROR.format(error=tb)))
        self._worker.finished.connect(lambda: self._run_btn.setEnabled(elevation.is_admin()))
        self._worker.start()

    def _on_done(self, result: dict):
        repairable = False
        for step in result["steps"]:
            self._summary.addTopLevelItem(QTreeWidgetItem([
                step["label"],
                S.REPAIR_STATUS.get(step["status"], step["status"]),
                step["summary"],
            ]))
            if step["key"] == "dism_scan" and step["status"] == "WARNING":
                repairable = True
        self._restore_btn.setEnabled(repairable and elevation.is_admin())
        self._bar.setValue(100)
        self._status.setText(S.REPAIR_LOG_SAVED.format(path=result["log_path"]))
