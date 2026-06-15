"""Trang Khởi động & Phần mềm — 2 tab:
tab 1: chương trình khởi động cùng Windows (tắt/bật qua StartupApproved, có confirm);
tab 2: inventory phần mềm đã cài (search + sort + export CSV)."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app import strings_vi as S
from app.core.worker import Worker
from app.services import software_service, startup_service
from app.ui.fmt import human_bytes
from app.ui.pages.base import BasePage

_ITEM_ROLE = Qt.ItemDataRole.UserRole


class _SortableItem(QTreeWidgetItem):
    """Sort cột Dung lượng/Ngày cài theo data UserRole thay vì text."""

    def __lt__(self, other):
        tree = self.treeWidget()
        col = tree.sortColumn() if tree else 0
        a = self.data(col, _ITEM_ROLE)
        b = other.data(col, _ITEM_ROLE)
        if a is not None and b is not None:
            return a < b
        return self.text(col).lower() < other.text(col).lower()


class StartupPage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_STARTUP.strip(), parent)
        self._worker: Worker | None = None
        self._software: list[dict] = []

        tabs = QTabWidget()
        tabs.addTab(self._build_startup_tab(), S.SU_TAB_STARTUP)
        tabs.addTab(self._build_software_tab(), S.SU_TAB_SOFTWARE)
        self._layout.addWidget(tabs, 1)

        self._status = QLabel("")
        self._status.setObjectName("muted")
        self._status.setWordWrap(True)
        self.add(self._status)

    # ---- Tab 1: Khởi động ------------------------------------------------

    def _build_startup_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        hint = QLabel(S.SU_HINT)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        self._su_refresh = QPushButton(S.SU_REFRESH_BTN)
        self._su_refresh.clicked.connect(self._load_startup)
        bar_layout.addWidget(self._su_refresh)
        self._su_disable = QPushButton(S.SU_DISABLE_BTN)
        self._su_disable.setEnabled(False)
        self._su_disable.clicked.connect(lambda: self._toggle_selected(False))
        bar_layout.addWidget(self._su_disable)
        self._su_enable = QPushButton(S.SU_ENABLE_BTN)
        self._su_enable.setEnabled(False)
        self._su_enable.clicked.connect(lambda: self._toggle_selected(True))
        bar_layout.addWidget(self._su_enable)
        bar_layout.addStretch()
        layout.addWidget(bar)

        self._su_tree = QTreeWidget()
        self._su_tree.setColumnCount(5)
        self._su_tree.setHeaderLabels([
            S.SU_COL_ENABLED, S.SU_COL_NAME, S.SU_COL_COMMAND,
            S.SU_COL_LOCATION, S.SU_COL_KIND,
        ])
        self._su_tree.setRootIsDecorated(False)
        self._su_tree.setColumnWidth(0, 100)
        self._su_tree.setColumnWidth(1, 180)
        self._su_tree.setColumnWidth(2, 320)
        self._su_tree.setColumnWidth(3, 170)
        self._su_tree.itemSelectionChanged.connect(self._on_su_selection)
        layout.addWidget(self._su_tree, 1)
        return tab

    def _load_startup(self):
        self._su_refresh.setEnabled(False)
        self._status.setText(S.SU_LOADING)
        self._su_tree.clear()

        self._worker = Worker(startup_service.list_items, parent=self)
        self._worker.done.connect(self._on_startup_loaded)
        self._worker.error.connect(lambda tb: self._status.setText(S.SU_ERROR.format(error=tb)))
        self._worker.finished.connect(lambda: self._su_refresh.setEnabled(True))
        self._worker.start()

    def _on_startup_loaded(self, items: list):
        self._su_tree.clear()
        for it in items:
            row = QTreeWidgetItem([
                S.SU_ENABLED if it["enabled"] else S.SU_DISABLED,
                it["name"],
                it["command"],
                it["location"],
                S.SU_KIND.get(it["kind"], it["kind"]),
            ])
            row.setData(0, _ITEM_ROLE, it)
            self._su_tree.addTopLevelItem(row)
        # Không xóa thông báo "✅ Đã tắt/bật…" khi reload sau toggle
        if self._status.text() == S.SU_LOADING:
            self._status.setText("")
        self._on_su_selection()

    def _selected_startup_item(self) -> dict | None:
        rows = self._su_tree.selectedItems()
        return rows[0].data(0, _ITEM_ROLE) if rows else None

    def _on_su_selection(self):
        it = self._selected_startup_item()
        can = bool(it and it.get("can_toggle"))
        enabled = bool(it and it.get("enabled"))
        self._su_disable.setEnabled(can and enabled)
        self._su_enable.setEnabled(can and not enabled)
        if it and not it.get("can_toggle"):
            self._status.setText(S.SU_CANT_TOGGLE)
        elif self._status.text() == S.SU_CANT_TOGGLE:
            self._status.setText("")

    def _toggle_selected(self, enable: bool):
        it = self._selected_startup_item()
        if not it or not it.get("can_toggle"):
            return
        template = S.SU_CONFIRM_ENABLE if enable else S.SU_CONFIRM_DISABLE
        answer = QMessageBox.question(
            self,
            S.SU_CONFIRM_TITLE,
            template.format(name=it["name"]),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._su_disable.setEnabled(False)
        self._su_enable.setEnabled(False)

        self._worker = Worker(startup_service.set_enabled, it, enable, parent=self)
        self._worker.done.connect(lambda _res, i=it, e=enable: self._on_toggled(i, e))
        self._worker.error.connect(lambda tb: self._status.setText(S.SU_ERROR.format(error=tb)))
        self._worker.start()

    def _on_toggled(self, item: dict, enabled: bool):
        action = S.SU_ACTION_ENABLE if enabled else S.SU_ACTION_DISABLE
        self._status.setText(S.SU_DONE.format(action=action, name=item["name"]))
        self._load_startup()

    # ---- Tab 2: Phần mềm --------------------------------------------------

    def _build_software_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        self._sw_refresh = QPushButton(S.SU_REFRESH_BTN)
        self._sw_refresh.clicked.connect(self._load_software)
        bar_layout.addWidget(self._sw_refresh)
        self._sw_search = QLineEdit()
        self._sw_search.setPlaceholderText(S.SW_SEARCH_PLACEHOLDER)
        self._sw_search.textChanged.connect(self._filter_software)
        bar_layout.addWidget(self._sw_search, 1)
        self._sw_export = QPushButton(S.SW_EXPORT_BTN)
        self._sw_export.setEnabled(False)
        self._sw_export.clicked.connect(self._export_csv)
        bar_layout.addWidget(self._sw_export)
        layout.addWidget(bar)

        self._sw_count = QLabel("")
        self._sw_count.setObjectName("muted")
        layout.addWidget(self._sw_count)

        self._sw_tree = QTreeWidget()
        self._sw_tree.setColumnCount(5)
        self._sw_tree.setHeaderLabels([
            S.SW_COL_NAME, S.SW_COL_VERSION, S.SW_COL_PUBLISHER,
            S.SW_COL_DATE, S.SW_COL_SIZE,
        ])
        self._sw_tree.setRootIsDecorated(False)
        self._sw_tree.setSortingEnabled(True)
        self._sw_tree.setColumnWidth(0, 320)
        self._sw_tree.setColumnWidth(1, 110)
        self._sw_tree.setColumnWidth(2, 190)
        self._sw_tree.setColumnWidth(3, 90)
        layout.addWidget(self._sw_tree, 1)
        return tab

    def _load_software(self):
        self._sw_refresh.setEnabled(False)
        self._sw_count.setText(S.SU_LOADING)

        self._worker = Worker(software_service.list_software, parent=self)
        self._worker.done.connect(self._on_software_loaded)
        self._worker.error.connect(lambda tb: self._sw_count.setText(S.SU_ERROR.format(error=tb)))
        self._worker.finished.connect(lambda: self._sw_refresh.setEnabled(True))
        self._worker.start()

    def _on_software_loaded(self, items: list):
        self._software = items
        self._sw_tree.setSortingEnabled(False)
        self._sw_tree.clear()
        for it in items:
            size = it.get("size_bytes")
            row = _SortableItem([
                it["name"],
                it["version"],
                it["publisher"],
                it["install_date"],
                human_bytes(size) if size else "",
            ])
            # Data để sort đúng: size theo bytes, ngày dd/mm/yyyy đảo về yyyymmdd
            row.setData(4, _ITEM_ROLE, size or 0)
            d = it["install_date"]
            if len(d) == 10 and d[2] == "/":
                row.setData(3, _ITEM_ROLE, d[6:] + d[3:5] + d[:2])
            self._sw_tree.addTopLevelItem(row)
        self._sw_tree.setSortingEnabled(True)
        self._sw_export.setEnabled(bool(items))
        self._sw_count.setText(S.SW_COUNT.format(count=len(items)))
        self._filter_software()

    def _filter_software(self):
        needle = self._sw_search.text().strip().lower()
        shown = 0
        for i in range(self._sw_tree.topLevelItemCount()):
            row = self._sw_tree.topLevelItem(i)
            if row is None:
                continue
            match = (not needle
                     or needle in row.text(0).lower()
                     or needle in row.text(2).lower())
            row.setHidden(not match)
            shown += match
        self._sw_count.setText(S.SW_COUNT.format(count=shown))

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, S.SW_EXPORT_TITLE, "software_inventory.csv", "CSV (*.csv)")
        if not path:
            return
        software_service.export_csv(self._software, path)
        self._sw_count.setText(S.SW_EXPORT_DONE.format(count=len(self._software), path=path))

    # ---- Lazy-load lần đầu khi mở trang -----------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        if self._su_tree.topLevelItemCount() == 0 and self._su_refresh.isEnabled():
            self._load_startup()
        if self._sw_tree.topLevelItemCount() == 0 and self._sw_refresh.isEnabled():
            self._load_software()
