"""PFVN Windows Health & Repair Tool — entry point.

Chạy bình thường: tự xin quyền Administrator (UAC) rồi mở UI.
Tham số:
  --no-elevate  bỏ qua bước xin quyền admin (dev/test; các tính năng repair sẽ báo thiếu quyền)
  --smoke       mở cửa sổ 2 giây rồi tự thoát (smoke test tự động)
"""
import argparse
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="PFVN Windows Health & Repair Tool")
    parser.add_argument("--no-elevate", action="store_true", help="không xin quyền admin")
    parser.add_argument("--smoke", action="store_true", help="mở 2s rồi thoát (test)")
    args = parser.parse_args()

    from app.core import elevation

    if not args.no_elevate and not elevation.is_admin():
        if elevation.relaunch_as_admin(extra_args=sys.argv[1:]):
            return 0
        # Người dùng từ chối UAC: vẫn cho chạy, tính năng cần admin sẽ tự báo.

    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow
    from app.ui.theme import DARK_QSS

    qapp = QApplication(sys.argv)
    qapp.setApplicationName("PFVN Check Win")
    qapp.setStyleSheet(DARK_QSS)
    # Chạy từ source: <repo>/assets; đóng gói PyInstaller: _internal/assets (cùng gốc main.py)
    icon_path = Path(__file__).resolve().parent / "assets" / "checkwin.ico"
    if icon_path.exists():
        qapp.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow(is_admin=elevation.is_admin())
    window.show()

    if args.smoke:
        # close() (không phải quit()) để đi qua closeEvent — đợi worker dừng an toàn
        QTimer.singleShot(2000, window.close)

    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main())
