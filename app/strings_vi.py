"""Toàn bộ chuỗi hiển thị tiếng Việt — tập trung 1 chỗ để sau này dễ i18n."""

APP_TITLE = "PFVN Check Win — Kiểm tra & Sửa lỗi Windows"

NAV_DASHBOARD = "🖥️  Tổng quan"
NAV_HEALTH = "❤️  Sức khỏe"
NAV_DIAGNOSTICS = "🩺  Chẩn đoán sâu"
NAV_SECURITY = "🛡️  Bảo mật"
NAV_CLEANER = "🧹  Dọn rác"
NAV_TREESIZE = "📊  Dung lượng"
NAV_STARTUP = "🚀  Khởi động & PM"
NAV_REPAIR = "🔧  Sửa lỗi Windows"
NAV_NETWORK = "🌐  Mạng"
NAV_LICENSE = "🔑  Bản quyền"
NAV_DOMAIN = "🏢  Quét domain"

ADMIN_BADGE_OK = "Quyền: Administrator ✓"
ADMIN_BADGE_MISSING = "⚠ Đang chạy KHÔNG có quyền admin — tính năng Sửa lỗi sẽ bị hạn chế"

# Dashboard
DASH_LOADING = "Đang thu thập thông tin máy…"
DASH_REFRESH = "🔄 Làm mới"
DASH_HOSTNAME = "Tên máy"
DASH_USER = "Người dùng"
DASH_OS = "Hệ điều hành"
DASH_UPTIME = "Thời gian bật máy"
DASH_CPU = "CPU"
DASH_RAM = "RAM"
DASH_DISKS = "Ổ đĩa"
DASH_LICENSE = "Bản quyền"

# Health Check
HEALTH_SCAN_BTN = "▶ Quét ngay"
HEALTH_SCANNING = "Đang quét…"
HEALTH_COL_ITEM = "Hạng mục"
HEALTH_COL_STATUS = "Trạng thái"
HEALTH_COL_DETAIL = "Chi tiết"
HEALTH_OVERALL = {"good": "🟢 TỐT", "warning": "🟡 CẢNH BÁO", "critical": "🔴 NGUY HIỂM", "info": "ℹ️"}
HEALTH_STATUS = {"good": "🟢 Tốt", "warning": "🟡 Cảnh báo", "critical": "🔴 Nguy hiểm", "info": "ℹ️"}
HEALTH_LAST_SCAN = "Lần quét trước: {ts} — {status}"
HEALTH_NO_HISTORY = "Chưa có lịch sử quét."
HEALTH_ERROR = "Quét lỗi:\n{error}"

# Junk Cleaner
CLEAN_SCAN_BTN = "🔍 Quét rác"
CLEAN_SCANNING = "Đang quét…"
CLEAN_CLEAN_BTN = "🧹 Dọn các mục đã chọn"
CLEAN_CLEANING = "Đang dọn…"
CLEAN_COL_ITEM = "Mục"
CLEAN_COL_SIZE = "Dung lượng"
CLEAN_COL_FILES = "Số file"
CLEAN_COL_NOTE = "Ghi chú"
CLEAN_HINT = "Quét trước, xem kỹ rồi tick chọn mục muốn dọn. Mục nhạy cảm mặc định không tick."
CLEAN_CONFIRM_TITLE = "Xác nhận dọn rác"
CLEAN_CONFIRM = "Sẽ xóa vĩnh viễn {size} ({count} mục đã chọn). Tiếp tục?"
CLEAN_DONE = "✅ Đã giải phóng {size}. Bỏ qua {skipped} file đang bị khóa."
CLEAN_ERROR = "Dọn lỗi:\n{error}"
CLEAN_NOTHING = "Chưa chọn mục nào."

# TreeSize (phân tích dung lượng)
TS_SCAN_BTN = "▶ Quét"
TS_STOP_BTN = "⏹ Dừng"
TS_PICK_BTN = "📂 Chọn thư mục…"
TS_PICK_TITLE = "Chọn thư mục cần phân tích"
TS_TAB_TREE = "Cây thư mục"
TS_TAB_FILES = "File lớn nhất"
TS_COL_NAME = "Tên"
TS_COL_SIZE = "Dung lượng"
TS_COL_PERCENT = "%"
TS_COL_FILES = "Số file"
TS_COL_PATH = "Đường dẫn"
TS_SUMMARY = "{path} — {size}, {files:,} file, {dirs:,} thư mục ({inaccessible} không đọc được)"
TS_CANCELLED = "⏹ Đã dừng — kết quả bên dưới là phần đã quét được."
TS_NO_ACCESS = " (không đọc được: {error})"
TS_OPEN_EXPLORER = "📂 Mở trong Explorer"

# Windows Repair
REPAIR_RUN_BTN = "▶ Chạy kiểm tra (SFC + DISM + CHKDSK)"
REPAIR_RUNNING = "Đang chạy… có thể mất 10-30 phút"
REPAIR_RESTORE_BTN = "🩹 Sửa kho component (DISM RestoreHealth)"
REPAIR_NEED_ADMIN = "⚠ Cần quyền Administrator — mở lại app và chấp nhận UAC."
REPAIR_STATUS = {"PASS": "✅ PASS", "WARNING": "🟡 WARNING", "FAIL": "🔴 FAIL", "SKIPPED": "⏭ SKIPPED"}
REPAIR_LOG_SAVED = "Log đã lưu: {path}"
REPAIR_ERROR = "Lỗi:\n{error}"

# License (bản quyền Windows)
LICENSE_CHECK_BTN = "▶ Kiểm tra bản quyền"
LICENSE_CHECKING = "Đang kiểm tra…"
LICENSE_VERDICT = {
    "genuine": "🟢 Windows bản quyền",
    "pirated": "🔴 Key lậu / crack",
    "suspect": "🟡 Nghi vấn — cần xác minh",
    "unactivated": "🟡 Chưa kích hoạt",
}
LICENSE_EDITION = "Phiên bản Windows"
LICENSE_STATUS = "Trạng thái kích hoạt"
LICENSE_CHANNEL = "Kênh key"
LICENSE_PARTIAL_KEY = "Key (5 ký tự cuối)"
LICENSE_BIOS_KEY = "Key OEM trong BIOS"
LICENSE_BIOS_KEY_YES = "Có — {masked} ({desc})"
LICENSE_BIOS_KEY_NO = "Không có"
LICENSE_KMS_HOST = "KMS server"
LICENSE_GRACE = "Hạn gia hạn còn lại"
LICENSE_GRACE_DAYS = "{days} ngày ({minutes:,} phút)"
LICENSE_ACTIVATE_BTN = "🔓 Kích hoạt bằng key trong BIOS"
LICENSE_ACTIVATING = "Đang kích hoạt…"
LICENSE_ACTIVATE_NEED_ADMIN = "⚠ Cần quyền Administrator để kích hoạt — mở lại app, chấp nhận UAC."
LICENSE_ACTIVATE_NO_KEY = "Bấm Kiểm tra trước; nút kích hoạt chỉ bật khi tìm thấy key OEM dùng được."
LICENSE_ACTIVATE_CONFIRM_TITLE = "Xác nhận kích hoạt Windows"
LICENSE_ACTIVATE_CONFIRM = ("Sẽ cài key OEM gốc trong BIOS rồi kích hoạt Windows "
                            "(slmgr /ipk + /ato). Thao tác này THAY key đang dùng và cần Internet. "
                            "Tiếp tục?")
LICENSE_ACTIVATE_OK = "✅ Kích hoạt thành công — kênh {channel}, {status}"
LICENSE_ACTIVATE_FAIL = ("🔴 Chưa kích hoạt được — {status}. Xem log bên dưới "
                         "(kiểm tra Internet, hoặc edition không khớp key OEM).")
LICENSE_OEM_TITLE = "🔑 Key đi theo máy (OEM trong BIOS/UEFI)"
LICENSE_OEM_ICON = {"none": "⚪", "in_use": "🟢", "usable": "🟢", "mismatch": "🟡"}
LICENSE_OEM_RECOMMEND = "💡 Cách kích hoạt: {recommend}"
LICENSE_TRACES_TITLE = "Dấu vết tool crack phát hiện được:"
LICENSE_NO_TRACES = "Không tìm thấy dấu vết tool crack."
LICENSE_REASONS_TITLE = "Lý do kết luận:"
LICENSE_HWID_NOTE = ("ℹ️ Giới hạn: máy crack bằng HWID (digital license giả) không phân biệt "
                     "được với Digital License thật — chỉ phát hiện được nếu còn dấu vết tool.")
LICENSE_LAST_CHECK = "Lần kiểm tra trước: {ts} — {verdict}"
LICENSE_NO_HISTORY = "Chưa có lịch sử kiểm tra."
LICENSE_ERROR = "Kiểm tra lỗi:\n{error}"

# Bản quyền Microsoft Office (section trong trang Bản quyền)
OFFICE_SECTION_TITLE = "📄 Bản quyền Microsoft Office"
OFFICE_VERDICT = {
    "genuine": "🟢 Bản quyền",
    "pirated": "🔴 Key lậu / crack",
    "suspect": "🟡 Nghi vấn",
    "unactivated": "🟡 Chưa kích hoạt",
    "not_installed": "⚪ Không cài Office",
}
OFFICE_NOT_INSTALLED = "⚪ Máy không cài Microsoft Office."
OFFICE_INSTALLED_FMT = "Đã cài: {name} {platform} — build {version}"
OFFICE_TABLE_HEADERS = ["Sản phẩm", "Trạng thái", "Kênh key", "Key (5 cuối)", "KMS server"]
OFFICE_VNEXT = "License M365 theo tài khoản (vNext): {detail}"
OFFICE_TRACES_TITLE = "Dấu vết crack Office:"
OFFICE_NO_TRACES = "Không tìm thấy dấu vết crack Office."
OFFICE_REASONS_TITLE = "Lý do kết luận (Office):"
OFFICE_NO_SPP = "Không có key Office nào đăng ký trong hệ thống licensing."
OFFICE_LAST_CHECK = "Office lần trước: {ts} — {verdict}"

# Quét domain (bản quyền Windows + Office toàn công ty qua WinRM)
DOMAIN_HINT = ("Quét toàn bộ máy trong Active Directory qua WinRM: phiên bản Windows và tình "
               "trạng bản quyền Windows/Office từng máy. Tài khoản chỉ giữ trong bộ nhớ phiên "
               "này — KHÔNG lưu xuống đĩa. Máy chưa bật WinRM sẽ báo 'Lỗi WinRM'.")
DOMAIN_FIELD_DOMAIN = "Domain"
DOMAIN_FIELD_SITE = "Site / OU"
DOMAIN_SITE_ALL = "(Toàn bộ domain)"
DOMAIN_SITE_LOAD_BTN = "↻ Tải danh sách OU"
DOMAIN_SITE_LOADING = "Đang tải OU…"
DOMAIN_SITE_HINT = "Chọn OU gốc của site (vd BPVN超盈, ZPVN质品) hoặc dán DN của OU bất kỳ."
DOMAIN_SITE_LOADED = "Đã tải {count} OU gốc."
DOMAIN_FIELD_USER = "Tài khoản"
DOMAIN_USER_PLACEHOLDER = "PFVN\\user hoặc user@domain — để trống = user hiện tại"
DOMAIN_FIELD_PASS = "Mật khẩu"
DOMAIN_FIELD_STALE = "Bỏ qua máy không đăng nhập quá (ngày)"
DOMAIN_FIELD_FILTER = "Lọc tên máy"
DOMAIN_FILTER_PLACEHOLDER = "để trống = tất cả; hỗ trợ * (vd VN-IT*)"
DOMAIN_SCAN_BTN = "▶ Quét domain"
DOMAIN_SCANNING = "Đang quét…"
DOMAIN_CANCEL_BTN = "⏹ Dừng"
DOMAIN_EXPORT_BTN = "📤 Xuất CSV"
DOMAIN_EXPORT_TITLE = "Lưu kết quả quét domain"
DOMAIN_EXPORT_DONE = "✅ Đã xuất {count} máy ra: {path}"
DOMAIN_COLS = ["Máy", "Hệ điều hành", "Build", "Kênh", "Windows", "Office",
               "BQ Office", "KMS host", "Ghi chú"]
DOMAIN_VERDICT = {
    "genuine": "🟢 Bản quyền",
    "pirated": "🔴 Key lậu / crack",
    "suspect": "🟡 Nghi vấn",
    "unactivated": "🟡 Chưa kích hoạt",
    "not_installed": "⚪ Không cài",
    "offline": "⚫ Offline",
    "winrm_failed": "⚪ Lỗi WinRM",
}
DOMAIN_SUMMARY = ("Windows — tổng {total}: 🟢 {genuine} · 🔴 {pirated} lậu · 🟡 {suspect} nghi vấn "
                  "· 🟡 {unactivated} chưa KH · ⚫ {offline} offline · ⚪ {winrm_failed} lỗi WinRM\n"
                  "Office — 🟢 {office_genuine} · 🔴 {office_pirated} lậu · 🟡 {office_suspect} "
                  "nghi vấn · 🟡 {office_unactivated} chưa KH · ⚪ {office_not_installed} không cài")
DOMAIN_LAST_SCAN = "Lần quét trước: {ts} — domain {domain}{site}"
DOMAIN_NO_HISTORY = "Chưa có lịch sử quét domain."
DOMAIN_NEED_DOMAIN = "Chưa nhập domain."
DOMAIN_NEED_PASS = "Đã nhập tài khoản thì phải nhập mật khẩu."
DOMAIN_PARTIAL = "⚠ Đã dừng giữa chừng — kết quả chỉ gồm {done}/{total} máy."
DOMAIN_ERROR = "Quét lỗi:\n{error}"

# Chẩn đoán sâu (Event Log + BSOD + Driver)
DIAG_SCAN_BTN = "▶ Chẩn đoán ngay"
DIAG_SCANNING = "Đang chẩn đoán… (đọc Event Log có thể mất 1-2 phút)"
DIAG_HINT = "Quét Event Log 7 ngày, BSOD/minidump và thiết bị lỗi trong Device Manager."
DIAG_LOG_TITLE = "Chi tiết sự kiện gốc:"

# Fix sau chẩn đoán
DIAG_FIX_BTN               = "🔧 Fix"
DIAG_FIX_CONFIRM_TITLE      = "Xác nhận sửa lỗi"
DIAG_FIX_DISK_CONFIRM       = (
    "Lên lịch CHKDSK /f cho: {drives}\n\n"
    "⚠ Ổ hệ thống (C:) sẽ được quét và sửa lúc khởi động lại máy.\n"
    "Dữ liệu KHÔNG bị mất. Tiếp tục?"
)
DIAG_FIX_SERVICES_CONFIRM   = (
    "Restart các service bị crash: {names}\n\n"
    "Mạng / in ấn có thể gián đoạn vài giây. Tiếp tục?"
)
DIAG_FIX_SHUTDOWN_CONFIRM   = (
    "Tắt Fast Startup để giảm rủi ro shutdown bất thường?\n\n"
    "Máy sẽ khởi động chậm hơn vài giây nhưng ổn định hơn.\n"
    "Có thể bật lại trong Power Options. Tiếp tục?"
)
DIAG_FIX_BSOD_CONFIRM       = (
    "Chạy SFC + DISM ScanHealth để kiểm tra và sửa file hệ thống?\n\n"
    "⏱ Có thể mất 10–30 phút. Không tắt máy trong lúc chạy. Tiếp tục?"
)
DIAG_FIX_DEVMGMT_CONFIRM    = (
    "Mở Device Manager để xem và cài lại driver thủ công?\n\n"
    "Tìm thiết bị có dấu ❗ rồi chuột phải → Update driver. Tiếp tục?"
)
DIAG_FIX_APPCRASH_TITLE     = "Gợi ý sửa lỗi App crash"
DIAG_FIX_APPCRASH_INFO      = (
    "Các ứng dụng crash lặp lại:\n  {apps}\n\n"
    "💡 Gợi ý:\n"
    "  • Gỡ cài đặt rồi cài lại từ nguồn chính thức\n"
    "  • Cập nhật lên phiên bản mới nhất\n"
    "  • Kiểm tra RAM (trang Sức khỏe → SMART)"
)
DIAG_FIX_DONE               = "✅ Fix hoàn tất: {action}"
DIAG_FIX_NEED_ADMIN         = "⚠ Fix này cần quyền Administrator — mở lại app và chấp nhận UAC."
DIAG_FIX_ERROR              = "❌ Fix lỗi:\n{error}"
DIAG_FIX_REBOOT_NOTE        = "ℹ️ Đã lên lịch CHKDSK — sẽ chạy tự động khi khởi động lại máy."
DIAG_FIX_FAST_STARTUP_OFF   = "✅ Đã tắt Fast Startup thành công."
DIAG_FIX_RUNNING            = "Đang chạy Fix: {action}…"

# Bảo mật
SEC_SCAN_BTN = "▶ Kiểm tra bảo mật"
SEC_SCANNING = "Đang kiểm tra…"
SEC_HINT = "Kiểm tra Defender, Firewall, BitLocker, SMBv1, RDP, UAC, tài khoản admin, Windows Update."

# Khởi động & Phần mềm
SU_TAB_STARTUP = "Khởi động cùng Windows"
SU_TAB_SOFTWARE = "Phần mềm đã cài"
SU_REFRESH_BTN = "🔄 Làm mới"
SU_LOADING = "Đang tải danh sách…"
SU_COL_ENABLED = "Trạng thái"
SU_COL_NAME = "Tên"
SU_COL_COMMAND = "Lệnh chạy"
SU_COL_LOCATION = "Vị trí"
SU_COL_KIND = "Loại"
SU_KIND = {"registry": "Registry", "folder": "Thư mục Startup", "task": "Task Scheduler"}
SU_ENABLED = "🟢 Đang bật"
SU_DISABLED = "⚫ Đã tắt"
SU_DISABLE_BTN = "⛔ Tắt mục đã chọn"
SU_ENABLE_BTN = "✅ Bật lại mục đã chọn"
SU_CONFIRM_TITLE = "Xác nhận"
SU_CONFIRM_DISABLE = ("Tắt khởi động cùng Windows: {name}?\n"
                      "Chương trình KHÔNG bị xóa — có thể bật lại bất cứ lúc nào.")
SU_CONFIRM_ENABLE = "Bật lại khởi động cùng Windows: {name}?"
SU_DONE = "✅ Đã {action}: {name}"
SU_ACTION_DISABLE = "tắt"
SU_ACTION_ENABLE = "bật lại"
SU_CANT_TOGGLE = "Mục này chỉ xem — chưa hỗ trợ bật/tắt (task hệ thống/RunOnce)."
SU_HINT = ("Tắt bớt chương trình khởi động giúp máy mở nhanh hơn. "
           "Dùng đúng cơ chế của Task Manager — an toàn, bật lại được.")
SU_ERROR = "Lỗi:\n{error}"

SW_SEARCH_PLACEHOLDER = "🔍 Tìm theo tên / nhà phát hành…"
SW_COL_NAME = "Tên phần mềm"
SW_COL_VERSION = "Phiên bản"
SW_COL_PUBLISHER = "Nhà phát hành"
SW_COL_DATE = "Ngày cài"
SW_COL_SIZE = "Dung lượng"
SW_EXPORT_BTN = "📤 Xuất CSV"
SW_EXPORT_TITLE = "Lưu danh sách phần mềm"
SW_EXPORT_DONE = "✅ Đã xuất {count} phần mềm ra: {path}"
SW_COUNT = "{count} phần mềm"

# Network
NET_DIAG_BTN = "▶ Chẩn đoán mạng"
NET_DIAGNOSING = "Đang chẩn đoán…"
NET_FIX_FLUSHDNS = "Xóa cache DNS (flushdns)"
NET_FIX_RENEW = "Xin lại IP (release/renew)"
NET_FIX_WINSOCK = "Reset Winsock (cần khởi động lại)"
NET_CONFIRM_TITLE = "Xác nhận sửa mạng"
NET_CONFIRM = "Chạy: {action}?\nMạng có thể gián đoạn vài giây."
NET_CONFIRM_REBOOT = "Chạy: {action}?\n⚠ Cần KHỞI ĐỘNG LẠI máy sau khi chạy. Mạng sẽ gián đoạn."
NET_OK = "✓"
NET_BAD = "✗"
NET_DONE = "Đã chạy xong: {action} (exit {rc})"
