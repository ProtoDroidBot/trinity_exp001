"""Call collect(dev, output_dir) after the last readback, inside a Blue DX12 host.

Enable the device layer with /deviceDebug=1 before /py at process launch.
Build tests/portal/dx12/diagnostics with CMake on Windows. Point
TRINITY_DX12_DIAGNOSTICS_DLL at the resulting portal_diagnostics.dll,
or place the DLL next to this module.
"""
import ctypes as c
import json
import os
from pathlib import Path


class _QueueStats(c.Structure):
    _fields_ = [(s, c.c_uint64) for s in ("luid", "stored", "visible", "denied", "discarded")] + [
        (s, c.c_uint32) for s in ("storageMatches", "retrievalMatches")]


def collect(dev, output_dir):
    import trinity
    target = Path(output_dir) / "dx12-debug-queue.json"
    adapter = trinity.Tr2VideoAdapters().GetAdapterInfo(dev.adapter)
    def string(s):
        return s.decode() if isinstance(s, bytes) else str(s)
    dll_path = Path(os.getenv("TRINITY_DX12_DIAGNOSTICS_DLL", Path(__file__).with_name("portal_diagnostics.dll")))
    dll = c.CDLL(str(dll_path.resolve()))
    callback_type = c.CFUNCTYPE(None, c.c_uint, c.c_uint, c.c_void_p, c.c_size_t)
    inspect = dll.InspectPortalQueue
    inspect.argtypes = [c.c_uint, c.c_uint, c.c_wchar_p, c.c_wchar_p, c.POINTER(_QueueStats), callback_type]
    inspect.restype = c.c_long
    messages = []

    def on_message(severity, identifier, description, length):
        text = c.string_at(description, length).rstrip(b"\0").decode("utf8", "replace")
        messages.append(dict(severity=severity, id=identifier, text=text))

    stats = _QueueStats()
    desc, name = string(adapter.description), string(adapter.deviceName)
    hr = inspect(adapter.vendorID, adapter.deviceID, desc, name, c.byref(stats), callback_type(on_message))
    report = dict(adapter=desc, display=name, vendorID=adapter.vendorID, deviceID=adapter.deviceID,
                  luid=f"{stats.luid:016x}", hresult=f"0x{hr & 0xffffffff:08x}",
                  trinityStorageFilterMatched=bool(stats.storageMatches),
                  trinityRetrievalFilterMatched=bool(stats.retrievalMatches),
                  stored=stats.stored, visible=stats.visible, deniedByStorageFilter=stats.denied,
                  discardedByCountLimit=stats.discarded, messages=messages)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if hr < 0:
        raise RuntimeError(f"Could not verify Trinity's active D3D12 debug queue: {report['hresult']}")
    return report
