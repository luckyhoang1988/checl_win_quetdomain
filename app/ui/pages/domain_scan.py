"""Trang Quét domain — kiểm kê OS + bản quyền Windows/Office mọi máy trong AD qua WinRM.

Credential domain nhập trên form CHỈ giữ trong widget/RAM phiên chạy — không lưu DB/đĩa
(settings chỉ lưu domain + stale_days). Kết quả lần quét trước nạp lại từ SQLite khi mở trang.
"""
import os
from datetime import date

from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core import db
from app.core.worker import Worker
from app.services import domain_scan_service
from app.ui.pages.base import BasePage


class DomainScanPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_DOMAIN.strip(), parent)
        self._worker: Worker | None = None
        self._sites_worker: Worker | None = None
        self._computers: list[dict] = []

        hint = QLabel(S.DOMAIN_HINT)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        self.add(hint)

        form_holder = QWidget()
        form = QFormLayout(form_holder)
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(6)
        self._domain = QLineEdit(
            db.get_setting("domain_scan_domain", os.environ.get("USERDNSDOMAIN", ""))
        )
        form.addRow(QLabel(S.DOMAIN_FIELD_DOMAIN), self._domain)

        # Site/OU: combo editable (chọn OU gốc đã tải hoặc dán DN tuỳ ý) + nút tải danh sách
        site_row = QWidget()
        site_layout = QHBoxLayout(site_row)
        site_layout.setContentsMargins(0, 0, 0, 0)
        self._site = QComboBox()
        self._site.setEditable(True)
        self._site.addItem(S.DOMAIN_SITE_ALL, "")
        self._site.setToolTip(S.DOMAIN_SITE_HINT)
        saved_base = db.get_setting("domain_scan_search_base", "")
        if saved_base:
            self._site.addItem(saved_base, saved_base)
            self._site.setCurrentIndex(1)
        site_layout.addWidget(self._site, 1)
        self._site_btn = QPushButton(S.DOMAIN_SITE_LOAD_BTN)
        self._site_btn.clicked.connect(self._load_sites)
        site_layout.addWidget(self._site_btn)
        form.addRow(QLabel(S.DOMAIN_FIELD_SITE), site_row)

        self._user = QLineEdit()
        self._user.setPlaceholderText(S.DOMAIN_USER_PLACEHOLDER)
        form.addRow(QLabel(S.DOMAIN_FIELD_USER), self._user)
        self._pass = QLineEdit()
        self._pass.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow(QLabel(S.DOMAIN_FIELD_PASS), self._pass)
        self._stale = QSpinBox()
        self._stale.setRange(0, 365)
        self._stale.setValue(int(db.get_setting("domain_scan_stale_days", 60)))
        form.addRow(QLabel(S.DOMAIN_FIELD_STALE), self._stale)
        self._filter = QLineEdit()
        self._filter.setPlaceholderText(S.DOMAIN_FILTER_PLACEHOLDER)
        form.addRow(QLabel(S.DOMAIN_FIELD_FILTER), self._filter)
        self.add(form_holder)

        btns = QWidget()
        btns_layout = QHBoxLayout(btns)
        btns_layout.setContentsMargins(0, 0, 0, 0)
        self._btn = QPushButton(S.DOMAIN_SCAN_BTN)
        self._btn.clicked.connect(self._start_scan)
        btns_layout.addWidget(self._btn)
        self._cancel_btn = QPushButton(S.DOMAIN_CANCEL_BTN)
        self._cancel_btn.clicked.connect(self._cancel)
        self._cancel_btn.setEnabled(False)
        btns_layout.addWidget(self._cancel_btn)
        self._export_btn = QPushButton(S.DOMAIN_EXPORT_BTN)
        self._export_btn.clicked.connect(self._export_csv)
        self._export_btn.setEnabled(False)
        btns_layout.addWidget(self._export_btn)
        btns_layout.addStretch()
        self.add(btns)

        self._last = QLabel("")
        self._last.setObjectName("muted")
        self.add(self._last)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        self._step = QLabel("")
        self._step.setObjectName("muted")
        self._step.setWordWrap(True)
        self.add(self._step)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(len(S.DOMAIN_COLS))
        self._tree.setHeaderLabels(S.DOMAIN_COLS)
        self._tree.setRootIsDecorated(False)
        self._tree.setColumnWidth(0, 150)
        self._tree.setColumnWidth(1, 200)
        self._tree.setColumnWidth(2, 90)
        self._tree.setColumnWidth(3, 110)
        self._tree.setColumnWidth(4, 130)
        self._tree.setColumnWidth(5, 170)
        self._tree.setColumnWidth(6, 130)
        self._tree.setColumnWidth(7, 110)
        self._layout.addWidget(self._tree, 1)

        self._summary = QLabel("")
        self._summary.setObjectName("pageTitle")
        self._summary.setWordWrap(True)
        self.add(self._summary)

        # Nạp lại kết quả lần quét trước (nếu có) để trang không trống
        last = db.last_domain_scan()
        if last:
            self._last.setText(S.DOMAIN_LAST_SCAN.format(
                ts=last["ts"].replace("T", " "), domain=last["domain"],
                site=self._site_suffix(last["payload"].get("search_base", ""))))
            self._render(last["payload"].get("computers", []), last["summary"])
        else:
            self._last.setText(S.DOMAIN_NO_HISTORY)

    @staticmethod
    def _site_suffix(search_base: str) -> str:
        """' — site OU=BPVN超盈' từ DN đầy đủ; rỗng = quét cả domain."""
        return f" — site {search_base.split(',')[0]}" if search_base else ""

    # ---- Site / OU ----------------------------------------------------------

    def _current_search_base(self) -> str:
        """DN của OU đang chọn; item từ list dùng data, gõ/dán tay dùng text."""
        idx = self._site.currentIndex()
        text = self._site.currentText().strip()
        if idx >= 0 and self._site.itemText(idx) == text:
            return self._site.itemData(idx) or ""
        return "" if text in ("", S.DOMAIN_SITE_ALL) else text

    def _load_sites(self):
        domain = self._domain.text().strip()
        if not domain:
            QMessageBox.warning(self, S.NAV_DOMAIN.strip(), S.DOMAIN_NEED_DOMAIN)
            return
        self._site_btn.setEnabled(False)
        self._site_btn.setText(S.DOMAIN_SITE_LOADING)

        self._sites_worker = Worker(
            domain_scan_service.list_sites, domain,
            self._user.text().strip(), self._pass.text(), parent=self,
        )
        self._sites_worker.done.connect(self._on_sites_loaded)
        self._sites_worker.error.connect(self._on_error)
        self._sites_worker.finished.connect(lambda: (
            self._site_btn.setEnabled(True),
            self._site_btn.setText(S.DOMAIN_SITE_LOAD_BTN),
        ))
        self._sites_worker.start()

    def _on_sites_loaded(self, sites: list):
        current = self._current_search_base()
        self._site.clear()
        self._site.addItem(S.DOMAIN_SITE_ALL, "")
        for s in sites:
            self._site.addItem(f"{s['name']}  —  {s['dn']}", s["dn"])
        # giữ lựa chọn cũ nếu vẫn còn trong danh sách
        if current:
            i = self._site.findData(current)
            self._site.setCurrentIndex(i if i >= 0 else 0)
        self._step.setText(S.DOMAIN_SITE_LOADED.format(count=len(sites)))

    # ---- Quét ---------------------------------------------------------------

    def _set_busy(self, busy: bool):
        self._btn.setEnabled(not busy)
        self._btn.setText(S.DOMAIN_SCANNING if busy else S.DOMAIN_SCAN_BTN)
        self._cancel_btn.setEnabled(busy)
        self._export_btn.setEnabled(not busy and bool(self._computers))

    def _start_scan(self):
        domain = self._domain.text().strip()
        username = self._user.text().strip()
        password = self._pass.text()  # đọc tại thời điểm bấm, không giữ ở field khác
        if not domain:
            QMessageBox.warning(self, S.NAV_DOMAIN.strip(), S.DOMAIN_NEED_DOMAIN)
            return
        if username and not password:
            QMessageBox.warning(self, S.NAV_DOMAIN.strip(), S.DOMAIN_NEED_PASS)
            return
        search_base = self._current_search_base()
        db.set_setting("domain_scan_domain", domain)
        db.set_setting("domain_scan_stale_days", self._stale.value())
        db.set_setting("domain_scan_search_base", search_base)

        self._set_busy(True)
        self._bar.setValue(0)
        self._summary.setText("")
        self._tree.clear()

        self._worker = Worker(
            domain_scan_service.scan, domain, username, password,
            stale_days=self._stale.value(), host_filter=self._filter.text().strip(),
            search_base=search_base,
            parent=self,
        )
        self._worker.progress.connect(self._bar.setValue)
        self._worker.log.connect(self._step.setText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(lambda: self._set_busy(False))
        self._worker.start()

    def _cancel(self):
        if self._worker:
            self._worker.cancel()
        self._cancel_btn.setEnabled(False)

    def _on_done(self, result: dict):
        self._render(result["computers"], result["summary"])
        self._last.setText(S.DOMAIN_LAST_SCAN.format(
            ts="vừa xong", domain=result["domain"],
            site=self._site_suffix(result.get("search_base", ""))))
        if result["partial"]:
            self._step.setText(S.DOMAIN_PARTIAL.format(
                done=len(result["computers"]), total=result["summary"]["total"]))
        else:
            self._step.setText("")

    def _on_error(self, tb: str):
        self._step.setText(S.DOMAIN_ERROR.format(error=tb))

    # ---- Hiển thị -----------------------------------------------------------

    @staticmethod
    def _verdict_text(c: dict) -> str:
        if c["verdict"]:
            return S.DOMAIN_VERDICT[c["verdict"]]
        return S.DOMAIN_VERDICT["offline" if c["online"] is False else "winrm_failed"]

    @staticmethod
    def _office_text(c: dict) -> str:
        if c.get("office_verdict"):
            return S.DOMAIN_VERDICT.get(c["office_verdict"], c["office_verdict"])
        return "—"

    def _render(self, computers: list[dict], summary: dict):
        self._computers = computers
        self._tree.setSortingEnabled(False)
        self._tree.clear()
        for c in computers:
            office = c.get("office_name") or ""
            if office and c.get("office_version"):
                office = f"{office.replace('Microsoft Office ', '').strip('()')} {c['office_version']}"
            note = c.get("error") or "; ".join(c.get("reasons", [])[:1])
            row = QTreeWidgetItem([
                c["hostname"], c["os"] or "?", c["build"] or "—", c["channel"] or "—",
                self._verdict_text(c), office or "—", self._office_text(c),
                c.get("kms_host") or "—", note or "",
            ])
            tooltip = "\n".join(
                [f"FQDN: {c.get('fqdn') or '—'}", f"Đăng nhập AD gần nhất: {c.get('last_logon') or '—'}"]
                + [f"• {r}" for r in c.get("reasons", [])]
                + [f"• Office: {r}" for r in c.get("office_reasons", [])]
                + ([f"⚠ {c['error']}"] if c.get("error") else [])
            )
            for col in range(len(S.DOMAIN_COLS)):
                row.setToolTip(col, tooltip)
            self._tree.addTopLevelItem(row)
        self._tree.setSortingEnabled(True)
        if summary:
            self._summary.setText(S.DOMAIN_SUMMARY.format(**summary))
        self._export_btn.setEnabled(bool(computers))

    # ---- Xuất CSV -----------------------------------------------------------

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, S.DOMAIN_EXPORT_TITLE,
            f"domain_scan_{date.today():%Y%m%d}.csv", "CSV (*.csv)")
        if not path:
            return
        domain_scan_service.export_csv(self._computers, path)
        self._step.setText(S.DOMAIN_EXPORT_DONE.format(count=len(self._computers), path=path))
