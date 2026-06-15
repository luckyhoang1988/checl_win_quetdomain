"""Chẩn đoán mạng theo chuỗi: adapter → gateway → internet → DNS, sau đó đo chất
lượng gateway, check hạ tầng PFVN (NAS/RADIUS/NTP) và thông tin Wi-Fi — không Qt.

Kết luận điểm đứt ở tầng thấp nhất bị lỗi. Các hàm fix_* chỉ chạy lệnh chuẩn của
Windows, trả (returncode, output) — UI phải confirm trước khi gọi.

Đo ping qua PowerShell Test-Connection (số liệu là property, không phụ thuộc ngôn
ngữ OS — KHÔNG parse text ping.exe vì bị localize tiếng Việt).

Chạy độc lập để smoke test: python -m app.services.network_service
"""
import json
import re
import socket

import psutil

from app.core import db, ps, runner

OK, BAD, SKIP, WARN, NOTE = "ok", "bad", "skip", "warn", "info"

# Hạ tầng nội bộ PFVN — override được qua setting "pfvn_targets" trong DB
DEFAULT_PFVN_TARGETS = [
    {"key": "nas", "label": "NAS Synology", "host": "10.0.193.230", "tcp_port": 445},
    {"key": "radius", "label": "RADIUS/NPS", "host": "10.0.193.253", "tcp_port": None},
    {"key": "ntp", "label": "NTP nội bộ", "host": "10.0.193.242", "tcp_port": None},
]


def pfvn_targets() -> list[dict]:
    return db.get_setting("pfvn_targets", DEFAULT_PFVN_TARGETS)


def _default_gateway() -> str | None:
    ps = ("(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | "
          "Sort-Object RouteMetric | Select-Object -First 1).NextHop")
    try:
        rc, out = runner.run_command(["powershell", "-NoProfile", "-Command", ps], timeout=30)
        gw = out.strip().splitlines()[-1].strip() if out.strip() else None
        return gw if gw and gw != "0.0.0.0" else None
    except Exception:
        return None


def _ping(host: str, count: int = 2) -> bool:
    try:
        rc, _ = runner.run_command(
            ["ping", "-n", str(count), "-w", "1500", host], timeout=30
        )
        return rc == 0
    except Exception:
        return False


def _dns_ok(name: str = "www.google.com") -> bool:
    try:
        socket.getaddrinfo(name, 443)
        return True
    except OSError:
        return False


def _ping_stats_many(hosts: list[str], count: int = 10) -> dict[str, dict]:
    """Ping nhiều host SONG SONG (Test-Connection -AsJob), trả
    {host: {sent, recv, loss_pct, avg_ms, max_ms}}. Host lỗi hoàn toàn → recv=0."""
    if not hosts:
        return {}
    host_array = ",".join(f"'{h}'" for h in hosts)
    script = (
        f"$ts = @({host_array}); "
        f"$jobs = foreach($t in $ts) {{ Test-Connection $t -Count {count} -AsJob }}; "
        f"$null = Wait-Job $jobs -Timeout {count * 2 + 20}; "
        "$out = for($i = 0; $i -lt $ts.Count; $i++) { "
        "  $rep = @(Receive-Job $jobs[$i] -ErrorAction SilentlyContinue | "
        "          Where-Object {$_.StatusCode -eq 0}); "
        "  $avg = 0; $max = 0; "
        "  if($rep.Count -gt 0) { "
        "    $avg = [math]::Round(($rep | Measure-Object ResponseTime -Average).Average, 1); "
        "    $max = ($rep | Measure-Object ResponseTime -Maximum).Maximum }; "
        f"  [pscustomobject]@{{host=$ts[$i]; sent={count}; recv=$rep.Count; avg=$avg; max=$max}} "
        "}; @($out) | ConvertTo-Json -Compress"
    )
    data, _ = ps.run_ps_json(script, timeout=count * 3 + 60)
    if isinstance(data, dict):
        data = [data]
    stats = {}
    for row in data or []:
        sent = row.get("sent") or 1
        recv = row.get("recv") or 0
        stats[row.get("host", "")] = {
            "sent": sent, "recv": recv,
            "loss_pct": round((sent - recv) * 100 / sent),
            "avg_ms": row.get("avg") or 0,
            "max_ms": row.get("max") or 0,
        }
    return stats


def _tcp_check(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _wifi_info() -> dict | None:
    """Đọc netsh wlan show interfaces. Trả None nếu máy không có Wi-Fi.
    Output bị localize → chỉ bám vào từ khóa không bị dịch (SSID, %, GHz)."""
    try:
        rc, out = runner.run_command(["netsh", "wlan", "show", "interfaces"], timeout=30)
    except Exception:
        return None
    if rc != 0:
        return None
    ssid = signal = band = None
    for line in out.splitlines():
        stripped = line.strip()
        # "SSID : tên-mạng" — tránh khớp "BSSID"
        m = re.match(r"^SSID\s*:\s*(.+)$", stripped)
        if m and ssid is None:
            ssid = m.group(1).strip()
        if signal is None:
            m_sig = re.search(r":\s*(\d{1,3})\s*%\s*$", stripped)
            if m_sig:
                signal = int(m_sig.group(1))
        if band is None:
            m_band = re.search(r":\s*([\d.,]+\s*GHz)", stripped)
            if m_band:
                band = m_band.group(1)
    if ssid is None and signal is None:
        # Có adapter WLAN nhưng chưa kết nối, hoặc không có dòng SSID
        return {"connected": False} if "SSID" not in out else None
    return {"connected": True, "ssid": ssid, "signal_pct": signal, "band": band}


def diagnose(progress_cb=None, log_cb=None) -> dict:
    steps: list[dict] = []

    def report(pct, msg):
        if progress_cb:
            progress_cb(pct)
        if log_cb:
            log_cb(msg)

    # 1. Adapter có IP
    report(10, "Kiểm tra card mạng…")
    up_ifaces = {n for n, s in psutil.net_if_stats().items() if s.isup}
    addrs = []
    for name, addr_list in psutil.net_if_addrs().items():
        if name not in up_ifaces or name.lower().startswith("loopback"):
            continue
        for a in addr_list:
            if a.family == socket.AF_INET and not a.address.startswith("169.254."):
                addrs.append(f"{name}: {a.address}")
    has_ip = bool(addrs)
    steps.append({"key": "adapter", "label": "Card mạng có IP",
                  "status": OK if has_ip else BAD,
                  "detail": "; ".join(addrs) if addrs else
                            "Không có IP hợp lệ (rút cáp? DHCP lỗi? IP 169.254 = không xin được DHCP)"})

    # 2. Gateway
    report(25, "Tìm và ping gateway…")
    gw = _default_gateway() if has_ip else None
    if not has_ip:
        steps.append({"key": "gateway", "label": "Gateway", "status": SKIP, "detail": "Bỏ qua — chưa có IP"})
        gw_ok = False
    elif not gw:
        steps.append({"key": "gateway", "label": "Gateway", "status": BAD,
                      "detail": "Không tìm thấy default gateway (thiếu default route)"})
        gw_ok = False
    else:
        gw_ok = _ping(gw)
        steps.append({"key": "gateway", "label": f"Ping gateway {gw}",
                      "status": OK if gw_ok else BAD,
                      "detail": "Trả lời bình thường" if gw_ok else
                                "Không trả lời — kiểm tra dây/wifi, switch, hoặc gateway chặn ICMP"})

    # 3. Internet (IP thuần — không phụ thuộc DNS)
    report(40, "Ping Internet (8.8.8.8)…")
    if gw_ok:
        inet_ok = _ping("8.8.8.8")
        steps.append({"key": "internet", "label": "Internet (ping 8.8.8.8)",
                      "status": OK if inet_ok else BAD,
                      "detail": "Ra Internet bình thường" if inet_ok else
                                "Không ra được Internet — kiểm tra firewall/nhà mạng"})
    else:
        inet_ok = False
        steps.append({"key": "internet", "label": "Internet (ping 8.8.8.8)",
                      "status": SKIP, "detail": "Bỏ qua — gateway chưa thông"})

    # 4. DNS
    report(55, "Kiểm tra phân giải DNS…")
    if inet_ok:
        dns_ok = _dns_ok()
        steps.append({"key": "dns", "label": "DNS (www.google.com)",
                      "status": OK if dns_ok else BAD,
                      "detail": "Phân giải tên miền OK" if dns_ok else
                                "Internet thông nhưng DNS lỗi — thử flushdns hoặc đổi DNS server"})
    else:
        dns_ok = False
        steps.append({"key": "dns", "label": "DNS", "status": SKIP, "detail": "Bỏ qua — Internet chưa thông"})

    # 5+6. Đo chất lượng gateway + hạ tầng PFVN (ping song song 1 lượt)
    targets = pfvn_targets()
    pfvn_down: list[str] = []
    if gw_ok and gw:
        report(65, "Đo chất lượng kết nối (10 gói ping, chạy song song)…")
        hosts = [gw] + [t["host"] for t in targets]
        stats = _ping_stats_many(hosts, count=10)

        # Chất lượng gateway
        st = stats.get(gw)
        if st:
            quality_detail = (f"10 gói: mất {st['loss_pct']}%, "
                              f"avg {st['avg_ms']}ms, max {st['max_ms']}ms")
            if st["loss_pct"] >= 20:
                q_status, extra = BAD, " — mạng nội bộ rất kém, kiểm tra dây/wifi/switch"
            elif st["loss_pct"] > 0 or st["avg_ms"] >= 100:
                q_status, extra = WARN, " — có dấu hiệu chập chờn"
            else:
                q_status, extra = OK, ""
            steps.append({"key": "gw_quality", "label": f"Chất lượng gateway {gw}",
                          "status": q_status, "detail": quality_detail + extra})

        # Hạ tầng PFVN
        report(80, "Kiểm tra hạ tầng PFVN (NAS/RADIUS/NTP)…")
        for t in targets:
            st = stats.get(t["host"])
            alive = bool(st and st["recv"] > 0)
            port = t.get("tcp_port")
            if not alive:
                pfvn_down.append(t["label"])
                steps.append({"key": f"pfvn_{t['key']}",
                              "label": f"{t['label']} ({t['host']})", "status": BAD,
                              "detail": "Không trả lời ping — server tắt hoặc bị chặn từ VLAN này"})
                continue
            detail = (f"Ping OK — mất {st['loss_pct']}%, avg {st['avg_ms']}ms"
                      if st else "Ping OK")
            if port:
                if _tcp_check(t["host"], port):
                    detail += f", cổng TCP {port} mở"
                    status = OK
                else:
                    detail += f" nhưng cổng TCP {port} KHÔNG mở — service chết hoặc firewall chặn"
                    status = WARN
            else:
                status = OK
                detail += " (dịch vụ UDP — chỉ kiểm tra ping)"
            steps.append({"key": f"pfvn_{t['key']}",
                          "label": f"{t['label']} ({t['host']})", "status": status,
                          "detail": detail})
    else:
        steps.append({"key": "pfvn", "label": "Hạ tầng PFVN", "status": SKIP,
                      "detail": "Bỏ qua — gateway chưa thông"})

    # 7. Wi-Fi
    report(92, "Đọc thông tin Wi-Fi…")
    wifi = _wifi_info()
    if wifi is None:
        steps.append({"key": "wifi", "label": "Wi-Fi", "status": NOTE,
                      "detail": "Máy không có Wi-Fi (dùng dây)"})
    elif not wifi.get("connected"):
        steps.append({"key": "wifi", "label": "Wi-Fi", "status": NOTE,
                      "detail": "Có card Wi-Fi nhưng chưa kết nối mạng nào"})
    else:
        sig = wifi.get("signal_pct")
        parts = [f"SSID: {wifi.get('ssid', '?')}"]
        if sig is not None:
            parts.append(f"sóng {sig}%")
        if wifi.get("band"):
            parts.append(f"băng tần {wifi['band']}")
        weak = sig is not None and sig < 40
        steps.append({"key": "wifi", "label": "Wi-Fi",
                      "status": WARN if weak else NOTE,
                      "detail": ", ".join(parts) +
                                (" — sóng yếu, cân nhắc cắm dây/đổi vị trí" if weak else "")})

    # Kết luận
    if dns_ok:
        conclusion = "🟢 Mạng hoạt động bình thường."
    else:
        first_bad = next((s for s in steps if s["status"] == BAD), None)
        conclusion = f"🔴 Điểm đứt: {first_bad['label']} — {first_bad['detail']}" if first_bad \
                     else "🟡 Không xác định được lỗi."
    # Hạ tầng PFVN chết KHÔNG đổi kết luận chính (Internet có thể vẫn OK) — thêm ghi chú phụ
    pfvn_note = (f"⚠ Hạ tầng PFVN không liên lạc được: {', '.join(pfvn_down)}"
                 if pfvn_down else "")
    report(100, "Xong.")
    return {"steps": steps, "conclusion": conclusion, "pfvn_note": pfvn_note}


# ---- Các lệnh sửa (UI confirm trước khi gọi) ----------------------------------

def fix_flushdns() -> tuple[int, str]:
    return runner.run_command(["ipconfig", "/flushdns"], timeout=30)


def fix_release_renew(log_cb=None) -> tuple[int, str]:
    rc1, out1 = runner.run_command(["ipconfig", "/release"], timeout=60)
    if log_cb:
        log_cb(out1)
    rc2, out2 = runner.run_command(["ipconfig", "/renew"], timeout=120)
    return rc2, out1 + "\n" + out2


def fix_winsock_reset() -> tuple[int, str]:
    """Cần quyền admin + khởi động lại máy sau khi chạy."""
    return runner.run_command(["netsh", "winsock", "reset"], timeout=60)


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    res = diagnose(log_cb=print)
    print(json.dumps(res, indent=2, ensure_ascii=False))
