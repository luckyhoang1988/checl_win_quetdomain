"""Trang Dọn rác — quy trình bắt buộc: Quét → xem & tick chọn → xác nhận → Dọn."""
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core.worker import Worker
from app.services import cleaner_service
from app.ui import fmt
from app.ui.pages.base import BasePage


class CleanerPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_CLEANER.strip(), parent)
        self._worker: Worker | None = None

        hint = QLabel(S.CLEAN_HINT)
        hint.setObjectName("muted")
        self.add(hint)

        buttons = QWidget()
        btn_layout = QHBoxLayout(buttons)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        self._scan_btn = QPushButton(S.CLEAN_SCAN_BTN)
        self._scan_btn.clicked.connect(self._start_scan)
        btn_layout.addWidget(self._scan_btn)
        self._clean_btn = QPushButton(S.CLEAN_CLEAN_BTN)
        self._clean_btn.setEnabled(False)
        self._clean_btn.clicked.connect(self._start_clean)
        btn_layout.addWidget(self._clean_btn)
        btn_layout.addStretch()
        self.add(buttons)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._status = QLabel("")
        self._status.setObjectName("muted")
        self.add(self._status)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(
            [S.CLEAN_COL_ITEM, S.CLEAN_COL_SIZE, S.CLEAN_COL_FILES, S.CLEAN_COL_NOTE]
        )
        self._tree.setRootIsDecorated(False)
        self._tree.setColumnWidth(0, 320)
        self._tree.setColumnWidth(1, 110)
        self._tree.setColumnWidth(2, 90)
        self._layout.addWidget(self._tree, 1)

    # ---- Quét ----
    def _start_scan(self):
        self._set_busy(True, S.CLEAN_SCANNING)
        self._tree.clear()
        self._worker = Worker(cleaner_service.scan, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._status.setText)
        self._worker.done.connect(self._on_scanned)
        self._worker.error.connect(lambda tb: self._status.setText(tb))
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_scanned(self, items: list[dict]):
        self._status.setText("")
        for item in items:
            row = QTreeWidgetItem([
                item["label"],
                fmt.human_bytes(item["bytes"]) if item["available"] else "—",
                f"{item['files']:,}" if item["available"] else "—",
                item["note"],
            ])
            row.setData(0, Qt.ItemDataRole.UserRole, item["key"])
            if item["available"]:
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                checked = item["default_checked"] and item["bytes"] > 0
                row.setCheckState(
                    0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                )
                row.setData(1, Qt.ItemDataRole.UserRole, item["bytes"])
            else:
                row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self._tree.addTopLevelItem(row)
        self._clean_btn.setEnabled(True)

    # ---- Dọn ----
    def _checked_items(self) -> list[tuple[str, int]]:
        out = []
        for i in range(self._tree.topLevelItemCount()):
            row = self._tree.topLevelItem(i)
            if row.checkState(0) == Qt.CheckState.Checked:
                out.append((
                    row.data(0, Qt.ItemDataRole.UserRole),
                    row.data(1, Qt.ItemDataRole.UserRole) or 0,
                ))
        return out

    def _start_clean(self):
        selected = self._checked_items()
        if not selected:
            self._status.setText(S.CLEAN_NOTHING)
            return
        total = sum(size for _, size in selected)
        answer = QMessageBox.question(
            self,
            S.CLEAN_CONFIRM_TITLE,
            S.CLEAN_CONFIRM.format(size=fmt.human_bytes(total), count=len(selected)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        keys = [key for key, _ in selected]
        self._set_busy(True, S.CLEAN_CLEANING)
        self._worker = Worker(cleaner_service.clean, keys, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._status.setText)
        self._worker.done.connect(self._on_cleaned)
        self._worker.error.connect(lambda tb: self._status.setText(S.CLEAN_ERROR.format(error=tb)))
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_cleaned(self, result: dict):
        self._status.setText(
            S.CLEAN_DONE.format(
                size=fmt.human_bytes(result["freed_bytes"]),
                skipped=result["skipped_files"],
            )
        )
        # Quét lại để bảng phản ánh trạng thái sau dọn. Defer để chạy SAU 'finished'
        # (set_busy False) — tránh nút enable sai 1 nhịp (done emit trước finished).
        QTimer.singleShot(0, self._start_scan)

    def _set_busy(self, busy: bool, text: str = ""):
        self._scan_btn.setEnabled(not busy)
        self._clean_btn.setEnabled(not busy and self._tree.topLevelItemCount() > 0)
        if busy:
            self._bar.setValue(0)
            self._status.setText(text)
