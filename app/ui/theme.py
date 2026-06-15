"""Dark theme đơn giản bằng QSS cho toàn app."""

DARK_QSS = """
* { font-family: "Segoe UI"; font-size: 10.5pt; }

QMainWindow, QWidget { background: #1e222a; color: #d8dee9; }

/* Sidebar */
QListWidget#sidebar {
    background: #161a21;
    border: none;
    padding-top: 8px;
    outline: none;
}
QListWidget#sidebar::item {
    padding: 12px 16px;
    border-radius: 6px;
    margin: 2px 8px;
}
QListWidget#sidebar::item:selected { background: #2e7dd1; color: white; }
QListWidget#sidebar::item:hover:!selected { background: #232936; }

QLabel#pageTitle { font-size: 16pt; font-weight: 600; color: #eceff4; }
QLabel#muted { color: #7b8497; }
QLabel#adminWarn { color: #ebcb8b; }

QPushButton {
    background: #2e7dd1;
    color: white;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
}
QPushButton:hover { background: #3b8ae0; }
QPushButton:pressed { background: #2569b3; }
QPushButton:disabled { background: #3b4252; color: #7b8497; }

QProgressBar {
    background: #161a21;
    border: 1px solid #3b4252;
    border-radius: 6px;
    text-align: center;
    color: #d8dee9;
    height: 18px;
}
QProgressBar::chunk { background: #2e7dd1; border-radius: 5px; }

QPlainTextEdit, QTextEdit {
    background: #14171d;
    border: 1px solid #3b4252;
    border-radius: 6px;
    font-family: Consolas, monospace;
}

QStatusBar { background: #161a21; color: #7b8497; }

/* Nút Fix trong bảng Chẩn đoán sâu */
QPushButton#fixBtn {
    background: #bf7c1a;
    color: white;
    border: none;
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 9.5pt;
}
QPushButton#fixBtn:hover { background: #d48f26; }
QPushButton#fixBtn:pressed { background: #a06414; }
QPushButton#fixBtn:disabled { background: #3b4252; color: #7b8497; }
"""
