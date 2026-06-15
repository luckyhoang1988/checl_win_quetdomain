"""Trang Mạng — chẩn đoán theo chuỗi + các nút sửa lỗi (có confirm)."""
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core.worker import Worker
from app.services import network_service
from app.ui.pages.base import BasePage

_STATUS_ICON = {"ok": "✅", "bad": "🔴", "skip": "⏭", "warn": "🟡", "info": "ℹ️"}


class NetworkPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_NETWORK.strip(), parent)
        self._worker: Worker | None = None

        buttons = QWidget()
        btn_layout = QHBoxLayout(buttons)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        self._diag_btn = QPushButton(S.NET_DIAG_BTN)
        self._diag_btn.clicked.connect(self._start_diag)
        btn_layout.addWidget(self._diag_btn)
        btn_layout.addStretch()

        self._fix_buttons: list[QPushButton] = []
        for label, fn, needs_reboot in [
            (S.NET_FIX_FLUSHDNS, network_service.fix_flushdns, False),
            (S.NET_FIX_RENEW, network_service.fix_release_renew, False),
            (S.NET_FIX_WINSOCK, network_service.fix_winsock_reset, True),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(
                lambda _, l=label, f=fn, r=needs_reboot: self._run_fix(l, f, r)
            )
            btn_layout.addWidget(btn)
            self._fix_buttons.append(btn)
        self.add(buttons)

        self._conclusion = QLabel("")
        self._conclusion.setWordWrap(True)
        self.add(self._conclusion)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(2)
        self._tree.setHeaderLabels([S.HEALTH_COL_ITEM, S.HEALTH_COL_DETAIL])
        self._tree.setRootIsDecorated(False)
        self._tree.setColumnWidth(0, 280)
        self.add(self._tree)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(2000)
        self._layout.addWidget(self._log, 1)

    def _set_busy(self, busy: bool):
        for btn in [self._diag_btn, *self._fix_buttons]:
            btn.setEnabled(not busy)

    def _start_diag(self):
        self._set_busy(True)
        self._bar.setValue(0)
        self._tree.clear()
        self._conclusion.setText(S.NET_DIAGNOSING)

        self._worker = Worker(network_service.diagnose, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._log.appendPlainText)
        self._worker.done.connect(self._on_diag_done)
        self._worker.error.connect(self._conclusion.setText)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_diag_done(self, result: dict):
        for step in result["steps"]:
            icon = _STATUS_ICON.get(step["status"], "")
            self._tree.addTopLevelItem(
                QTreeWidgetItem([f"{icon} {step['label']}", step["detail"]])
            )
        conclusion = result["conclusion"]
        if result.get("pfvn_note"):
            conclusion += "\n" + result["pfvn_note"]
        self._conclusion.setText(conclusion)

    def _run_fix(self, label: str, fn, needs_reboot: bool):
        template = S.NET_CONFIRM_REBOOT if needs_reboot else S.NET_CONFIRM
        answer = QMessageBox.question(
            self,
            S.NET_CONFIRM_TITLE,
            template.format(action=label),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._set_busy(True)
        self._conclusion.setText(f"{label}…")

        self._worker = Worker(fn, parent=self)
        self._worker.log.connect(self._log.appendPlainText)
        self._worker.done.connect(lambda res, l=label: self._on_fix_done(l, res))
        self._worker.error.connect(self._conclusion.setText)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_fix_done(self, label: str, result: tuple):
        rc, output = result
        self._log.appendPlainText(output)
        self._conclusion.setText(S.NET_DONE.format(action=label, rc=rc))
