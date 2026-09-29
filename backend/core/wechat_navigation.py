"""Observe manual chat navigation without consuming or retaining input.

``start(hwnd, rectangle)`` takes physical screen coordinates including the chat
scrollbar. The region follows window translation. The rightmost 24 pixels are
treated as its scrollbar; callers can override that width at construction.
``check()`` stays true after navigation until the next ``start``. Observation
failures raise DesktopError, so callers can stop rather than trust stale state.
"""
from __future__ import annotations

import ctypes
import os
import threading
from contextlib import contextmanager

from core.wechat_desktop import DesktopError


WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x0201, 0x0204, 0x0207
WM_XBUTTONDOWN, WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x020B, 0x020A, 0x020E
WM_QUIT = 0x0012
NAVIGATION_KEYS = frozenset((0x21, 0x22, 0x23, 0x24, 0x26, 0x28))
PHYSICAL_MOUSE_MESSAGES = frozenset((WM_LBUTTONDOWN, WM_RBUTTONDOWN,
                                     WM_MBUTTONDOWN, WM_XBUTTONDOWN,
                                     WM_MOUSEWHEEL, WM_MOUSEHWHEEL))


def mouse_navigation(message, flags, point, rectangle, hit_window, target_window, scrollbar_width=24):
    """Pure filtering: only physical wheel input or scrollbar press in our chat."""
    if flags & 0x03 or hit_window != target_window:
        return False
    left, top, right, bottom = rectangle
    x, y = point
    if not (left <= x < right and top <= y < bottom):
        return False
    return message in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL) or (
        message == WM_LBUTTONDOWN and x >= max(left, right-scrollbar_width))


def keyboard_navigation(message, flags, key, foreground, target_window):
    """No text is decoded, collected, logged, or stored by this observer."""
    return (not flags & 0x12 and foreground == target_window
            and message in (WM_KEYDOWN, WM_SYSKEYDOWN) and key in NAVIGATION_KEYS)


class _Point(ctypes.Structure):
    _fields_ = [('x', ctypes.c_int32), ('y', ctypes.c_int32)]


class _MouseInput(ctypes.Structure):
    _fields_ = [('pt', _Point), ('mouseData', ctypes.c_uint32),
                ('flags', ctypes.c_uint32), ('time', ctypes.c_uint32),
                ('extra', ctypes.c_size_t)]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [('vkCode', ctypes.c_uint32), ('scanCode', ctypes.c_uint32),
                ('flags', ctypes.c_uint32), ('time', ctypes.c_uint32),
                ('extra', ctypes.c_size_t)]


class _Win32Backend:
    """Small injectable native boundary; all hook callbacks run on its thread."""
    def __init__(self):
        if os.name != 'nt':
            raise DesktopError('微信导航监视需要 Windows 桌面环境')
        from ctypes import wintypes
        self.user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        self.MSG, self.RECT = wintypes.MSG, wintypes.RECT
        self.HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int,
                                          ctypes.c_size_t, ctypes.c_ssize_t)
        signatures = {
            'SetWindowsHookExW': ([ctypes.c_int, self.HOOKPROC, ctypes.c_void_p, ctypes.c_uint32], ctypes.c_void_p),
            'CallNextHookEx': ([ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t], ctypes.c_ssize_t),
            'UnhookWindowsHookEx': ([ctypes.c_void_p], ctypes.c_int),
            'GetForegroundWindow': ([], ctypes.c_void_p),
            'WindowFromPoint': ([_Point], ctypes.c_void_p),
            'GetAncestor': ([ctypes.c_void_p, ctypes.c_uint32], ctypes.c_void_p),
            'IsWindow': ([ctypes.c_void_p], ctypes.c_int),
            'GetWindowRect': ([ctypes.c_void_p, ctypes.POINTER(self.RECT)], ctypes.c_int),
            'PeekMessageW': ([ctypes.POINTER(self.MSG), ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32], ctypes.c_int),
            'GetMessageW': ([ctypes.POINTER(self.MSG), ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32], ctypes.c_int),
            'TranslateMessage': ([ctypes.POINTER(self.MSG)], ctypes.c_int),
            'DispatchMessageW': ([ctypes.POINTER(self.MSG)], ctypes.c_ssize_t),
            'PostThreadMessageW': ([ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t], ctypes.c_int),
            'SetThreadDpiAwarenessContext': ([ctypes.c_void_p], ctypes.c_void_p),
        }
        for name, (args, result) in signatures.items():
            function = getattr(self.user32, name)
            function.argtypes, function.restype = args, result
        self.kernel32.GetCurrentThreadId.argtypes = []
        self.kernel32.GetCurrentThreadId.restype = ctypes.c_uint32
        self.kernel32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        self.kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        self.callbacks = []

    @staticmethod
    def failure(operation):
        return OSError(ctypes.get_last_error(), operation)

    def create_queue(self):
        # Match the per-monitor physical coordinates supplied by the mouse hook.
        if not self.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
            raise self.failure('SetThreadDpiAwarenessContext')
        message = self.MSG()
        self.user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        return self.kernel32.GetCurrentThreadId()

    def origin(self, hwnd):
        bounds = self.RECT()
        if not self.user32.IsWindow(hwnd) or not self.user32.GetWindowRect(hwnd, ctypes.byref(bounds)):
            raise self.failure('微信窗口已关闭')
        return bounds.left, bounds.top

    def hit_window(self, point):
        hwnd = self.user32.WindowFromPoint(_Point(*point))
        return self.user32.GetAncestor(hwnd, 2) if hwnd else None

    def foreground(self):
        return self.user32.GetForegroundWindow()

    def install(self, kind, callback):
        procedure = self.HOOKPROC(callback)
        self.callbacks.append(procedure)  # Keep callback memory alive until thread exit.
        module = self.kernel32.GetModuleHandleW(None)
        if not module:
            raise self.failure('GetModuleHandleW')
        handle = self.user32.SetWindowsHookExW(kind, procedure, module, 0)
        if not handle:
            raise self.failure('SetWindowsHookExW')
        return handle

    def unhook(self, handle):
        if not self.user32.UnhookWindowsHookEx(handle):
            raise self.failure('UnhookWindowsHookEx')

    def call_next(self, code, message, pointer):
        return self.user32.CallNextHookEx(None, code, message, pointer)

    def pump(self):
        message = self.MSG()
        result = self.user32.GetMessageW(ctypes.byref(message), None, 0, 0)
        if result == -1:
            raise self.failure('GetMessageW')
        if result:
            self.user32.TranslateMessage(ctypes.byref(message))
            self.user32.DispatchMessageW(ctypes.byref(message))
        return bool(result)

    def wake(self, thread_id):
        if not self.user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0):
            raise self.failure('PostThreadMessageW')


class NavigationMonitor:
    def __init__(self, scrollbar_width=24, *, _backend_factory=None):
        if scrollbar_width < 1:
            raise ValueError('滚动条宽度必须大于零')
        self.scrollbar_width = scrollbar_width
        self._factory = _backend_factory or _Win32Backend
        self._changed = threading.Event()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._lifecycle = threading.RLock()
        self._commit_lock = threading.RLock()
        self._committing = threading.Event()
        self._thread = None
        self._backend = None
        self._thread_id = None
        self._error = None
        self._close_error = None
        self.reason = ''

    def start(self, hwnd, rectangle):
        rectangle = tuple(rectangle)
        if (not isinstance(hwnd, int) or hwnd <= 0 or len(rectangle) != 4
                or not all(isinstance(n, int) for n in rectangle)
                or rectangle[0] >= rectangle[2] or rectangle[1] >= rectangle[3]):
            raise ValueError('需要有效的微信窗口和屏幕消息区域')
        with self._lifecycle:
            self.close()
            self._changed.clear()
            self._stop.clear()
            self._ready.clear()
            self._committing.clear()
            self._error = None
            self._close_error = None
            self.reason = ''
            self._backend = None
            self._thread_id = None
            self._thread = threading.Thread(target=self._run, args=(hwnd, rectangle),
                                            daemon=True, name='wechat-navigation')
            self._thread.start()
            if not self._ready.wait(5):
                self.close()
                raise DesktopError('微信导航监视启动超时，请重新连接')
            if self._error is not None:
                self.close()
                raise DesktopError(f'微信导航监视启动失败：{self._error}') from self._error
            if not self._thread.is_alive():
                self.close()
                raise DesktopError('微信导航监视意外退出，请重新连接')
        return self

    def _failed(self, exc):
        if self._error is None:
            self._error = exc
        self._changed.set()

    def _run(self, hwnd, rectangle):
        handles = []
        try:
            backend = self._backend = self._factory()
            self._thread_id = backend.create_queue()
            initial = backend.origin(hwnd)

            def mouse(code, message, pointer):
                try:
                    if code == 0 and message in PHYSICAL_MOUSE_MESSAGES:
                        event = ctypes.cast(pointer, ctypes.POINTER(_MouseInput)).contents
                        if not event.flags & 0x03:
                            point = (event.pt.x, event.pt.y)
                            hit = backend.hit_window(point)
                            foreground = backend.foreground()
                            if hit == hwnd:
                                origin = backend.origin(hwnd)
                                dx, dy = origin[0]-initial[0], origin[1]-initial[1]
                                region = (rectangle[0]+dx, rectangle[1]+dy, rectangle[2]+dx, rectangle[3]+dy)
                                l, t, r, b = region
                                in_messages = l <= point[0] < r and t <= point[1] < b
                                # A plain click on the current message surface
                                # does not edit the draft, change recipient, or
                                # navigate history. The caller still verifies
                                # visual continuity. Other WeChat operations
                                # are manual takeover.
                                takeover = (not in_messages or message != WM_LBUTTONDOWN
                                            or mouse_navigation(message, event.flags, point, region,
                                                                hit, hwnd, self.scrollbar_width))
                                if takeover or self._committing.is_set():
                                    self.reason = self.reason or '鼠标编辑、切换或翻看微信'
                                    self._changed.set()
                                    if self._committing.is_set():
                                        return 1
                            elif self._committing.is_set() and foreground == hwnd:
                                self.reason = self.reason or '发送瞬间窗口焦点切换'
                                self._changed.set()
                                return 1
                except Exception as exc:
                    self._failed(exc)
                return backend.call_next(code, message, pointer)

            def keyboard(code, message, pointer):
                try:
                    if code == 0 and message in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        event = ctypes.cast(pointer, ctypes.POINTER(_KeyboardInput)).contents
                        foreground = backend.foreground()
                        if not event.flags & 0x12 and foreground == hwnd:
                            self.reason = self.reason or '键盘操作微信'
                            self._changed.set()
                            if self._committing.is_set():
                                return 1
                        if (not event.flags & 0x12 and event.vkCode in NAVIGATION_KEYS
                                and keyboard_navigation(message, event.flags, event.vkCode, foreground, hwnd)):
                            self._changed.set()
                except Exception as exc:
                    self._failed(exc)
                return backend.call_next(code, message, pointer)

            handles.append(backend.install(14, mouse))
            handles.append(backend.install(13, keyboard))
            self._ready.set()
            while not self._stop.is_set() and backend.pump():
                pass
            if not self._stop.is_set():
                raise RuntimeError('导航监视消息循环意外结束')
        except Exception as exc:
            self._failed(exc)
        finally:
            for handle in reversed(handles):
                try:
                    self._backend.unhook(handle)
                except Exception as exc:
                    if self._close_error is None:
                        self._close_error = exc
                    self._failed(exc)
            self._ready.set()

    def check(self):
        if self._error is not None:
            raise DesktopError(f'微信导航监视失效，请暂停并重新连接：{self._error}') from self._error
        if self._thread is None or not self._thread.is_alive():
            raise DesktopError('微信导航监视尚未启动或已经关闭')
        return self._changed.is_set()

    @contextmanager
    def commit(self):
        """Briefly block physical input while the caller performs one send click."""
        with self._commit_lock:
            if self.check():
                raise DesktopError('检测到人工操作，客服已暂停；本次未发送')
            self._committing.set()
            # Close the check/set race: an event arriving between the two sets
            # _changed, and an event arriving later is temporarily swallowed.
            if self._changed.is_set():
                self._committing.clear()
                raise DesktopError('检测到人工操作，客服已暂停；本次未发送')
            try:
                yield
            finally:
                self._committing.clear()

    def close(self):
        with self._lifecycle:
            thread = self._thread
            if thread is None:
                if self._close_error is not None:
                    raise DesktopError(f'微信导航监视关闭失败，系统钩子可能仍在运行：{self._close_error}') from self._close_error
                return
            self._stop.set()
            self._committing.clear()
            wake_error = None
            if thread.is_alive() and self._backend is not None and self._thread_id is not None:
                try:
                    self._backend.wake(self._thread_id)
                except Exception as exc:
                    wake_error = exc
            thread.join(3)
            if thread.is_alive():
                self._failed(wake_error or RuntimeError('导航监视关闭超时'))
                raise DesktopError('微信导航监视尚未退出，请停止后端服务') from self._error
            self._thread = None
            self._thread_id = None
            # Keep callback memory alive when Windows reported an unhook
            # failure. A repeated close reports the retained error.
            if self._close_error is None:
                self._backend = None
            if self._close_error is not None:
                raise DesktopError(f'微信导航监视关闭失败，系统钩子可能仍在运行：{self._close_error}') from self._close_error
