"""Read-only Windows capture guards; no keyboard or mouse injection."""
import sys


def enable_dpi_awareness():
    """Call before importing Tk, MSS or PyAutoGUI; do not change system DPI."""
    if sys.platform != "win32":
        return "not-windows"
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
        # An embedding host may have established process DPI awareness already.
        return "already-set-or-unavailable"
    except (AttributeError, OSError):
        try:
            return f"legacy-result:{ctypes.windll.shcore.SetProcessDpiAwareness(2)}"
        except (AttributeError, OSError):
            return "unavailable"


def game_bounds():
    """Return the focused Chrome client rectangle only for the game title."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as wt
    from pathlib import PureWindowsPath
    user = ctypes.windll.user32
    kernel = ctypes.windll.kernel32
    user.GetForegroundWindow.restype = wt.HWND
    user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    user.IsIconic.argtypes = [wt.HWND]
    kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    hwnd = user.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(512)
    user.GetWindowTextW(hwnd, title, len(title))
    if title.value != "Venore Survivors - Google Chrome" or user.IsIconic(hwnd):
        return None
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return None
    try:
        exe = ctypes.create_unicode_buffer(32768)
        size = wt.DWORD(len(exe))
        if not kernel.QueryFullProcessImageNameW(handle, 0, exe, ctypes.byref(size)):
            return None
        if PureWindowsPath(exe.value).name.lower() != "chrome.exe":
            return None
    finally:
        kernel.CloseHandle(handle)
    rect, point = wt.RECT(), wt.POINT(0, 0)
    if not user.GetClientRect(hwnd, ctypes.byref(rect)) or not user.ClientToScreen(hwnd, ctypes.byref(point)):
        return None
    width, height = rect.right-rect.left, rect.bottom-rect.top
    if width < 700 or height < 450:
        return None
    if user.GetForegroundWindow() != hwnd:
        return None
    return {"left": point.x, "top": point.y, "width": width, "height": height}
