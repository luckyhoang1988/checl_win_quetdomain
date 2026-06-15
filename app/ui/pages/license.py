"""Trang Bản quyền — kiểm tra key Windows: bản quyền hợp lệ hay key lậu/crack."""
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QFormLayout,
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
from app.services import license_service
from app.ui.pages.base import BasePage


class LicensePage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_LICENSE.strip(), parent)
        self._worker: Worker | None = None
        self._is_admin = elevation.is_admin()
        self._oem_usable = False  # bật nút kích hoạt khi tìm được key OEM dùng được

        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        self._btn = QPushButton(S.LICENSE_CHECK_BTN)
        self._btn.clicked.connect(self._start_check)
        top_layout.addWidget(self._btn)
        self._activate_btn = QPushButton(S.LICENSE_ACTIVATE_BTN)
        self._activate_btn.clicked.connect(self._activate)
        self._activate_btn.setEnabled(False)
        self._activate_btn.setToolTip(
            S.LICENSE_ACTIVATE_NEED_ADMIN if not self._is_admin else S.LICENSE_ACTIVATE_NO_KEY
        )
        top_layout.addWidget(self._activate_btn)
        self._verdict = QLabel("")
        self._verdict.setObjectName("pageTitle")
        top_layout.addWidget(self._verdict)
        top_layout.addStretch()
        self.add(top)

        self._last = QLabel(self._last_check_text())
        self._last.setObjectName("muted")
        self.add(self._last)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._step = QLabel("")
        self._step.setObjectName("muted")
        self.add(self._step)

        form_holder = QWidget()
        self._form = QFormLayout(form_holder)
        self._form.setHorizontalSpacing(24)
        self._form.setVerticalSpacing(8)
        self._fields: dict[str, QLabel] = {}
        for key, label in [
            ("edition", S.LICENSE_EDITION),
            ("status", S.LICENSE_STATUS),
            ("channel", S.LICENSE_CHANNEL),
            ("partial_key", S.LICENSE_PARTIAL_KEY),
            ("bios_key", S.LICENSE_BIOS_KEY),
            ("kms_host", S.LICENSE_KMS_HOST),
            ("grace", S.LICENSE_GRACE),
        ]:
            name = QLabel(label)
            name.setObjectName("muted")
            value = QLabel("…")
            value.setWordWrap(True)
            self._fields[key] = value
            self._form.addRow(name, value)
        self.add(form_holder)

        self._oem = QLabel("")
        self._oem.setObjectName("pageTitle")
        self._oem.setWordWrap(True)
        self.add(self._oem)
        self._oem_recommend = QLabel("")
        self._oem_recommend.setObjectName("muted")
        self._oem_recommend.setWordWrap(True)
        self.add(self._oem_recommend)

        self._traces = QLabel("")
        self._traces.setWordWrap(True)
        self.add(self._traces)

        self._reasons = QLabel("")
        self._reasons.setWordWrap(True)
        self.add(self._reasons)

        # ── Section Office ──
        office_head = QWidget()
        office_head_layout = QHBoxLayout(office_head)
        office_head_layout.setContentsMargins(0, 12, 0, 0)
        office_title = QLabel(S.OFFICE_SECTION_TITLE)
        office_title.setObjectName("pageTitle")
        office_head_layout.addWidget(office_title)
        self._office_verdict = QLabel("")
        self._office_verdict.setObjectName("pageTitle")
        office_head_layout.addWidget(self._office_verdict)
        office_head_layout.addStretch()
        self.add(office_head)

        self._office_installs = QLabel("")
        self._office_installs.setObjectName("muted")
        self._office_installs.setWordWrap(True)
        self.add(self._office_installs)

        self._office_table = QTreeWidget()
        self._office_table.setColumnCount(len(S.OFFICE_TABLE_HEADERS))
        self._office_table.setHeaderLabels(S.OFFICE_TABLE_HEADERS)
        self._office_table.setRootIsDecorated(False)
        self._office_table.setColumnWidth(0, 320)
        self._office_table.setColumnWidth(1, 230)
        self._office_table.setColumnWidth(2, 110)
        self._office_table.setColumnWidth(3, 100)
        self._office_table.setMaximumHeight(140)
        self._office_table.setVisible(False)
        self.add(self._office_table)

        self._office_traces = QLabel("")
        self._office_traces.setWordWrap(True)
        self.add(self._office_traces)

        self._office_reasons = QLabel("")
        self._office_reasons.setWordWrap(True)
        self.add(self._office_reasons)

        note = QLabel(S.LICENSE_HWID_NOTE)
        note.setObjectName("muted")
        note.setWordWrap(True)
        self.add(note)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(2000)
        self._log.setMaximumHeight(140)
        self._layout.addWidget(self._log, 1)

    def _last_check_text(self) -> str:
        last = db.last_license()
        if not last:
            return S.LICENSE_NO_HISTORY
        text = S.LICENSE_LAST_CHECK.format(
            ts=last["ts"].replace("T", " "),
            verdict=S.LICENSE_VERDICT.get(last["verdict"], last["verdict"]),
        )
        last_office = db.last_office()
        if last_office:
            text += " | " + S.OFFICE_LAST_CHECK.format(
                ts=last_office["ts"].replace("T", " "),
                verdict=S.OFFICE_VERDICT.get(last_office["verdict"], last_office["verdict"]),
            )
        return text

    def _update_activate_btn(self):
        """Nút kích hoạt chỉ bật khi có quyền admin VÀ tìm thấy key OEM dùng được."""
        self._activate_btn.setEnabled(self._is_admin and self._oem_usable)
        if not self._is_admin:
            self._activate_btn.setToolTip(S.LICENSE_ACTIVATE_NEED_ADMIN)
        elif not self._oem_usable:
            self._activate_btn.setToolTip(S.LICENSE_ACTIVATE_NO_KEY)
        else:
            self._activate_btn.setToolTip("")

    def _set_busy(self, busy: bool):
        self._btn.setEnabled(not busy)
        self._btn.setText(S.LICENSE_CHECKING if busy else S.LICENSE_CHECK_BTN)
        if busy:
            self._activate_btn.setEnabled(False)
        else:
            self._update_activate_btn()

    def _start_check(self):
        self._set_busy(True)
        self._bar.setValue(0)
        self._verdict.setText("")
        self._office_verdict.setText("")
        # Đọc "lần trước" TRƯỚC khi kiểm tra, vì kiểm tra xong sẽ ghi bản ghi mới
        self._last.setText(self._last_check_text())

        self._worker = Worker(license_service.check_all, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._step.setText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _activate(self):
        answer = QMessageBox.question(
            self,
            S.LICENSE_ACTIVATE_CONFIRM_TITLE,
            S.LICENSE_ACTIVATE_CONFIRM,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._set_busy(True)
        self._bar.setValue(0)
        self._verdict.setText(S.LICENSE_ACTIVATING)
        self._log.clear()

        self._worker = Worker(license_service.activate_with_bios_key, parent=self)
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._step.setText)
        self._worker.done.connect(self._on_activated)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _on_activated(self, result: dict):
        self._log.appendPlainText(result["output"])
        msg = (S.LICENSE_ACTIVATE_OK if result["success"] else S.LICENSE_ACTIVATE_FAIL).format(
            channel=result["channel"], status=result["license_status_text"]
        )
        self._verdict.setText(msg)
        self._step.setText("")
        # Kích hoạt xong đổi kênh/trạng thái → quét lại để cập nhật toàn bộ trang + lưu lịch sử.
        # Defer để chạy SAU khi 'finished' của worker kích hoạt đã set_busy(False) — tránh
        # nút nhấp nháy enable sai (done emit trước finished, đều là queued signal).
        QTimer.singleShot(0, self._start_check)

    def _on_done(self, results: dict):
        result = results["windows"]
        self._render_office(results["office"])
        self._verdict.setText(result["label"])
        self._fields["edition"].setText(result["edition"] or "?")
        self._fields["status"].setText(result["license_status_text"])
        self._fields["channel"].setText(result["channel"])
        self._fields["partial_key"].setText(
            f"…-{result['partial_key']}" if result["partial_key"] else "—"
        )
        if result["bios_oem_key_present"]:
            self._fields["bios_key"].setText(S.LICENSE_BIOS_KEY_YES.format(
                masked=result["bios_oem_key_masked"],
                desc=result["bios_oem_key_description"] or "OEM",
            ))
        else:
            self._fields["bios_key"].setText(S.LICENSE_BIOS_KEY_NO)
        self._fields["kms_host"].setText(result["kms_host"] or "—")
        minutes = result["grace_minutes"]
        self._fields["grace"].setText(
            S.LICENSE_GRACE_DAYS.format(days=minutes // 1440, minutes=minutes)
            if minutes else "—"
        )

        oem = result["oem_key"]
        icon = S.LICENSE_OEM_ICON.get(oem["status"], "")
        self._oem.setText(f"{S.LICENSE_OEM_TITLE}\n{icon} {oem['message']}")
        self._oem_recommend.setText(
            S.LICENSE_OEM_RECOMMEND.format(recommend=oem["recommend"]) if oem["recommend"] else ""
        )
        self._oem_usable = oem["status"] == "usable"
        self._update_activate_btn()

        if result["traces"]:
            lines = [f"  • [{t['kind']}] {t['detail']}" for t in result["traces"]]
            self._traces.setText(S.LICENSE_TRACES_TITLE + "\n" + "\n".join(lines))
        else:
            self._traces.setText(S.LICENSE_NO_TRACES)
        self._reasons.setText(
            S.LICENSE_REASONS_TITLE + "\n" + "\n".join(f"  • {r}" for r in result["reasons"])
        )
        self._step.setText("")

    def _render_office(self, result: dict):
        self._office_verdict.setText(result["label"])

        if not result["installed"]:
            self._office_installs.setText(S.OFFICE_NOT_INSTALLED)
            self._office_table.setVisible(False)
            self._office_traces.setText("")
            self._office_reasons.setText("")
            return

        lines = [
            S.OFFICE_INSTALLED_FMT.format(
                name=f"{i['name']} ({', '.join(i['products'])})" if i["products"] else i["name"],
                platform=i["platform"], version=i["version"],
            )
            for i in result["installs"]
        ]
        if result["vnext"]["present"]:
            lines.append(S.OFFICE_VNEXT.format(detail=result["vnext"]["detail"]))
        self._office_installs.setText("\n".join(lines))

        self._office_table.clear()
        products = result["spp_products"]
        if products:
            for p in products:
                icon = S.OFFICE_VERDICT.get(p["verdict"], "")[:1]  # chỉ lấy emoji 🟢/🔴/🟡
                row = QTreeWidgetItem([
                    p["name"], f"{icon} {p['status_text']}", p["channel"],
                    p["partial_key"] or "—", p["kms_host"] or "—",
                ])
                row.setToolTip(0, "\n".join(p["reasons"]))
                self._office_table.addTopLevelItem(row)
            self._office_table.setVisible(True)
        else:
            self._office_table.setVisible(False)
            self._office_installs.setText(
                self._office_installs.text() + "\n" + S.OFFICE_NO_SPP
            )

        if result["traces"]:
            t_lines = [f"  • [{t['kind']}] {t['detail']}" for t in result["traces"]]
            self._office_traces.setText(S.OFFICE_TRACES_TITLE + "\n" + "\n".join(t_lines))
        else:
            self._office_traces.setText(S.OFFICE_NO_TRACES)
        self._office_reasons.setText(
            S.OFFICE_REASONS_TITLE + "\n" + "\n".join(f"  • {r}" for r in result["reasons"])
        )

    def _on_error(self, tb: str):
        self._step.setText(S.LICENSE_ERROR.format(error=tb))
