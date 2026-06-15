"""Trang Chẩn đoán sâu — Event Log 7 ngày + BSOD + thiết bị lỗi, chấm điểm 🟢🟡🔴.

Sau khi quét xong, mỗi hạng mục WARNING/CRITICAL có nút 🔧 Fix riêng.
Fix chạy trên Worker (nền), log append vào vùng log phía dưới.
"""
from PyQt6.QtCore import Qt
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
from app.core import db, elevation
from app.core.worker import Worker
from app.services import diag_fix_service, diagnostics_service
from app.ui.pages.base import BasePage

# Trạng thái cần hiện nút Fix
_FIXABLE_STATUSES = {"warning", "critical"}


class DiagnosticsPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_DIAGNOSTICS.strip(), parent)
        self._worker: Worker | None = None
        self._fix_worker: Worker | None = None
        self._fix_buttons: list[QPushButton] = []  # giữ ref để disable/enable

        # ── Hàng nút trên cùng ──────────────────────────────────────────────
        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        self._btn = QPushButton(S.DIAG_SCAN_BTN)
        self._btn.clicked.connect(self._start_scan)
        top_layout.addWidget(self._btn)
        self._overall = QLabel("")
        self._overall.setObjectName("pageTitle")
        top_layout.addWidget(self._overall)
        top_layout.addStretch()
        self.add(top)

        # ── Gợi ý & lần quét trước ──────────────────────────────────────────
        hint = QLabel(S.DIAG_HINT)
        hint.setObjectName("muted")
        self.add(hint)

        self._last = QLabel(self._last_scan_text())
        self._last.setObjectName("muted")
        self.add(self._last)

        # ── Thanh tiến trình + bước hiện tại ────────────────────────────────
        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._step = QLabel("")
        self._step.setObjectName("muted")
        self.add(self._step)

        # ── Bảng kết quả (4 cột: Hạng mục | Trạng thái | Chi tiết | Fix) ───
        self._tree = QTreeWidget()
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels([
            S.HEALTH_COL_ITEM,
            S.HEALTH_COL_STATUS,
            S.HEALTH_COL_DETAIL,
            "Hành động",
        ])
        self._tree.setRootIsDecorated(False)
        self._tree.setColumnWidth(0, 230)
        self._tree.setColumnWidth(1, 110)
        self._tree.setColumnWidth(2, 480)
        self._tree.setColumnWidth(3, 100)
        self._layout.addWidget(self._tree, 2)

        # ── Log chi tiết ─────────────────────────────────────────────────────
        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(3000)
        self._layout.addWidget(self._log, 1)

    # ── Helpers ─────────────────────────────────────────────────────────────

    def _last_scan_text(self) -> str:
        last = db.last_diag()
        if not last:
            return S.HEALTH_NO_HISTORY
        return S.HEALTH_LAST_SCAN.format(
            ts=last["ts"].replace("T", " "),
            status=S.HEALTH_OVERALL.get(last["status"], last["status"]),
        )

    def _append_log(self, line: str) -> None:
        self._log.appendPlainText(line)

    # ── Quét chẩn đoán ──────────────────────────────────────────────────────

    def _start_scan(self):
        self._btn.setEnabled(False)
        self._btn.setText(S.DIAG_SCANNING)
        self._bar.setValue(0)
        self._overall.setText("")
        self._tree.clear()
        self._log.clear()
        self._fix_buttons.clear()
        self._last.setText(self._last_scan_text())

        self._worker = Worker(diagnostics_service.run_check, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._step.setText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_finished(self):
        self._btn.setEnabled(True)
        self._btn.setText(S.DIAG_SCAN_BTN)

    def _on_done(self, result: dict):
        self._overall.setText(S.HEALTH_OVERALL.get(result["overall"], result["overall"]))
        self._fix_buttons.clear()

        for item in result["items"]:
            status_key = item["status"]
            row = QTreeWidgetItem([
                item["label"],
                S.HEALTH_STATUS.get(status_key, status_key),
                item["detail"],
                "",  # cột Fix — điền bằng setItemWidget
            ])
            # Màu theo status
            if status_key == "critical":
                for col in range(3):
                    row.setForeground(col, row.foreground(col))  # giữ theme
            self._tree.addTopLevelItem(row)

            # Render nút Fix nếu fixable và status đáng fix
            if item.get("fixable") and status_key in _FIXABLE_STATUSES:
                fix_meta = item.get("fix_meta", {})
                btn = QPushButton(S.DIAG_FIX_BTN)
                btn.setFixedWidth(90)
                btn.setObjectName("fixBtn")
                btn.clicked.connect(
                    lambda _checked, key=item["key"], meta=fix_meta: self._run_fix(key, meta)
                )
                self._tree.setItemWidget(row, 3, btn)
                self._fix_buttons.append(btn)

        if result.get("detail_log"):
            self._log.setPlainText(
                S.DIAG_LOG_TITLE + "\n" + "\n".join(result["detail_log"]))
        self._step.setText("")

    def _on_error(self, tb: str):
        self._step.setText(S.HEALTH_ERROR.format(error=tb))

    # ── Fix logic ───────────────────────────────────────────────────────────

    def _set_fix_buttons_enabled(self, enabled: bool) -> None:
        for btn in self._fix_buttons:
            btn.setEnabled(enabled)

    def _run_fix(self, key: str, fix_meta: dict) -> None:
        action = fix_meta.get("action", "")

        # Kiểm tra admin trước (trừ open_devmgmt và info_only)
        if action not in ("open_devmgmt", "info_only") and not elevation.is_admin():
            QMessageBox.warning(self, S.DIAG_FIX_CONFIRM_TITLE, S.DIAG_FIX_NEED_ADMIN)
            return

        # --- Xử lý từng action ---

        if action == "info_only":
            # App crash: chỉ hiện dialog gợi ý
            apps = "\n  ".join(fix_meta.get("apps", []))
            QMessageBox.information(
                self, S.DIAG_FIX_APPCRASH_TITLE,
                S.DIAG_FIX_APPCRASH_INFO.format(apps=apps),
            )
            return

        if action == "open_devmgmt":
            reply = QMessageBox.question(
                self, S.DIAG_FIX_CONFIRM_TITLE, S.DIAG_FIX_DEVMGMT_CONFIRM,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                try:
                    diag_fix_service.open_device_manager()
                    self._append_log("▶ Đã mở Device Manager.")
                except Exception as exc:
                    self._append_log(f"❌ Không mở được Device Manager: {exc}")
            return

        # --- Các action chạy Worker nền ---
        if action == "chkdsk":
            drives = fix_meta.get("drives", ["C:"])
            drives_str = ", ".join(drives)
            msg = S.DIAG_FIX_DISK_CONFIRM.format(drives=drives_str)
            fn = lambda p=None, l=None: diag_fix_service.fix_disk(drives, p, l)  # noqa: E731
            label = f"CHKDSK /f ({drives_str})"

        elif action == "restart_services":
            names = fix_meta.get("names", [])
            if not names:
                # Không parse được tên service → thông báo
                QMessageBox.information(
                    self, S.DIAG_FIX_CONFIRM_TITLE,
                    "Không thể xác định tên service từ log.\n"
                    "Vui lòng restart service thủ công qua Services (services.msc)."
                )
                return
            msg = S.DIAG_FIX_SERVICES_CONFIRM.format(names=", ".join(names))
            fn = lambda p=None, l=None: diag_fix_service.fix_services(names, p, l)  # noqa: E731
            label = f"Restart service: {', '.join(names)}"

        elif action == "disable_fast_startup":
            msg = S.DIAG_FIX_SHUTDOWN_CONFIRM
            fn = diag_fix_service.fix_disable_fast_startup
            label = "Tắt Fast Startup"

        elif action == "sfc_dism":
            msg = S.DIAG_FIX_BSOD_CONFIRM
            fn = diag_fix_service.fix_bsod
            label = "SFC + DISM ScanHealth"

        else:
            return

        reply = QMessageBox.question(
            self, S.DIAG_FIX_CONFIRM_TITLE, msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._append_log(f"\n{'─' * 50}")
        self._append_log(S.DIAG_FIX_RUNNING.format(action=label))
        self._set_fix_buttons_enabled(False)
        self._btn.setEnabled(False)

        self._fix_worker = Worker(fn, parent=self)
        self._fix_worker.progress.connect(self._bar.setValue)
        self._fix_worker.log.connect(self._append_log)
        self._fix_worker.done.connect(lambda res, lbl=label: self._on_fix_done(res, lbl, action))
        self._fix_worker.error.connect(self._on_fix_error)
        self._fix_worker.finished.connect(self._on_fix_finished)
        self._fix_worker.start()

    def _on_fix_done(self, result, label: str, action: str) -> None:
        # Xử lý kết quả theo action
        if action == "chkdsk":
            results = result.get("results", [])
            ok_count = sum(1 for r in results if r["ok"])
            self._append_log(
                S.DIAG_FIX_REBOOT_NOTE if ok_count else
                S.DIAG_FIX_ERROR.format(error="CHKDSK không lên lịch được — xem log.")
            )
        elif action == "disable_fast_startup":
            ok = result.get("ok", False)
            self._append_log(
                S.DIAG_FIX_FAST_STARTUP_OFF if ok
                else S.DIAG_FIX_ERROR.format(error=result.get("message", ""))
            )
        elif action == "sfc_dism":
            # kết quả từ repair_service.run_repair: {steps, log_path}
            steps = result.get("steps", [])
            for step in steps:
                self._append_log(
                    f"  {step['label']}: {step['status']} — {step.get('summary', '')}"
                )
            log_path = result.get("log_path", "")
            if log_path:
                self._append_log(f"  Log: {log_path}")
        elif action == "restart_services":
            results = result.get("results", [])
            for r in results:
                self._append_log(r["message"])

        self._append_log(S.DIAG_FIX_DONE.format(action=label))
        self._bar.setValue(100)

    def _on_fix_error(self, tb: str) -> None:
        self._append_log(S.DIAG_FIX_ERROR.format(error=tb))

    def _on_fix_finished(self) -> None:
        self._set_fix_buttons_enabled(True)
        self._btn.setEnabled(True)
        self._step.setText("")
