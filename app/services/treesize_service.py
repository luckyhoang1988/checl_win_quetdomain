"""Phân tích dung lượng thư mục kiểu TreeSize — thuần Python, không Qt.

- Quét 1 lần bằng os.scandir đệ quy, tính dung lượng CỘNG DỒN từng thư mục.
- Bỏ qua symlink/junction (reparse point) để không bị lặp vô hạn
  (vd các junction "Application Data" trong C:\\Users).
- Thư mục không có quyền đọc: đếm vào inaccessible, không dừng quét.
- Hỗ trợ dừng sớm qua cancel_event (Worker truyền vào) — trả kết quả phần đã quét.

Chạy độc lập để smoke test: python -m app.services.treesize_service [đường_dẫn]
"""
import bisect
import os
import stat
import threading

_REPORT_EVERY = 2000  # báo tiến độ mỗi N thư mục

# Node: {"name", "path", "size", "files", "dirs", "children": [node...], "error": str|None}
# children đã sắp giảm dần theo size. Quét xong trả thêm danh sách file lớn nhất.


def scan_tree(root: str, top_files: int = 50, progress_cb=None, log_cb=None,
              cancel_event: threading.Event | None = None) -> dict:
    root = os.path.abspath(root)
    state = {"dirs": 0, "bytes": 0, "inaccessible": 0, "cancelled": False}
    largest: list[tuple[int, str]] = []  # giữ top N (size, path), nhỏ nhất ở cuối

    def visit(path: str, name: str) -> dict:
        node = {"name": name, "path": path, "size": 0, "files": 0, "dirs": 0,
                "children": [], "error": None}
        if cancel_event is not None and cancel_event.is_set():
            state["cancelled"] = True
            return node
        state["dirs"] += 1
        if log_cb and state["dirs"] % _REPORT_EVERY == 0:
            log_cb(f"Đã quét {state['dirs']:,} thư mục — {state['bytes'] / 1024**3:.1f} GB…")
        try:
            entries = list(os.scandir(path))
        except OSError as exc:
            state["inaccessible"] += 1
            node["error"] = exc.strerror or str(exc)
            return node

        for entry in entries:
            if state["cancelled"]:
                break
            try:
                st = entry.stat(follow_symlinks=False)
                # Bỏ qua mọi reparse point (junction, symlink, OneDrive placeholder dir...)
                if st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    child = visit(entry.path, entry.name)
                    node["children"].append(child)
                    node["size"] += child["size"]
                    node["files"] += child["files"]
                    node["dirs"] += child["dirs"] + 1
                else:
                    node["size"] += st.st_size
                    node["files"] += 1
                    state["bytes"] += st.st_size
                    _push_largest(largest, st.st_size, entry.path, top_files)
            except OSError:
                state["inaccessible"] += 1
                continue
        node["children"].sort(key=lambda c: c["size"], reverse=True)
        return node

    if log_cb:
        log_cb(f"Bắt đầu quét {root}…")
    tree = visit(root, root)
    if progress_cb:
        progress_cb(100)
    if log_cb:
        log_cb("Đã dừng theo yêu cầu." if state["cancelled"] else "Quét xong.")
    return {
        "tree": tree,
        "largest_files": [{"path": p, "size": s} for s, p in largest],
        "total_dirs": state["dirs"],
        "inaccessible": state["inaccessible"],
        "cancelled": state["cancelled"],
    }


def _push_largest(largest: list, size: int, path: str, limit: int):
    """Giữ danh sách top-N file lớn nhất, sắp giảm dần."""
    if len(largest) >= limit and size <= largest[-1][0]:
        return
    # bisect trên key âm để giữ thứ tự giảm dần
    keys = [-s for s, _ in largest]
    idx = bisect.bisect_right(keys, -size)
    largest.insert(idx, (size, path))
    if len(largest) > limit:
        largest.pop()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    target = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("TEMP", ".")
    res = scan_tree(target, log_cb=print)
    tree = res["tree"]
    print(f"\n{tree['path']}: {tree['size'] / 1024**3:.2f} GB, {tree['files']:,} file, "
          f"{res['total_dirs']:,} thư mục ({res['inaccessible']} không đọc được)")
    for child in tree["children"][:10]:
        print(f"  {child['size'] / 1024**2:10.1f} MB  {child['name']}")
    print("\nTop 10 file lớn nhất:")
    for f in res["largest_files"][:10]:
        print(f"  {f['size'] / 1024**2:10.1f} MB  {f['path']}")
