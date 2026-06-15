"""Đọc SMART của ổ đĩa — thuần Python, không Qt.

Thứ tự: smartctl bundle trong vendor/ → smartctl trên PATH → fallback PowerShell
(Get-PhysicalDisk + Get-StorageReliabilityCounter — ít chi tiết hơn).
Cần quyền Administrator để đọc SMART; thiếu quyền sẽ trả về item có "error".

Chạy độc lập để smoke test: python -m app.services.smart_service
"""
import json
import shutil
from pathlib import Path

from app.core import runner

# Mỗi ổ trả về dict chuẩn hóa:
# {device, model, serial, passed (bool|None), temp_c, power_on_hours,
#  reallocated (ATA), percentage_used (NVMe), source, error}


def smartctl_path() -> str | None:
    vendor = Path(__file__).resolve().parents[2] / "vendor" / "smartctl" / "smartctl.exe"
    if vendor.exists():
        return str(vendor)
    return shutil.which("smartctl")


def collect() -> list[dict]:
    exe = smartctl_path()
    if exe:
        drives = _collect_smartctl(exe)
        if drives:
            return drives
    return _collect_powershell()


def _collect_smartctl(exe: str) -> list[dict]:
    try:
        rc, out = runner.run_command([exe, "--scan", "-j"], encoding="utf-8", timeout=60)
        devices = [d["name"] for d in json.loads(out).get("devices", [])]
    except Exception:
        return []
    return [_read_device(exe, dev) for dev in devices]


def _read_device(exe: str, dev: str) -> dict:
    item: dict = {"device": dev, "source": "smartctl"}
    try:
        # smartctl trả exit code khác 0 cả khi chỉ có cảnh báo → cứ parse JSON
        rc, out = runner.run_command([exe, "-a", "-j", dev], encoding="utf-8", timeout=60)
        data = json.loads(out)
    except Exception as exc:
        item["error"] = str(exc)
        return item

    messages = data.get("smartctl", {}).get("messages", [])
    errors = [m["string"] for m in messages if m.get("severity") == "error"]
    if errors and "model_name" not in data:
        item["error"] = "; ".join(errors)
        return item

    item["model"] = data.get("model_name")
    item["serial"] = data.get("serial_number")
    item["passed"] = data.get("smart_status", {}).get("passed")
    item["temp_c"] = data.get("temperature", {}).get("current")
    item["power_on_hours"] = data.get("power_on_time", {}).get("hours")

    for attr in data.get("ata_smart_attributes", {}).get("table", []):
        if attr.get("id") == 5:  # Reallocated_Sector_Ct
            item["reallocated"] = attr.get("raw", {}).get("value")

    nvme = data.get("nvme_smart_health_information_log")
    if nvme:
        item["percentage_used"] = nvme.get("percentage_used")
        item["media_errors"] = nvme.get("media_errors")
    return item


_PS_SCRIPT = (
    "Get-PhysicalDisk | ForEach-Object { "
    "$r = $null; try { $r = $_ | Get-StorageReliabilityCounter } catch {}; "
    "[pscustomobject]@{ Model=$_.FriendlyName; Serial=$_.SerialNumber; "
    "Health=$_.HealthStatus; MediaType=$_.MediaType; "
    "TempC=$(if ($r) { $r.Temperature } else { $null }); "
    "PowerOnHours=$(if ($r) { $r.PowerOnHours } else { $null }); "
    "Wear=$(if ($r) { $r.Wear } else { $null }) } "
    "} | ConvertTo-Json -Compress"
)


def _collect_powershell() -> list[dict]:
    try:
        rc, out = runner.run_command(
            ["powershell", "-NoProfile", "-Command", _PS_SCRIPT], encoding="oem", timeout=120
        )
        data = json.loads(out)
    except Exception as exc:
        return [{"device": "?", "source": "powershell", "error": str(exc)}]
    if isinstance(data, dict):
        data = [data]
    drives = []
    for d in data:
        drives.append(
            {
                "device": d.get("Model") or "?",
                "model": d.get("Model"),
                "serial": (d.get("Serial") or "").strip(),
                "passed": d.get("Health") == "Healthy" if d.get("Health") else None,
                "temp_c": d.get("TempC"),
                "power_on_hours": d.get("PowerOnHours"),
                "percentage_used": d.get("Wear"),
                "source": "powershell",
            }
        )
    return drives


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2, ensure_ascii=False))
