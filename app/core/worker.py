"""Worker chạy tác vụ nền trên QThread.

Quy ước với services/: hàm service là hàm thuần Python (không Qt). Nếu hàm khai báo
tham số ``progress_cb`` (nhận int 0-100), ``log_cb`` (nhận str) hoặc ``cancel_event``
(threading.Event — service tự kiểm tra để dừng sớm), Worker tự nối chúng vào
signal/cơ chế tương ứng — service không cần biết gì về Qt.

Worker tự CoInitialize COM trong thread (bắt buộc cho WMI).
"""
import inspect
import threading
import traceback

from PyQt6.QtCore import QThread, pyqtSignal


class Worker(QThread):
    progress = pyqtSignal(int)   # 0-100
    log = pyqtSignal(str)        # dòng log hiển thị realtime
    done = pyqtSignal(object)    # kết quả trả về của hàm service
    error = pyqtSignal(str)      # traceback dạng chuỗi

    def __init__(self, fn, *args, parent=None, **kwargs):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._cancel_event = threading.Event()

    def cancel(self):
        """Yêu cầu dừng sớm — chỉ tác dụng nếu hàm service nhận cancel_event."""
        self._cancel_event.set()

    def run(self):
        import pythoncom  # import trong thread để không bắt buộc khi test ngoài Windows

        pythoncom.CoInitialize()
        try:
            kwargs = dict(self._kwargs)
            params = inspect.signature(self._fn).parameters
            if "progress_cb" in params and "progress_cb" not in kwargs:
                kwargs["progress_cb"] = self.progress.emit
            if "log_cb" in params and "log_cb" not in kwargs:
                kwargs["log_cb"] = self.log.emit
            if "cancel_event" in params and "cancel_event" not in kwargs:
                kwargs["cancel_event"] = self._cancel_event
            result = self._fn(*self._args, **kwargs)
            self.done.emit(result)
        except Exception:
            self.error.emit(traceback.format_exc())
        finally:
            # Giải phóng hết COM object (WMI) trước khi CoUninitialize, tránh
            # "Win32 exception occurred releasing IUnknown" lúc thoát app
            import gc

            gc.collect()
            pythoncom.CoUninitialize()
