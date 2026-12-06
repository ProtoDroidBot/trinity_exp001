"""Present each native Trinity readback in a resizable Windows demo window."""

import ctypes as C
from ctypes import wintypes as W
import time


class BitmapHeader(C.Structure):
    _fields_ = [("size", W.DWORD), ("width", W.LONG), ("height", W.LONG),
                ("planes", W.WORD), ("bpp", W.WORD), ("compression", W.DWORD),
                ("imageSize", W.DWORD), ("xPelsPerMeter", W.LONG), ("yPelsPerMeter", W.LONG),
                ("colorsUsed", W.DWORD), ("colorsImportant", W.DWORD)]


class Paint(C.Structure):
    _fields_ = [("dc", W.HDC), ("erase", W.BOOL), ("rect", W.RECT), ("restore", W.BOOL),
                ("update", W.BOOL), ("reserved", W.BYTE * 32)]


WindowProc = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WindowClass(C.Structure):
    _fields_ = [("style", W.UINT), ("proc", WindowProc), ("extraClass", C.c_int),
                ("extraWindow", C.c_int), ("instance", W.HINSTANCE), ("icon", W.HANDLE),
                ("cursor", W.HANDLE), ("brush", W.HANDLE), ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, list(args)
    return fn


class FollowWindow:
    """Show live software-device output as it is drawn. Closing only hides the demo."""

    def __init__(self, width, height, fps, *, visible=True):
        u = C.WinDLL("user32", use_last_error=True)
        k = C.WinDLL("kernel32", use_last_error=True)
        g = C.WinDLL("gdi32", use_last_error=True)
        self._default = api(u, "DefWindowProcW", C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        self._destroy = api(u, "DestroyWindow", W.BOOL, W.HWND)
        self._begin = api(u, "BeginPaint", W.HDC, W.HWND, C.POINTER(Paint))
        self._end = api(u, "EndPaint", W.BOOL, W.HWND, C.POINTER(Paint))
        rectp = C.POINTER(W.RECT)
        self._rect = api(u, "GetClientRect", W.BOOL, W.HWND, rectp)
        self._invalidate = api(u, "InvalidateRect", W.BOOL, W.HWND, rectp, W.BOOL)
        self._update = api(u, "UpdateWindow", W.BOOL, W.HWND)
        self._blit = api(g, "StretchDIBits", C.c_int, W.HDC, *([C.c_int] * 8),
                         C.c_void_p, C.POINTER(BitmapHeader), W.UINT, W.DWORD)
        self._fill = api(g, "PatBlt", W.BOOL, W.HDC, C.c_int, C.c_int, C.c_int, C.c_int, W.DWORD)
        self._peek = api(u, "PeekMessageW", W.BOOL, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
        self._dispatch = api(u, "DispatchMessageW", C.c_ssize_t, C.POINTER(W.MSG))
        self._translate = api(u, "TranslateMessage", W.BOOL, C.POINTER(W.MSG))
        self._unregister = api(u, "UnregisterClassW", W.BOOL, W.LPCWSTR, W.HINSTANCE)
        self._instance = api(k, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)(None)
        self._class = "TrinityFollowWindow_%x" % id(self)
        self._width, self._height = width, height
        self._header = BitmapHeader(C.sizeof(BitmapHeader), width, -height, 1, 32)
        self._pixels = None
        self._hwnd = None
        self._proc = WindowProc(self._on_message)
        self._delay = 1 / fps if visible else 0
        self._last = 0.
        wc = WindowClass()
        wc.style, wc.proc, wc.name, wc.instance = 3, self._proc, self._class, self._instance
        wc.cursor = api(u, "LoadCursorW", W.HANDLE, W.HINSTANCE, C.c_void_p)(None, 32512)
        if not api(u, "RegisterClassW", W.WORD, C.POINTER(WindowClass))(C.byref(wc)):
            raise C.WinError(C.get_last_error())
        style = 0x00CF0000  # WS_OVERLAPPEDWINDOW
        rect = W.RECT(0, 0, width, height)
        api(u, "AdjustWindowRect", W.BOOL, rectp, W.DWORD, W.BOOL)(C.byref(rect), style, False)
        create = api(u, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                     C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)
        self._hwnd = create(0, self._class, "Trinity | Fixed portal chase camera", style,
                            -2147483648, 0, rect.right-rect.left, rect.bottom-rect.top,
                            None, None, self._instance, None)
        if not self._hwnd:
            err = C.get_last_error()
            self.close()
            raise C.WinError(err)
        if visible:
            api(u, "ShowWindow", W.BOOL, W.HWND, C.c_int)(self._hwnd, 1)

    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == 0x000F:  # WM_PAINT
            ps, rect = Paint(), W.RECT()
            dc = self._begin(hwnd, C.byref(ps))
            try:
                self._rect(hwnd, C.byref(rect))
                w, h = rect.right, rect.bottom
                self._fill(dc, 0, 0, w, h, 0x00000042)  # BLACKNESS
                if self._pixels and w > 0 and h > 0:
                    s = min(w / self._width, h / self._height)
                    sw, sh = max(1, round(s*self._width)), max(1, round(s*self._height))
                    self._blit(dc, (w-sw)//2, (h-sh)//2, sw, sh, 0, 0, self._width, self._height,
                               self._pixels, C.byref(self._header), 0, 0x00CC0020)  # SRCCOPY
            finally:
                self._end(hwnd, C.byref(ps))
            return 0
        if msg == 0x0002:  # WM_DESTROY; do not post WM_QUIT to the Blue host.
            self._hwnd = None
            return 0
        return self._default(hwnd, msg, wparam, lparam)

    def show(self, bitmap):
        if not self._hwnd:
            return
        data, w, h, pitch = bitmap.GetRawData()
        if (w, h) != (self._width, self._height) or pitch < 4*w:
            raise ValueError("Unexpected dimensions for the live Trinity target")
        self._pixels = b"".join(bytes(data[y*pitch:y*pitch+4*w]) for y in range(h))
        message = W.MSG()
        while self._hwnd and self._peek(C.byref(message), self._hwnd, 0, 0, 1):
            self._translate(C.byref(message))
            self._dispatch(C.byref(message))
        if self._hwnd:
            self._invalidate(self._hwnd, None, False)
            self._update(self._hwnd)
            wait = self._last + self._delay - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            self._last = time.perf_counter()

    def close(self):
        if self._hwnd:
            self._destroy(self._hwnd)
        if self._class:
            self._unregister(self._class, self._instance)
            self._class = None
