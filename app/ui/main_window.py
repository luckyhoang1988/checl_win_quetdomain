"""Cửa sổ chính: sidebar trái + QStackedWidget chứa các trang chức năng."""
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from app import strings_vi as S
from app.core.worker import Worker
from app.ui.pages.cleaner import CleanerPage
from app.ui.pages.dashboard import DashboardPage
from app.ui.pages.diagnostics import DiagnosticsPage
from app.ui.pages.domain_scan import DomainScanPage
from app.ui.pages.health import HealthPage
from app.ui.pages.license import LicensePage
from app.ui.pages.network import NetworkPage
from app.ui.pages.repair import RepairPage
from app.ui.pages.security import SecurityPage
from app.ui.pages.startup import StartupPage
from app.ui.pages.treesize import TreeSizePage


class MainWindow(QMainWindow):
    def __init__(self, is_admin: bool = False):
        super().__init__()
        self.setWindowTitle(S.APP_TITLE)
        self.resize(1080, 700)

        sidebar = QListWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sidebar.setIconSize(QSize(20, 20))

        pages = QStackedWidget()

        nav = [
            (S.NAV_DASHBOARD, DashboardPage()),
            (S.NAV_HEALTH, HealthPage()),
            (S.NAV_DIAGNOSTICS, DiagnosticsPage()),
            (S.NAV_SECURITY, SecurityPage()),
            (S.NAV_LICENSE, LicensePage()),
            (S.NAV_DOMAIN, DomainScanPage()),
            (S.NAV_CLEANER, CleanerPage()),
            (S.NAV_TREESIZE, TreeSizePage()),
            (S.NAV_STARTUP, StartupPage()),
            (S.NAV_REPAIR, RepairPage()),
            (S.NAV_NETWORK, NetworkPage()),
        ]
        for label, page in nav:
            sidebar.addItem(label)
            pages.addWidget(page)

        sidebar.currentRowChanged.connect(pages.setCurrentIndex)
        sidebar.setCurrentRow(0)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(pages, 1)
        self.setCentralWidget(central)

        badge = QLabel(S.ADMIN_BADGE_OK if is_admin else S.ADMIN_BADGE_MISSING)
        if not is_admin:
            badge.setObjectName("adminWarn")
        self.statusBar().addPermanentWidget(badge)

    def closeEvent(self, event):
        # QThread bị hủy khi đang chạy → crash 0xC0000409. Đóng app phải đợi
        # các worker dừng: yêu cầu cancel, chờ ngắn, cùng lắm mới terminate.
        for worker in self.findChildren(Worker):
            if worker.isRunning():
                worker.cancel()
                if not worker.wait(3000):
                    worker.terminate()
                    worker.wait(1000)
        event.accept()
