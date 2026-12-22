"""Dedicated background Chrome backend via Playwright + fast lossless PrintWindow capture."""
import base64
import ctypes
from ctypes import wintypes as wt
from pathlib import Path
import sys
import time
import uuid
import cv2
import numpy as np

GAME_URL = "https://www.venoresurvivors.com/play"
DEFAULT_VIEWPORT = (1920, 1080)
BACKGROUND_ARGS = [
    "--disable-background-timer-throttling",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-media-suspend",
    "--disable-ipc-flooding-protection",
    "--disable-features=CalculateNativeWinOcclusion",
]

_WIN32_CACHE = None


def decode_png_rgb(raw_bytes):
    """Decode lossless PNG bytes into a contiguous RGB uint8 ndarray."""
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None or bgr.ndim != 3 or bgr.shape[2] != 3:
        raise ValueError("Falha ao decodificar captura PNG do navegador")
    return np.ascontiguousarray(bgr[:, :, [2, 1, 0]])


def launch_args(viewport=DEFAULT_VIEWPORT, offscreen=True):
    w, h = viewport
    if offscreen:
        return list(BACKGROUND_ARGS) + [f"--window-size={w},{h}", "--window-position=-2400,0"]
    return list(BACKGROUND_ARGS) + ["--start-maximized"]


def _setup_win32():
    global _WIN32_CACHE
    if _WIN32_CACHE is not None:
        return _WIN32_CACHE
    u = ctypes.windll.user32
    g = ctypes.windll.gdi32
    g.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]
    g.CreateCompatibleDC.argtypes = [wt.HDC]
    g.CreateCompatibleDC.restype = wt.HDC
    g.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = wt.HBITMAP
    g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    g.SelectObject.restype = wt.HGDIOBJ
    g.DeleteObject.argtypes = [wt.HGDIOBJ]
    g.DeleteDC.argtypes = [wt.HDC]
    u.GetWindowDC.argtypes = [wt.HWND]
    u.GetWindowDC.restype = wt.HDC
    u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    u.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    u.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    u.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
    u.IsWindow.argtypes = [wt.HWND]
    u.IsIconic.argtypes = [wt.HWND]
    u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
    u.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _WIN32_CACHE = (u, g)
    return _WIN32_CACHE


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


def _find_hwnd_by_title(token):
    if sys.platform != "win32":
        return None
    u, _ = _setup_win32()
    found = []

    def _cb(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd, buf, len(buf))
        if token in buf.value:
            found.append(hwnd)
            return False
        return True

    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    u.EnumWindows(cb_type(_cb), 0)
    return found[0] if found else None


def _ensure_unminimized_background(hwnd):
    """If the user minimized the dedicated Chrome window, restore it behind all windows
    without stealing focus so PrintWindow works (~50ms) instead of falling back to CDP
    Page.captureScreenshot (500ms+ GPU stall that freezes Chrome)."""
    if sys.platform != "win32" or not hwnd:
        return False
    u, _ = _setup_win32()
    if not u.IsWindow(hwnd):
        return False
    if u.IsIconic(hwnd):
        # SW_SHOWNOACTIVATE=4, HWND_BOTTOM=1, SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE=0x0013
        u.ShowWindow(hwnd, 4)
        u.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0013)
        time.sleep(0.06)
    return True


def _print_window_viewport_rgb(hwnd, viewport_w, viewport_h):
    """Capture lossless RGB of the exact web viewport via DWM PrintWindow (no CDP stall)."""
    if sys.platform != "win32" or not hwnd:
        return None
    u, g = _setup_win32()
    if not u.IsWindow(hwnd):
        return None
    if u.IsIconic(hwnd):
        _ensure_unminimized_background(hwnd)
        if u.IsIconic(hwnd):
            return None
    wrect = wt.RECT()
    crect = wt.RECT()
    cpt = wt.POINT(0, 0)
    if not (
        u.GetWindowRect(hwnd, ctypes.byref(wrect))
        and u.GetClientRect(hwnd, ctypes.byref(crect))
        and u.ClientToScreen(hwnd, ctypes.byref(cpt))
    ):
        return None
    ww, wh = wrect.right - wrect.left, wrect.bottom - wrect.top
    cw, ch = crect.right - crect.left, crect.bottom - crect.top
    if ww <= 0 or wh <= 0 or cw <= 0 or ch <= 0:
        return None

    hdc_w = u.GetWindowDC(hwnd)
    if not hdc_w:
        return None
    hdc_m = g.CreateCompatibleDC(hdc_w)
    hbm = g.CreateCompatibleBitmap(hdc_w, ww, wh)
    old = g.SelectObject(hdc_m, hbm)
    try:
        # PW_RENDERFULLCONTENT (2) captures GPU/DWM content even when occluded by other windows.
        ok = u.PrintWindow(hwnd, hdc_m, 2)
        if not ok:
            return None
        bih = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), ww, -wh, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = np.empty((wh, ww, 4), dtype=np.uint8)
        if not g.GetDIBits(hdc_m, hbm, 0, wh, buf.ctypes.data, ctypes.byref(bih), 0):
            return None
    finally:
        g.SelectObject(hdc_m, old)
        g.DeleteObject(hbm)
        g.DeleteDC(hdc_m)
        u.ReleaseDC(hwnd, hdc_w)

    bx = max(0, cpt.x - wrect.left)
    by = max(0, cpt.y - wrect.top)
    vw = min(int(viewport_w), cw)
    vh = min(int(viewport_h), ch)
    if vw < 200 or vh < 200:
        return None
    # Web viewport sits at the bottom of Chrome's client area (below tab/address/infobars).
    x0 = bx + max(0, (cw - vw) // 2)
    y0 = by + max(0, ch - vh)
    roi = buf[y0 : y0 + vh, x0 : x0 + vw]
    if roi.shape[0] != vh or roi.shape[1] != vw:
        return None
    # Direct C++ SIMD BGRA->RGB conversion avoids NumPy fancy-indexing (3, H, W) temporary copies.
    return cv2.cvtColor(roi, cv2.COLOR_BGRA2RGB)


class BrowserBackend:
    """Owns a dedicated Chrome profile so capture and input never touch the desktop."""

    def __init__(
        self,
        profile_dir,
        *,
        url=GAME_URL,
        viewport=DEFAULT_VIEWPORT,
        offscreen=False,
        headless=False,
    ):
        self.profile_dir = Path(profile_dir)
        self.url = url
        self.viewport = tuple(viewport)
        self.offscreen = bool(offscreen)
        self.headless = bool(headless)
        self._last_size = tuple(viewport)
        self._vp_cache = None
        self._vp_cache_ts = 0.0
        self._held_keys = set()
        self._hwnd = None
        self._pw = None
        self._context = None
        self._page = None
        self._cdp = None

    def _resolve_hwnd(self):
        if sys.platform != "win32" or self.headless or not self.is_open():
            return None
        token = f"__VB_{uuid.uuid4().hex[:8]}__"
        orig = None
        try:
            orig = self._page.evaluate("() => document.title")
            self._page.evaluate("(t) => { document.title = t; }", token)
            deadline = time.monotonic() + 0.6
            hwnd = None
            while time.monotonic() < deadline:
                hwnd = _find_hwnd_by_title(token)
                if hwnd:
                    break
                time.sleep(0.025)
            return hwnd
        except Exception:
            return None
        finally:
            if orig is not None and self.is_open():
                try:
                    self._page.evaluate("(t) => { document.title = t; }", orig)
                except Exception:
                    pass

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        args = launch_args(self.viewport, offscreen=self.offscreen and not self.headless)
        try:
            # no_viewport=True avoids CDP device-metrics emulation, which freezes
            # GPU-accelerated canvas games inside a visible Chrome window.
            self._context = self._pw.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                channel="chrome",
                headless=self.headless,
                no_viewport=True,
                args=args,
            )
            self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
            if not self._page.url.startswith(self.url):
                self._page.goto(self.url, wait_until="domcontentloaded", timeout=30000)
            self._cdp = None
            self._hwnd = self._resolve_hwnd()
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def is_open(self):
        return self._page is not None and not self._page.is_closed()

    def _viewport_pixels(self, force=False):
        now = time.monotonic()
        if not force and self._vp_cache is not None and (now - self._vp_cache_ts) < 10.0:
            return self._vp_cache
        try:
            vw, vh, dpr = self._page.evaluate(
                "() => [window.innerWidth, window.innerHeight, window.devicePixelRatio || 1]"
            )
            res = (max(1, round(vw * dpr)), max(1, round(vh * dpr)), int(vw), int(vh))
            self._vp_cache = res
            self._vp_cache_ts = now
            return res
        except Exception:
            if self._vp_cache is not None:
                return self._vp_cache
            w, h = self._last_size
            return w, h, w, h

    def grab_rgb(self):
        if not self.is_open():
            raise RuntimeError("Navegador em segundo plano foi fechado.")
        if sys.platform == "win32" and not self.headless:
            if not self._hwnd:
                self._hwnd = self._resolve_hwnd()
            if self._hwnd:
                pw_w, pw_h, css_w, css_h = self._viewport_pixels()
                img = _print_window_viewport_rgb(self._hwnd, pw_w, pw_h)
                if img is None:
                    pw_w, pw_h, css_w, css_h = self._viewport_pixels(force=True)
                    img = _print_window_viewport_rgb(self._hwnd, pw_w, pw_h)
                if img is not None:
                    self._last_size = (css_w, css_h)
                    return img
        # Fallback for headless or minimized windows (lazy CDP session to avoid idle overhead)
        if self._cdp is None:
            self._cdp = self._context.new_cdp_session(self._page)
        res = self._cdp.send("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        img = decode_png_rgb(base64.b64decode(res["data"]))
        self._last_size = (img.shape[1], img.shape[0])
        return img

    def release_keys(self):
        """Release any held movement keys safely."""
        if not self._held_keys:
            return
        keys = tuple(self._held_keys)
        self._held_keys.clear()
        if self.is_open():
            for k in keys:
                try:
                    self._page.keyboard.up(k)
                except Exception:
                    pass

    def click_norm(self, target):
        if not self.is_open() or not target:
            return False
        self.release_keys()
        tx, ty = target
        if not (0 < tx < 1 and 0 < ty < 1):
            return False
        w, h = self._last_size
        self._page.mouse.click(round(w * tx), round(h * ty))
        return True

    def dash_toward(self, target):
        """Aim virtual mouse at normalized viewport coordinate and trigger Space dash (6 SQM)."""
        if not self.is_open() or not target:
            return False
        tx, ty = target
        if not (0 < tx < 1 and 0 < ty < 1):
            return False
        w, h = self._last_size
        self._page.mouse.move(round(w * tx), round(h * ty))
        self._page.keyboard.press("Space")
        return True

    def hold_key(self, key, duration_s, stop_check=None, wait_fn=None, keep_held=False):
        if not self.is_open() or not key or len(key) > 2 or any(c not in ("w", "a", "s", "d") for c in key):
            self.release_keys()
            return False
        if stop_check and stop_check():
            self.release_keys()
            return False
        wanted = set(key)
        # Transition smoothly: release only changed keys and press only newly needed keys.
        for old in list(self._held_keys - wanted):
            try:
                self._page.keyboard.up(old)
            except Exception:
                pass
            self._held_keys.discard(old)
        for new in sorted(wanted - self._held_keys):
            self._page.keyboard.down(new)
            self._held_keys.add(new)
        interrupted = False
        try:
            deadline = time.monotonic() + float(duration_s)
            while time.monotonic() < deadline:
                if stop_check and stop_check():
                    interrupted = True
                    return False
                step = min(0.02, max(0.0, deadline - time.monotonic()))
                if wait_fn:
                    if wait_fn(step):
                        interrupted = True
                        return False
                else:
                    time.sleep(step)
            return True
        except Exception:
            interrupted = True
            raise
        finally:
            if interrupted or not keep_held:
                self.release_keys()

    def read_bestiary_tracker(self):
        """Read all text lines inside the 'Bestiary Tracker' DOM panel (including scrolled entries)."""
        if not self.is_open():
            return []
        try:
            return list(
                self._page.evaluate(
                    """() => {
                        const nodes = document.querySelectorAll('div, span, h1, h2, h3, h4, p, header');
                        let header = null;
                        for (const el of nodes) {
                            if (el.children.length === 0 && (el.textContent || '').trim() === 'Bestiary Tracker') {
                                header = el;
                                break;
                            }
                        }
                        if (!header) return [];
                        let panel = header.parentElement;
                        for (let i = 0; i < 4 && panel; i++) {
                            const txt = (panel.innerText || '').trim();
                            if (/\\d[\\d.,]*\\s*\\/\\s*\\d[\\d.,]*/.test(txt)) {
                                return txt.split(/\\r?\\n/).map(s => s.trim()).filter(Boolean);
                            }
                            panel = panel.parentElement;
                        }
                        return [];
                    }"""
                )
                or []
            )
        except Exception:
            return []

    def read_temple_dom(self):
        """Read all visible lines & buttons strictly inside the 'Templo de Thais' modal (<2ms, zero OCR)."""
        if not self.is_open():
            return []
        try:
            raw = self._page.evaluate(
                """() => {
                    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
                    const headers = Array.from(document.querySelectorAll('div, span, h1, h2, h3, header')).filter(e => e.offsetParent !== null);
                    let modal = null;
                    for (const h of headers) {
                        if (norm(h.textContent) === 'templo de thais') {
                            let p = h.parentElement;
                            for (let i = 0; i < 8 && p; i++) {
                                const r = p.getBoundingClientRect();
                                if (r.width >= 340 && r.height >= 300 && r.width <= vw * 0.88) {
                                    modal = p;
                                    break;
                                }
                                p = p.parentElement;
                            }
                            if (modal) break;
                        }
                    }
                    if (!modal) return [];
                    const out = [];
                    const seen = new Set();
                    const nodes = modal.querySelectorAll('div, span, p, button, td, th, li, h1, h2, h3, strong');
                    for (const el of nodes) {
                        if (el.offsetParent === null) continue;
                        const r = el.getBoundingClientRect();
                        if (r.width < 8 || r.height < 6 || r.height > 60) continue;
                        if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) continue;
                        // Keep leaf nodes, buttons, and compact single-line paragraphs (e.g. '<b>Knight nível 8:</b> ...')
                        const isCompactLine = (r.height <= 32 && el.children.length <= 3);
                        if (el.tagName !== 'BUTTON' && el.children.length > 0 && !isCompactLine) continue;
                        const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (!txt || txt.length > 140) continue;
                        const key = `${txt}|${Math.round(r.left / 4)}|${Math.round(r.top / 4)}`;
                        if (seen.has(key)) continue;
                        seen.add(key);
                        out.push([txt, r.left / vw, r.top / vh, r.width / vw, r.height / vh]);
                    }
                    return out;
                }"""
            )
            return list(raw or [])
        except Exception:
            return []

    def read_hunts_footer_dom(self):
        """Read vocation tabs, active footer '(Knight)'/'(Paladin)', and 'Comecar Cacada' in Porto de Venore (<2ms)."""
        if not self.is_open():
            return []
        try:
            raw = self._page.evaluate(
                """() => {
                    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
                    const out = [];
                    const seen = new Set();
                    const vocExact = new Set([
                        'sorcerer', 'master sorcerer', 'druid', 'elder druid',
                        'paladin', 'royal paladin', 'knight', 'elite knight',
                        'assassin', 'monk', 'exalted monk'
                    ]);
                    const vocPrefixRe = /^(?:(?:master|elder|royal|elite|exalted)\\s+)?(?:sorcerer|druid|paladin|knight|assassin|monk)(?:\\s+(?:lv\\.?|lvl\\.?|nivel)?\\s*\\d+)?$/;
                    const footerRe = /\\([a-z]+(?:\\s+[a-z]+)?\\)/;
                    const nodes = document.querySelectorAll('div, span, p, button, li, h1, h2, h3, strong, b, label, a');
                    for (const el of nodes) {
                        if (el.offsetParent === null) continue;
                        const r = el.getBoundingClientRect();
                        if (r.width < 12 || r.height < 8 || r.height > 96) continue;
                        if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) continue;
                        const isLeftCol = (r.left < vw * 0.45 && r.top > vh * 0.10 && r.bottom < vh * 0.84);
                        if (el.tagName !== 'BUTTON' && el.children.length > (isLeftCol ? 5 : 2)) continue;
                        const txt = (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim();
                        if (!txt || txt.length > 60) continue;
                        const n = norm(txt);
                        const keep = vocExact.has(n) || (isLeftCol && !n.includes('(') && vocPrefixRe.test(n)) || footerRe.test(n) || n === 'comecar cacada' || n === 'fechar';
                        if (!keep) continue;
                        const key = `${n}|${Math.round(r.left / 6)}|${Math.round(r.top / 6)}`;
                        if (seen.has(key)) continue;
                        seen.add(key);
                        out.push([txt, r.left / vw, r.top / vh, r.width / vw, r.height / vh]);
                    }
                    return out;
                }"""
            )
            return list(raw or [])
        except Exception:
            return []

    def select_hunts_vocation_dom(self, vocation_name):
        """Directly click the matching character card in the left 'Personagens' panel of Porto de Venore (<2ms)."""
        if not self.is_open() or not vocation_name:
            return False
        self.release_keys()
        try:
            return bool(
                self._page.evaluate(
                    """(targetRaw) => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const target = norm(targetRaw);
                        const base = target.replace(/^(master|elder|royal|elite|exalted)\\s+/, '');
                        const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
                        const matchVoc = (n) => {
                            if (!n || n.includes('(')) return false;
                            for (const v of [target, base]) {
                                if (!v) continue;
                                if (n === v) return true;
                                if (new RegExp('^' + v.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&') + '(?:\\\\s+(?:nivel|lv\\\\.?|lvl\\\\.?)\\\\s*\\\\d+|\\\\s+\\\\d+)?$').test(n)) {
                                    return true;
                                }
                            }
                            return false;
                        };
                        // Prefer cards inside the 'Personagens' panel on the left side of Porto de Venore.
                        let panel = null;
                        for (const el of document.querySelectorAll('div, span, h1, h2, h3, header')) {
                            if (el.offsetParent === null) continue;
                            if (norm(el.textContent) === 'personagens') {
                                const r = el.getBoundingClientRect();
                                if (r.left < vw * 0.42 && r.top < vh * 0.40) {
                                    let p = el.parentElement;
                                    for (let i = 0; i < 4 && p; i++) {
                                        const pr = p.getBoundingClientRect();
                                        if (pr.height >= 140 && pr.width >= 90 && pr.width <= vw * 0.35) {
                                            panel = p;
                                            break;
                                        }
                                        p = p.parentElement;
                                    }
                                    if (panel) break;
                                }
                            }
                        }
                        const scope = panel || document;
                        const candidates = Array.from(scope.querySelectorAll('button, div, li, span, strong, b, a')).filter(el => el.offsetParent !== null);
                        // Pick the best clickable card (prefer BUTTON or smallest matching container in left column).
                        let best = null;
                        for (const el of candidates) {
                            const r = el.getBoundingClientRect();
                            if (r.width < 20 || r.height < 12 || r.height > 96) continue;
                            if (r.left > vw * 0.42 || r.top < vh * 0.12 || r.bottom > vh * 0.84) continue;
                            const n = norm((el.innerText || el.textContent || '').replace(/\\s+/g, ' '));
                            if (!matchVoc(n)) continue;
                            if (el.tagName === 'BUTTON' || !best || r.height > best.r.height) {
                                best = { el, r };
                                if (el.tagName === 'BUTTON') break;
                            }
                        }
                        if (!best) return false;
                        best.el.click();
                        return true;
                    }""",
                    vocation_name,
                )
            )
        except Exception:
            return False

    def close_any_modal_dom(self):
        """Safely close any stray non-combat modal (Hunts, Temple, Forge, Notices) to recover back to MAIN."""
        if not self.is_open():
            return False
        self.release_keys()
        try:
            clicked = bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null && !b.disabled);
                        for (const btn of btns) {
                            const t = norm(btn.innerText || btn.textContent);
                            if (t === 'fechar' || t === 'close' || t === 'cancelar' || t === 'x' || t === '×') {
                                btn.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
            )
            if not clicked:
                self._page.keyboard.press("Escape")
            return True
        except Exception:
            return False

    def read_hunts_dom(self, hunt_names):
        """Read visible hunt row/title boxes directly from DOM (<2ms, zero OCR), stripping completion checkmarks."""
        if not self.is_open() or not hunt_names:
            return []
        try:
            raw = self._page.evaluate(
                """(names) => {
                    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
                    const clean = s => (s || '').replace(/[\\u2713\\u2714\\u2611\\u2605\\u2606\\u2022\\u00b7]/g, ' ').replace(/\\s+/g, ' ').trim();
                    const want = new Map(names.map(n => [n.toLowerCase().trim(), n]));
                    const out = [];
                    const seen = new Set();
                    const nodes = document.querySelectorAll('div, span, button, li, h1, h2, h3, p, td');
                    for (const el of nodes) {
                        if (el.offsetParent === null) continue;
                        const rawTxt = (el.innerText || el.textContent || '').trim();
                        if (!rawTxt || rawTxt.length > 48) continue;
                        const c = clean(rawTxt);
                        const canon = want.get(c.toLowerCase());
                        if (!canon) continue;
                        // Skip large container wrappers; keep leaf/near-leaf text boxes (allows checkmark badge child).
                        if (el.children.length > 3) continue;
                        const r = el.getBoundingClientRect();
                        if (r.width < 12 || r.height < 8 || r.width > 420 || r.height > 80) continue;
                        if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) continue;
                        const key = `${canon}|${Math.round(r.left / 10)}|${Math.round(r.top / 8)}`;
                        if (seen.has(key)) continue;
                        seen.add(key);
                        out.push([canon, r.left / vw, r.top / vh, r.width / vw, r.height / vh]);
                    }
                    return out;
                }""",
                list(hunt_names),
            )
            return list(raw or [])
        except Exception:
            return []

    def scroll_hunt_into_view(self, hunt_name, preferred_realm=None):
        """Scroll the named hunt row into view (or switch directly to its continent tab) inside Porto de Venore."""
        if not self.is_open() or not hunt_name:
            return False
        try:
            return bool(
                self._page.evaluate(
                    """([target, prefRealm]) => {
                        const clean = s => (s || '').replace(/[\\u2713\\u2714\\u2611\\u2605\\u2606\\u2022\\u00b7]/g, ' ').replace(/\\s+/g, ' ').trim().toLowerCase();
                        const want = clean(target);
                        const nodes = document.querySelectorAll('div, span, button, li, p, td');
                        for (const el of nodes) {
                            if (el.offsetParent === null) continue;
                            if (clean(el.innerText || el.textContent) === want && el.children.length <= 3) {
                                el.scrollIntoView({block: 'center', behavior: 'instant'});
                                return true;
                            }
                        }
                        // Switch directly to the hunt's continent tab (e.g. 'The Far Lands') if known, else cycle tabs.
                        const realms = ['the known world', 'the far lands', 'the hidden realms', 'the edge of the world'];
                        const tabs = Array.from(document.querySelectorAll('button, div, span')).filter(el => {
                            if (el.offsetParent === null || el.children.length > 2) return false;
                            return realms.includes(clean(el.innerText || el.textContent));
                        });
                        if (prefRealm) {
                            const wantRealm = clean(prefRealm);
                            const exactTab = tabs.find(el => clean(el.innerText || el.textContent) === wantRealm);
                            if (exactTab) {
                                exactTab.click();
                                return true;
                            }
                        }
                        if (tabs.length >= 2) {
                            window.__vbRealmIdx = ((window.__vbRealmIdx || 0) + 1) % tabs.length;
                            tabs[window.__vbRealmIdx].click();
                            return true;
                        }
                        return false;
                    }""",
                    [hunt_name, preferred_realm or ""],
                )
            )
        except Exception:
            return False

    def buy_regular_blessing_dom(self):
        """Safely click ONE missing Regular Blessing gold-only button inside the Temple modal.

        Strictly rejects Sun Coins, Enhanced/Mountain blessings, PvP/Twist, VIP, or charges.
        Returns dict {'status': 'clicked'|'insufficient_gold'|'none', 'label': str}.
        """
        if not self.is_open():
            return {"status": "none", "label": ""}
        self.release_keys()
        try:
            res = self._page.evaluate(
                """() => {
                    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                    const regularNames = ['solitude', 'solidao', 'phoenix', 'fenix', 'embrace', 'abraco', 'spiritual', 'espiritual', 'shielding', 'suns', 'sois'];
                    const forbidden = ['sun coin', 'suncoin', 'coins', 'coin', 'enhanced', 'melhorad', 'mountain', 'montanha', 'twist', 'destino', 'pvp', 'vip', 'oferend', 'offering', 'carga', 'charge'];
                    const hasForbidden = t => forbidden.some(f => t.includes(f));
                    const isBuyGold = t => !hasForbidden(t) && (t.includes('compr') || t.includes('buy') || t.includes('ouro') || t.includes('gold') || t.includes('gp'));

                    const buttons = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null);
                    for (const btn of buttons) {
                        const btxt = norm(btn.innerText || btn.textContent);
                        if (!isBuyGold(btxt)) continue;
                        // Walk up to the row container and verify it belongs strictly to a canonical Regular blessing.
                        let row = btn.parentElement;
                        let matched = null;
                        for (let i = 0; i < 4 && row; i++) {
                            const rtxt = norm(row.innerText || row.textContent);
                            if (rtxt.length > 260) break;
                            if (hasForbidden(rtxt)) { matched = null; break; }
                            const name = regularNames.find(n => rtxt.includes(n));
                            if (name) { matched = name; break; }
                            row = row.parentElement;
                        }
                        if (!matched) continue;
                        if (btn.disabled) {
                            return { status: 'insufficient_gold', label: matched };
                        }
                        btn.click();
                        return { status: 'clicked', label: matched };
                    }
                    return { status: 'none', label: '' };
                }"""
            )
            return dict(res) if isinstance(res, dict) else {"status": "none", "label": ""}
        except Exception:
            return {"status": "none", "label": ""}

    def run_forge_dust_limit_dom(self, *, max_clicks=25, stop_check=None, wait_fn=None):
        """Safely run Exaltation Forge -> Conversion -> Increase Dust Limit ('Aumentar' until disabled/gray) -> Close.

        Strictly scopes clicks to the Dust Limit upgrade button only; never touches Fusion, Transfer,
        Sliver/Core conversion, Sun Coins, or Store.
        """
        if not self.is_open():
            return {"status": "closed", "clicks": 0, "detail": "Navegador fechado"}
        self.release_keys()

        def _pause(sec):
            if wait_fn:
                return bool(wait_fn(sec))
            time.sleep(sec)
            return bool(stop_check and stop_check())

        try:
            # Step 1: Click 'Exaltation Forge' in the left sidebar menu.
            opened = bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const candidates = Array.from(document.querySelectorAll('button, div, a, li')).filter(el => el.offsetParent !== null);
                        for (const el of candidates) {
                            const t = norm(el.innerText || el.textContent);
                            if (!t || t.length > 80) continue;
                            if (!t.includes('exaltation forge')) continue;
                            const r = el.getBoundingClientRect();
                            if (r.left > window.innerWidth * 0.30 || r.width < 40 || r.height < 16 || r.height > 90) continue;
                            el.click();
                            return true;
                        }
                        return false;
                    }"""
                )
            )
            if not opened:
                return {"status": "not_found", "clicks": 0, "detail": "Botao Exaltation Forge nao encontrado no menu"}
            if _pause(0.40):
                return {"status": "interrupted", "clicks": 0, "detail": "Interrompido ao abrir Exaltation Forge"}

            # Step 2: Click 'Conversion' (or 'Conversao') tab inside the Forge dialog.
            tab_ok = bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const buttons = Array.from(document.querySelectorAll('button, [role="tab"], div')).filter(el => el.offsetParent !== null);
                        for (const el of buttons) {
                            const t = norm(el.innerText || el.textContent);
                            if (t === 'conversion' || t === 'conversao') {
                                const r = el.getBoundingClientRect();
                                if (r.width >= 35 && r.height >= 14 && r.height <= 65 && r.left > window.innerWidth * 0.15) {
                                    el.click();
                                    return true;
                                }
                            }
                        }
                        return false;
                    }"""
                )
            )
            if not tab_ok:
                self._close_forge_modal_dom()
                return {"status": "not_found", "clicks": 0, "detail": "Aba Conversion nao encontrada na Forge"}
            if _pause(0.30):
                self._close_forge_modal_dom()
                return {"status": "interrupted", "clicks": 0, "detail": "Interrompido na aba Conversion"}

            # Step 3: Click 'Aumentar' strictly inside the Dust Limit card until disabled/gray or text stops changing.
            clicks = 0
            stagnant = 0
            last_card_text = None
            detail = "Botao Aumentar ja estava desabilitado/cinza"
            for _ in range(max(1, int(max_clicks))):
                if stop_check and stop_check():
                    detail = "Interrompido durante Aumentar"
                    break
                step = self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const forbidden = ['sun coin', 'suncoin', 'coin', 'sliver', 'lasca', 'exalted core', 'nucleo', 'fusion', 'fusao', 'transfer', 'vip'];
                        const hasForbidden = t => forbidden.some(f => t.includes(f));
                        const isGrayOrDisabled = (btn) => {
                            if (btn.disabled || btn.getAttribute('aria-disabled') === 'true') return true;
                            const cs = window.getComputedStyle(btn);
                            if (cs.pointerEvents === 'none' || cs.cursor === 'not-allowed') return true;
                            if (parseFloat(cs.opacity || '1') < 0.65) return true;
                            const bg = cs.backgroundColor || '';
                            const m = bg.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
                            if (m) {
                                const r = +m[1], g = +m[2], b = +m[3];
                                const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
                                // Neutral mid/dark gray button background indicates disabled state in Venore UI
                                if ((mx - mn) <= 14 && mx >= 45 && mx <= 135) {
                                    const cls = (btn.className || '').toLowerCase();
                                    if (cls.includes('disabl') || cls.includes('gray') || cls.includes('muted') || cls.includes('off')) return true;
                                }
                            }
                            return false;
                        };
                        const buttons = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null);
                        for (const btn of buttons) {
                            const bt = norm(btn.innerText || btn.textContent);
                            if (!bt || bt.length > 32) continue;
                            if (!(bt.includes('aumentar') || bt.includes('increase'))) continue;
                            // Walk up 1..4 levels to verify this button strictly belongs to Dust Limit.
                            let box = btn.parentElement;
                            let matchedText = null;
                            for (let i = 0; i < 4 && box; i++) {
                                const ct = norm(box.innerText || box.textContent);
                                if (ct.length > 340) break;
                                if (hasForbidden(ct)) { matchedText = null; break; }
                                if (ct.includes('dust') && (ct.includes('limite') || ct.includes('limit') || ct.includes('maxim') || ct.includes('cap'))) {
                                    matchedText = ct;
                                    break;
                                }
                                box = box.parentElement;
                            }
                            if (!matchedText) continue;
                            if (isGrayOrDisabled(btn)) {
                                return { status: 'disabled', card: matchedText };
                            }
                            btn.click();
                            return { status: 'clicked', card: matchedText };
                        }
                        return { status: 'missing', card: '' };
                    }"""
                ) or {"status": "missing", "card": ""}
                st_code = step.get("status")
                card_txt = step.get("card", "")
                if st_code == "disabled":
                    detail = f"Limite de dust no maximo possivel ({clicks}x)"
                    break
                if st_code != "clicked":
                    detail = f"Botao Aumentar limite de dust nao localizado ({clicks}x)"
                    break
                clicks += 1
                if card_txt and card_txt == last_card_text:
                    stagnant += 1
                    if stagnant >= 2:
                        detail = f"Sem alteracao apos clique ({clicks}x)"
                        break
                else:
                    stagnant = 0
                last_card_text = card_txt
                if _pause(0.22):
                    detail = f"Interrompido ({clicks}x)"
                    break

            # Step 4: Close the Exaltation Forge modal.
            self._close_forge_modal_dom()
            _pause(0.25)
            return {"status": "done", "clicks": clicks, "detail": detail}
        except Exception as exc:
            try:
                self._close_forge_modal_dom()
            except Exception:
                pass
            return {"status": "error", "clicks": 0, "detail": str(exc)}

    def _close_forge_modal_dom(self):
        if not self.is_open():
            return False
        try:
            return bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const buttons = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null && !b.disabled);
                        for (const btn of buttons) {
                            const t = norm(btn.innerText || btn.textContent);
                            if (t === 'fechar' || t === 'close' || t === 'x' || t === '×') {
                                btn.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
            )
        except Exception:
            return False

    def click_result_ok_dom(self):
        """Click the 'OK' button inside a Victory/Death result modal via DOM fallback."""
        if not self.is_open():
            return False
        self.release_keys()
        try:
            return bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null && !b.disabled);
                        for (const btn of btns) {
                            const t = norm(btn.innerText || btn.textContent);
                            if (t !== 'ok') continue;
                            const r = btn.getBoundingClientRect();
                            if (r.left > window.innerWidth * 0.45 && r.top > window.innerHeight * 0.50) {
                                btn.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
            )
        except Exception:
            return False

    def read_char_name_dom(self):
        """Auto-detect the logged-in character name from strict scoped DOM cards (<2ms, never page banner)."""
        if not self.is_open():
            return ""
        try:
            name = self._page.evaluate(
                """() => {
                    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                    const vocBody = '(?:master\\\\s+sorcerer|elder\\\\s+druid|royal\\\\s+paladin|elite\\\\s+knight|sorcerer|druid|paladin|knight|assassin|monk)';
                    const vocExactRe = new RegExp('^' + vocBody + '$', 'i');
                    const vocLevelRe = new RegExp('^' + vocBody + ',\\\\s*(?:level|n[ií]vel)\\\\s*\\\\d+', 'i');
                    const parenCharRe = new RegExp('^([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\\' _-]{1,26})\\\\s*\\\\(' + vocBody + '\\\\)$', 'i');
                    const badExact = new Set([
                        'personagem', 'character', 'party', 'grupo', 'conta', 'ficha', 'outfit',
                        'nivel', 'level', 'entrar no jogo', 'convidar um amigo', 'amigos',
                        'diario de cacadas', 'sair', 'arena pvp', 'skills', 'vida', 'velocidade',
                        'armadura', 'experiencia', 'taxa de xp', 'magic level', 'shielding',
                        'fist fighting', 'club fighting', 'sword fighting', 'axe fighting',
                        'distance fighting', 'seja vip', 'conta gratis', 'menu', 'leilao',
                    ]);
                    const badSub = ['discord', 'wiki', 'atualiz', 'bem-vindo', 'concluida', 'conectado', 'leilao', 'anuncie', 'entre no', 'casa de', 'boosted', 'pressagio'];
                    const isGoodName = (s) => {
                        if (!s) return false;
                        const t = s.trim();
                        if (t.length < 2 || t.length > 26) return false;
                        const n = norm(t);
                        if (badExact.has(n) || vocExactRe.test(n) || vocLevelRe.test(n)) return false;
                        if (badSub.some(b => n.includes(b))) return false;
                        if (t.split(/\\s+/).length > 3) return false;
                        if (/^\\d/.test(t) || /[/:%!?]/.test(t)) return false;
                        return /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9' _-]{1,25}$/.test(t);
                    };

                    // 1. Victory / Death modal: "Knight Pintudo (Knight)"
                    const leaves = Array.from(document.querySelectorAll('div, span, td, p, strong')).filter(e => e.offsetParent !== null && e.children.length <= 1);
                    for (const el of leaves) {
                        const t = (el.textContent || '').trim();
                        if (t.length < 5 || t.length > 52) continue;
                        const m = t.match(parenCharRe);
                        if (m && isGoodName(m[1])) return m[1].trim();
                    }

                    // 2. Temple modal greeting: "Sacerdote: Bem-vindo, Player!"
                    for (const el of leaves) {
                        const t = (el.textContent || '').trim();
                        if (t.length < 12 || t.length > 220) continue;
                        const m = t.match(/bem-vindo,\\s*([^!.,\\n]{2,26})/i);
                        if (m && isGoodName(m[1])) return m[1].trim();
                    }

                    // 3. Right-hand 'Party' panel: strict small card (width <= 380, height <= 360), line right above 'Knight, level 7'
                    const headers = Array.from(document.querySelectorAll('div, span, h2, h3, header')).filter(e => e.offsetParent !== null);
                    for (const h of headers) {
                        if (norm(h.textContent) !== 'party') continue;
                        const hr = h.getBoundingClientRect();
                        if (hr.left < window.innerWidth * 0.65) continue;
                        let box = h.parentElement;
                        for (let i = 0; i < 3 && box; i++) {
                            const br = box.getBoundingClientRect();
                            if (br.width > 400 || br.height > 400) break;
                            const lines = (box.innerText || '').split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
                            for (let j = 0; j + 1 < lines.length; j++) {
                                if (vocLevelRe.test(norm(lines[j + 1])) && isGoodName(lines[j])) {
                                    return lines[j];
                                }
                            }
                            box = box.parentElement;
                        }
                    }

                    // 4. Bottom-right 'Personagem' card: strict small card (width <= 520, height <= 280), line directly before standalone vocation
                    for (const h of headers) {
                        const ht = norm(h.textContent);
                        if (ht !== 'personagem' && ht !== 'character') continue;
                        const hr = h.getBoundingClientRect();
                        if (hr.top < window.innerHeight * 0.55) continue;
                        let box = h.parentElement;
                        for (let i = 0; i < 3 && box; i++) {
                            const br = box.getBoundingClientRect();
                            if (br.width > 540 || br.height > 300) break;
                            const lines = (box.innerText || '').split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
                            for (let j = 0; j + 1 < lines.length; j++) {
                                if (vocExactRe.test(norm(lines[j + 1])) && isGoodName(lines[j])) {
                                    return lines[j];
                                }
                            }
                            box = box.parentElement;
                        }
                    }
                    return '';
                }"""
            )
            return str(name or "").strip()
        except Exception:
            return ""

    def read_party_panel_dom(self):
        """Read current party members & pending invites from the right-hand 'Party' panel on MAIN."""
        if not self.is_open():
            return {"members": [], "has_invite": False}
        try:
            res = self._page.evaluate(
                """() => {
                    const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                    const nodes = Array.from(document.querySelectorAll('div, span, h2, h3, header')).filter(e => e.offsetParent !== null);
                    let panel = null;
                    for (const el of nodes) {
                        if (norm(el.textContent) === 'party') {
                            const r = el.getBoundingClientRect();
                            if (r.left > window.innerWidth * 0.65) {
                                panel = el.parentElement;
                                for (let i = 0; i < 3 && panel; i++) {
                                    const pt = norm(panel.innerText);
                                    if (pt.includes('convidar') || pt.includes('aceitar') || pt.includes('sair da party') || pt.includes('invite')) break;
                                    panel = panel.parentElement;
                                }
                                break;
                            }
                        }
                    }
                    if (!panel) return { members: [], has_invite: false };
                    const lines = (panel.innerText || '').split(/\\r?\\n/).map(s => s.trim()).filter(Boolean);
                    const hasInvite = lines.some(l => {
                        const n = norm(l);
                        return n === 'aceitar' || n === 'accept' || n.includes('convidou') || n.includes('invited');
                    });
                    return { members: lines, has_invite: hasInvite };
                }"""
            )
            return dict(res) if isinstance(res, dict) else {"members": [], "has_invite": False}
        except Exception:
            return {"members": [], "has_invite": False}

    def invite_party_member_dom(self, nickname):
        """Invite a friend by nickname via the right-hand Party panel on MAIN (Leader only)."""
        nick = (nickname or "").strip()
        if not self.is_open() or not nick:
            return {"status": "skip", "detail": "Nickname vazio"}
        self.release_keys()
        try:
            # First check if nickname is already shown in the Party panel (already in party or invited)
            panel = self.read_party_panel_dom()
            low_nick = nick.lower()
            if any(low_nick in line.lower() for line in panel.get("members", [])):
                return {"status": "already_present", "detail": f"{nick} ja esta na party/convidado"}

            # Click '+ Convidar um amigo' button in the right-hand Party panel
            clicked_slot = bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const els = Array.from(document.querySelectorAll('button, div')).filter(e => e.offsetParent !== null);
                        for (const el of els) {
                            const t = norm(el.innerText || el.textContent);
                            if (!t || t.length > 50) continue;
                            if (t.includes('convidar um amigo') || t.includes('invite friend') || t === 'convidar') {
                                const r = el.getBoundingClientRect();
                                if (r.left > window.innerWidth * 0.65 && r.height >= 16 && r.height <= 64) {
                                    el.click();
                                    return true;
                                }
                            }
                        }
                        return false;
                    }"""
                )
            )
            if not clicked_slot:
                return {"status": "no_slot", "detail": "Botao Convidar um amigo nao encontrado"}
            time.sleep(0.25)

            # Either pick nickname directly from friend dropdown list OR fill input + confirm
            sent = bool(
                self._page.evaluate(
                    """(target) => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const want = norm(target);
                        // 1. Check if a friend row / popup button matches the nickname directly
                        const items = Array.from(document.querySelectorAll('button, li, div')).filter(e => e.offsetParent !== null);
                        for (const el of items) {
                            const t = norm(el.innerText || el.textContent);
                            if (t === want || (t.includes(want) && t.length <= want.length + 28 && (t.includes('convidar') || t.includes('invite') || el.tagName === 'BUTTON'))) {
                                const r = el.getBoundingClientRect();
                                if (r.width >= 30 && r.height >= 14 && r.height <= 64) {
                                    el.click();
                                    return true;
                                }
                            }
                        }
                        // 2. Otherwise fill visible text input inside modal/popover and click Convidar/OK
                        const inp = Array.from(document.querySelectorAll('input[type="text"], input:not([type])')).find(i => i.offsetParent !== null && !i.disabled);
                        if (inp) {
                            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                            setter.call(inp, target);
                            inp.dispatchEvent(new Event('input', { bubbles: true }));
                            inp.dispatchEvent(new Event('change', { bubbles: true }));
                            const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null && !b.disabled);
                            for (const b of btns) {
                                const bt = norm(b.innerText || b.textContent);
                                if (bt === 'convidar' || bt === 'invite' || bt === 'enviar' || bt === 'ok') {
                                    b.click();
                                    return true;
                                }
                            }
                        }
                        return false;
                    }""",
                    nick,
                )
            )
            return {"status": "invited" if sent else "not_matched", "detail": f"Convite para {nick}: {'enviado' if sent else 'aguardando'}"}
        except Exception as exc:
            return {"status": "error", "detail": str(exc)}

    def accept_party_invite_dom(self):
        """Accept an incoming Party invite via DOM on MAIN (Member only; never touches Store/Shop)."""
        if not self.is_open():
            return False
        self.release_keys()
        try:
            return bool(
                self._page.evaluate(
                    """() => {
                        const norm = s => (s || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toLowerCase().trim();
                        const forbidden = ['sun coin', 'vip', 'comprar', 'buy', 'store', 'loja', 'guild'];
                        const btns = Array.from(document.querySelectorAll('button')).filter(b => b.offsetParent !== null && !b.disabled);
                        for (const btn of btns) {
                            const bt = norm(btn.innerText || btn.textContent);
                            if (bt !== 'aceitar' && bt !== 'accept' && bt !== 'entrar na party' && bt !== 'join party') continue;
                            // Verify context belongs to Party (not Guild or Store)
                            let ctx = btn.parentElement;
                            let isParty = false;
                            for (let i = 0; i < 4 && ctx; i++) {
                                const ct = norm(ctx.innerText || ctx.textContent);
                                if (forbidden.some(f => ct.includes(f))) { isParty = false; break; }
                                if (ct.includes('party') || ct.includes('grupo') || ct.includes('convidou') || ct.includes('convite')) {
                                    isParty = true;
                                    break;
                                }
                                ctx = ctx.parentElement;
                            }
                            if (isParty) {
                                btn.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
            )
        except Exception:
            return False

    def dismiss_patch_notes(self):
        """Safely close the 'Notas da Atualização' modal once its 'Fechar' button is enabled."""
        if not self.is_open():
            return False
        try:
            return bool(
                self._page.evaluate(
                    """() => {
                        const bodyText = document.body ? document.body.innerText : '';
                        if (!bodyText.includes('Notas da Atualização')) return false;
                        const buttons = Array.from(document.querySelectorAll('button'));
                        for (const btn of buttons) {
                            const label = (btn.innerText || '').trim();
                            if (label === 'Fechar' && !btn.disabled && btn.offsetParent !== null) {
                                btn.click();
                                return true;
                            }
                        }
                        return false;
                    }"""
                )
            )
        except Exception:
            return False

    def close(self):
        self.release_keys()
        for obj, method in ((self._cdp, "detach"), (self._context, "close"), (self._pw, "stop")):
            if obj is not None:
                try:
                    getattr(obj, method)()
                except Exception:
                    pass
        self._hwnd = None
        self._cdp = None
        self._page = None
        self._context = None
        self._pw = None
