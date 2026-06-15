"""Trang Sức khỏe — quét CPU/RAM/Disk/SMART, chấm điểm 🟢🟡🔴, so với lần quét trước."""
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core import db
from app.core.worker import Worker
from app.services import health_service
from app.ui.pages.base import BasePage


class HealthPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_HEALTH.strip(), parent)
        self._worker: Worker | None = None

        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        self._btn = QPushButton(S.HEALTH_SCAN_BTN)
        self._btn.clicked.connect(self._start_scan)
        top_layout.addWidget(self._btn)
        self._overall = QLabel("")
        self._overall.setObjectName("pageTitle")
        top_layout.addWidget(self._overall)
        top_layout.addStretch()
        self.add(top)

        self._last = QLabel(self._last_scan_text())
        self._last.setObjectName("muted")
        self.add(self._last)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._step = QLabel("")
        self._step.setObjectName("muted")
        self.add(self._step)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(3)
        self._tree.setHeaderLabels([S.HEALTH_COL_ITEM, S.HEALTH_COL_STATUS, S.HEALTH_COL_DETAIL])
        self._tree.setRootIsDecorated(False)
        self._tree.setAlternatingRowColors(False)
        self._tree.setColumnWidth(0, 260)
        self._tree.setColumnWidth(1, 130)
        self._layout.addWidget(self._tree, 1)

    def _last_scan_text(self) -> str:
        last = db.last_health()
        if not last:
            return S.HEALTH_NO_HISTORY
        return S.HEALTH_LAST_SCAN.format(
            ts=last["ts"].replace("T", " "),
            status=S.HEALTH_OVERALL.get(last["status"], last["status"]),
        )

    def _start_scan(self):
        self._btn.setEnabled(False)
        self._btn.setText(S.HEALTH_SCANNING)
        self._bar.setValue(0)
        self._overall.setText("")
        self._tree.clear()
        # Đọc "lần trước" TRƯỚC khi quét, vì quét xong sẽ ghi đè bản ghi mới nhất
        self._last.setText(self._last_scan_text())

        self._worker = Worker(health_service.run_check, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._step.setText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_finished(self):
        self._btn.setEnabled(True)
        self._btn.setText(S.HEALTH_SCAN_BTN)

    def _on_done(self, result: dict):
        self._overall.setText(S.HEALTH_OVERALL.get(result["overall"], result["overall"]))
        for item in result["items"]:
            row = QTreeWidgetItem([
                item["label"],
                S.HEALTH_STATUS.get(item["status"], item["status"]),
                item["detail"],
            ])
            self._tree.addTopLevelItem(row)
        self._step.setText("")

    def _on_error(self, tb: str):
        self._step.setText(S.HEALTH_ERROR.format(error=tb))
