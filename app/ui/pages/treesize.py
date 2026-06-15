"""Trang Dung lượng — phân tích thư mục kiểu TreeSize.

Cây thư mục lazy-load (chỉ tạo row con khi mở rộng) để quét cả ổ C: hàng trăm
nghìn thư mục mà UI vẫn nhẹ. Nút Quét biến thành Dừng trong lúc chạy.
"""
import os
import subprocess

import psutil
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from app import strings_vi as S
from app.core.worker import Worker
from app.services import treesize_service
from app.ui import fmt
from app.ui.pages.base import BasePage

_NODE_ROLE = Qt.ItemDataRole.UserRole

# Kẻ khung từng dòng cho 2 bảng kết quả (riêng trang này, không đụng theme chung).
# Khai báo lại :selected/:hover vì QSS lên ::item sẽ bỏ style mặc định của Qt.
_TREE_QSS = """
QTreeWidget { background: #14171d; border: 1px solid #3b4252; border-radius: 6px; }
QTreeWidget::item { border-bottom: 1px solid #2a303c; padding: 3px 6px; }
QTreeWidget::item:selected { background: #2e7dd1; color: white; }
QTreeWidget::item:hover:!selected { background: #232936; }
QHeaderView::section {
    background: #161a21; color: #d8dee9; padding: 6px;
    border: none; border-bottom: 1px solid #3b4252; border-right: 1px solid #2a303c;
}
"""


class TreeSizePage(BasePage):
    def __init__(self, parent=None):
        super().__init__(S.NAV_TREESIZE.strip(), parent)
        self._worker: Worker | None = None
        self._scanning = False

        controls = QWidget()
        row = QHBoxLayout(controls)
        row.setContentsMargins(0, 0, 0, 0)
        self._target = QComboBox()
        self._target.setEditable(True)
        self._target.setMinimumWidth(280)
        for part in psutil.disk_partitions():
            if "fixed" in part.opts:
                self._target.addItem(part.mountpoint)
        row.addWidget(self._target)
        pick = QPushButton(S.TS_PICK_BTN)
        pick.clicked.connect(self._pick_folder)
        row.addWidget(pick)
        self._scan_btn = QPushButton(S.TS_SCAN_BTN)
        self._scan_btn.clicked.connect(self._toggle_scan)
        row.addWidget(self._scan_btn)
        row.addStretch()
        self.add(controls)

        self._status = QLabel("")
        self._status.setObjectName("muted")
        self.add(self._status)

        self._bar = QProgressBar()
        self._bar.setValue(0)
        self.add(self._bar)

        tabs = QTabWidget()
        self._tree = QTreeWidget()
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels([S.TS_COL_NAME, S.TS_COL_SIZE, S.TS_COL_PERCENT, S.TS_COL_FILES])
        self._tree.setColumnWidth(0, 420)
        self._tree.setColumnWidth(1, 110)
        self._tree.setColumnWidth(2, 70)
        self._tree.itemExpanded.connect(self._on_expand)
        self._tree.setStyleSheet(_TREE_QSS)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._tree_menu)
        tabs.addTab(self._tree, S.TS_TAB_TREE)

        self._files = QTreeWidget()
        self._files.setColumnCount(2)
        self._files.setHeaderLabels([S.TS_COL_SIZE, S.TS_COL_PATH])
        self._files.setRootIsDecorated(False)
        self._files.setColumnWidth(0, 110)
        self._files.setStyleSheet(_TREE_QSS)
        self._files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._files.customContextMenuRequested.connect(self._files_menu)
        tabs.addTab(self._files, S.TS_TAB_FILES)
        self._layout.addWidget(tabs, 1)

    def _pick_folder(self):
        path = QFileDialog.getExistingDirectory(self, S.TS_PICK_TITLE, self._target.currentText())
        if path:
            self._target.setCurrentText(path)

    def _toggle_scan(self):
        if self._scanning:
            if self._worker:
                self._worker.cancel()
            return
        target = self._target.currentText().strip()
        if not target:
            return
        self._scanning = True
        self._scan_btn.setText(S.TS_STOP_BTN)
        self._tree.clear()
        self._files.clear()
        self._bar.setRange(0, 0)  # indeterminate — không biết trước tổng số thư mục
        self._status.setText("")

        self._worker = Worker(treesize_service.scan_tree, target, parent=self)
        self._worker.log.connect(self._status.setText)
        self._worker.done.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def _on_finished(self):
        self._scanning = False
        self._scan_btn.setText(S.TS_SCAN_BTN)
        self._bar.setRange(0, 100)
        self._bar.setValue(100)

    def _on_error(self, tb: str):
        self._status.setText(tb)

    def _on_done(self, result: dict):
        tree = result["tree"]
        summary = S.TS_SUMMARY.format(
            path=tree["path"], size=fmt.human_bytes(tree["size"]),
            files=tree["files"], dirs=result["total_dirs"],
            inaccessible=result["inaccessible"],
        )
        if result["cancelled"]:
            summary = S.TS_CANCELLED + " " + summary
        self._status.setText(summary)

        root_item = self._make_item(tree, parent_size=tree["size"])
        self._tree.addTopLevelItem(root_item)
        root_item.setExpanded(True)

        for f in result["largest_files"]:
            self._files.addTopLevelItem(
                QTreeWidgetItem([fmt.human_bytes(f["size"]), f["path"]])
            )

    def _make_item(self, node: dict, parent_size: int) -> QTreeWidgetItem:
        percent = (node["size"] / parent_size * 100) if parent_size else 0
        name = node["name"]
        if node.get("error"):
            name += S.TS_NO_ACCESS.format(error=node["error"])
        item = QTreeWidgetItem([
            name,
            fmt.human_bytes(node["size"]),
            f"{percent:.0f}%",
            f"{node['files']:,}",
        ])
        item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight)
        item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight)
        item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight)
        item.setData(0, _NODE_ROLE, node)
        if node["children"]:
            item.addChild(QTreeWidgetItem([""]))  # placeholder để hiện mũi tên mở rộng
        return item

    def _tree_menu(self, pos: QPoint):
        item = self._tree.itemAt(pos)
        node = item.data(0, _NODE_ROLE) if item else None
        if not node:
            return
        menu = QMenu(self)
        menu.addAction(S.TS_OPEN_EXPLORER, lambda: self._open_explorer(node["path"]))
        menu.exec(self._tree.viewport().mapToGlobal(pos))

    def _files_menu(self, pos: QPoint):
        item = self._files.itemAt(pos)
        if not item:
            return
        path = item.text(1)
        menu = QMenu(self)
        # File: mở thư mục chứa và bôi đậm file đó trong Explorer
        menu.addAction(
            S.TS_OPEN_EXPLORER,
            lambda: subprocess.Popen(["explorer", "/select,", path]),
        )
        menu.exec(self._files.viewport().mapToGlobal(pos))

    @staticmethod
    def _open_explorer(path: str):
        try:
            os.startfile(path)
        except OSError:
            pass  # thư mục đã bị xóa/không truy cập được sau khi quét

    def _on_expand(self, item: QTreeWidgetItem):
        node = item.data(0, _NODE_ROLE)
        if node is None or item.childCount() != 1 or item.child(0).data(0, _NODE_ROLE) is not None:
            return  # đã load rồi
        item.takeChildren()
        for child in node["children"]:
            item.addChild(self._make_item(child, parent_size=node["size"] or 1))
