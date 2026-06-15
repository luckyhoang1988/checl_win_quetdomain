"""Trang Tổng quan — thông tin máy thật, load qua worker thread."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFormLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app import strings_vi as S
from app.core.worker import Worker
from app.services import license_service, sysinfo_service
from app.ui import fmt
from app.ui.pages.base import BasePage


class DashboardPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_DASHBOARD.strip(), parent)
        self._worker: Worker | None = None
        self._license_worker: Worker | None = None

        self._status = QLabel(S.DASH_LOADING)
        self._status.setObjectName("muted")
        self.add(self._status)

        form_holder = QWidget()
        self._form = QFormLayout(form_holder)
        self._form.setHorizontalSpacing(24)
        self._form.setVerticalSpacing(8)
        self._fields: dict[str, QLabel] = {}
        for key, label in [
            ("hostname", S.DASH_HOSTNAME),
            ("username", S.DASH_USER),
            ("os", S.DASH_OS),
            ("uptime", S.DASH_UPTIME),
            ("cpu", S.DASH_CPU),
            ("ram", S.DASH_RAM),
            ("disks", S.DASH_DISKS),
            ("license", S.DASH_LICENSE),
        ]:
            name = QLabel(label)
            name.setObjectName("muted")
            if key == "disks":
                # Mỗi ổ một QLabel 1 dòng — QLabel nhiều dòng (\n + wordWrap) trong
                # QFormLayout bị Qt tính sai chiều cao hàng → chữ bị cắt/đè.
                disks_holder = QWidget()
                self._disks_box = QVBoxLayout(disks_holder)
                self._disks_box.setContentsMargins(0, 0, 0, 0)
                self._disks_box.setSpacing(2)
                self._disks_box.addWidget(QLabel("…"))
                self._form.addRow(name, disks_holder)
                self._form.setAlignment(name, Qt.AlignmentFlag.AlignTop)
                continue
            value = QLabel("…")
            value.setWordWrap(True)
            self._fields[key] = value
            self._form.addRow(name, value)
        self.add(form_holder)

        self._btn = QPushButton(S.DASH_REFRESH)
        self._btn.clicked.connect(self.refresh)
        self.add(self._btn)
        self.add_stretch()

        self.refresh()

    def refresh(self):
        self._btn.setEnabled(False)
        self._status.setText(S.DASH_LOADING)
        self._worker = Worker(sysinfo_service.collect, parent=self)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(lambda tb: self._status.setText(tb))
        self._worker.finished.connect(lambda: self._btn.setEnabled(True))
        self._worker.start()

        # Bản quyền chạy worker riêng (quick: WMI + glob Ohook, bỏ quét task/service)
        # — lỗi thì hiện "?" chứ không hỏng trang
        self._license_worker = Worker(license_service.quick_verdict_all, parent=self)
        self._license_worker.done.connect(
            lambda res: self._fields["license"].setText(res["label"])
        )
        self._license_worker.error.connect(
            lambda _tb: self._fields["license"].setText("?")
        )
        self._license_worker.start()

    def _on_done(self, info: dict):
        self._status.setText("")
        self._fields["hostname"].setText(info["hostname"])
        self._fields["username"].setText(info["username"])
        self._fields["os"].setText(info["os"])
        self._fields["uptime"].setText(fmt.human_uptime(info["uptime_seconds"]))
        self._fields["cpu"].setText(
            f"{info['cpu_model']} ({info['cpu_cores']} core / {info['cpu_threads']} thread)"
        )
        self._fields["ram"].setText(fmt.human_bytes(info["ram_total"]))
        while self._disks_box.count():
            item = self._disks_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for d in info["disks"]:
            self._disks_box.addWidget(QLabel(
                f"{d['mountpoint']} {d['fstype']} — trống {fmt.human_bytes(d['free'])}"
                f" / {fmt.human_bytes(d['total'])} (đã dùng {d['percent_used']:.0f}%)"
            ))
        if not info["disks"]:
            self._disks_box.addWidget(QLabel("?"))
