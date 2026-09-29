import ctypes
import queue
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

from core.wechat_desktop import DesktopError
from core.wechat_navigation import (
    NavigationMonitor, _KeyboardInput, _MouseInput, _Point, _Win32Backend,
    WM_KEYDOWN, WM_SYSKEYDOWN, WM_LBUTTONDOWN, WM_MOUSEWHEEL, WM_MOUSEHWHEEL,
    keyboard_navigation, mouse_navigation,
)


class NavigationFilterTests(unittest.TestCase):
    def test_only_physical_wheel_in_visible_target_chat_counts(self):
        region = (100, 200, 500, 600)
        for message in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
            self.assertTrue(mouse_navigation(message, 0, (250, 400), region, 7, 7))
            for point in ((99, 400), (500, 400), (250, 199), (250, 600)):
                self.assertFalse(mouse_navigation(message, 0, point, region, 7, 7))
            self.assertFalse(mouse_navigation(message, 0, (250, 400), region, 9, 7))
            for flags in (1, 2, 3):
                self.assertFalse(mouse_navigation(message, flags, (250, 400), region, 7, 7))

    def test_scrollbar_press_is_detected_without_tracking_drag_motion(self):
        region = (100, 200, 500, 600)
        self.assertTrue(mouse_navigation(WM_LBUTTONDOWN, 0, (490, 400), region, 7, 7))
        self.assertFalse(mouse_navigation(WM_LBUTTONDOWN, 0, (470, 400), region, 7, 7))
        self.assertFalse(mouse_navigation(0x0200, 0, (490, 400), region, 7, 7))
        self.assertFalse(mouse_navigation(WM_LBUTTONDOWN, 1, (490, 400), region, 7, 7))
        self.assertFalse(mouse_navigation(WM_LBUTTONDOWN, 0, (490, 400), region, 9, 7))

    def test_only_navigation_keydowns_in_foreground_target_count(self):
        for key in (0x21, 0x22, 0x23, 0x24, 0x26, 0x28):
            for message in (WM_KEYDOWN, WM_SYSKEYDOWN):
                self.assertTrue(keyboard_navigation(message, 0, key, 7, 7))
                self.assertFalse(keyboard_navigation(message, 0, key, 9, 7))
                for flags in (0x10, 0x02, 0x12):
                    self.assertFalse(keyboard_navigation(message, flags, key, 7, 7))
            self.assertFalse(keyboard_navigation(0x0101, 0, key, 7, 7))
        for key in (0x41, 0x20, 0x0D):
            self.assertFalse(keyboard_navigation(WM_KEYDOWN, 0, key, 7, 7))

    def test_native_structures_preserve_pointer_sized_extra_info(self):
        pointer_size = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(_Point), 8)
        self.assertEqual(ctypes.sizeof(_MouseInput), 32 if pointer_size == 8 else 24)
        self.assertEqual(ctypes.sizeof(_KeyboardInput), 24 if pointer_size == 8 else 20)
        large = (1 << (pointer_size*8-1)) + 123
        self.assertEqual(_KeyboardInput(extra=large).extra, large)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows callback ABI')
    def test_native_hook_abi_preserves_pointer_width_without_installing_hooks(self):
        backend = _Win32Backend()  # Declares API types only; makes no desktop calls.
        large = (1 << (ctypes.sizeof(ctypes.c_void_p)*8-3)) + 123
        callback = backend.HOOKPROC(lambda code, message, pointer: pointer)
        self.assertEqual(callback(0, 0, large), large)
        self.assertIs(backend.user32.SetWindowsHookExW.restype, ctypes.c_void_p)
        self.assertIs(backend.user32.CallNextHookEx.restype, ctypes.c_ssize_t)


class FakeBackend:
    def __init__(self, fail_kind=None, fail_unhook=False):
        self.events = queue.Queue()
        self.callbacks = {}
        self.installed, self.unhooked, self.forwarded = [], [], []
        self.fail_kind = fail_kind
        self.fail_unhook = fail_unhook
        self.position = (100, 100)
        self.hit = self.front = 7
        self.wakes = 0

    def create_queue(self):
        return 1234

    def origin(self, hwnd):
        if self.position is None:
            raise OSError('window disappeared')
        return self.position

    def hit_window(self, point):
        return self.hit

    def foreground(self):
        return self.front

    def install(self, kind, callback):
        if kind == self.fail_kind:
            raise OSError('cannot install hook')
        self.callbacks[kind] = callback
        handle = (1 << 42) + kind
        self.installed.append(handle)
        return handle

    def unhook(self, handle):
        self.unhooked.append(handle)
        if self.fail_unhook:
            raise OSError('cannot unhook')

    def call_next(self, code, message, pointer):
        self.forwarded.append((code, message))
        return 4321

    def pump(self):
        event = self.events.get()
        if event is None:
            return False
        event()
        return True

    def wake(self, thread_id):
        self.wakes += 1
        self.events.put(None)

    def emit(self, kind, message, data, code=0):
        finished = threading.Event()
        result = []
        def deliver():
            result.append(self.callbacks[kind](code, message, ctypes.addressof(data)))
            finished.set()
        self.events.put(deliver)
        if not finished.wait(1):
            raise AssertionError('test event was not delivered')
        return result[0]


class NavigationLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.monitor = NavigationMonitor(_backend_factory=lambda: self.backend)

    def tearDown(self):
        self.monitor.close()

    def test_change_is_sticky_and_all_events_continue_down_hook_chain(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.assertFalse(self.monitor.check())
        event = _MouseInput(pt=_Point(250, 400))
        self.assertEqual(self.backend.emit(14, WM_MOUSEWHEEL, event), 4321)
        self.assertTrue(self.monitor.check())
        self.backend.emit(13, WM_KEYDOWN, _KeyboardInput(vkCode=0x41))
        self.assertTrue(self.monitor.check())
        self.assertEqual(len(self.backend.forwarded), 2)

    def test_clicking_another_app_during_listening_is_not_wechat_takeover(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.hit = 99
        event = _MouseInput(pt=_Point(20, 20))
        self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, event), 4321)
        self.assertFalse(self.monitor.check())

    def test_clicking_wechat_sidebar_is_manual_takeover(self):
        self.monitor.start(7, (100, 200, 500, 600))
        event = _MouseInput(pt=_Point(20, 20))
        self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, event), 4321)
        self.assertTrue(self.monitor.check())

    def test_plain_message_click_does_not_interrupt_listening(self):
        self.monitor.start(7, (100, 200, 500, 600))
        event = _MouseInput(pt=_Point(250, 400))
        self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, event), 4321)
        self.assertFalse(self.monitor.check())

    def test_message_context_menu_is_manual_takeover(self):
        self.monitor.start(7, (100, 200, 500, 600))
        event = _MouseInput(pt=_Point(250, 400))
        self.assertEqual(self.backend.emit(14, 0x0204, event), 4321)
        self.assertTrue(self.monitor.check())

    def test_outside_focus_race_is_blocked_during_send_commit(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.hit = 99
        with self.monitor.commit():
            event = _MouseInput(pt=_Point(20, 20))
            self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, event), 1)
        self.assertTrue(self.monitor.check())

    def test_commit_suppresses_physical_input_but_forwards_injected_input(self):
        self.monitor.start(7, (100, 200, 500, 600))
        with self.monitor.commit():
            physical = _MouseInput(pt=_Point(20, 20))
            self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, physical), 1)
            injected = _MouseInput(pt=_Point(250, 400), flags=1)
            self.assertEqual(self.backend.emit(14, WM_LBUTTONDOWN, injected), 4321)
        self.assertTrue(self.monitor.check())
        with self.assertRaisesRegex(DesktopError, '人工操作'):
            with self.monitor.commit():
                self.fail('已发生人工操作时不应进入提交阶段')

    def test_covered_chat_injected_input_and_negative_hook_codes_are_ignored(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.hit = self.backend.front = 99
        self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(250, 400)))
        self.backend.hit = self.backend.front = 7
        self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(250, 400), flags=1))
        self.backend.emit(13, WM_KEYDOWN, _KeyboardInput(vkCode=0x22, flags=0x10))
        self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(250, 400)), code=-1)
        self.assertFalse(self.monitor.check())
        self.assertEqual(len(self.backend.forwarded), 4)

    def test_mouse_region_follows_window_translation(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.position = (600, 500)
        self.backend.hit = self.backend.front = 99
        self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(250, 400)))
        self.assertFalse(self.monitor.check())
        self.backend.hit = self.backend.front = 7
        self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(750, 800)))
        self.assertTrue(self.monitor.check())

    def test_close_joins_thread_unhooks_both_and_is_idempotent(self):
        self.monitor.start(7, (100, 200, 500, 600))
        thread = self.monitor._thread
        self.monitor.close()
        self.assertFalse(thread.is_alive())
        self.assertEqual(self.backend.unhooked, list(reversed(self.backend.installed)))
        self.monitor.close()
        self.assertEqual(self.backend.wakes, 1)
        with self.assertRaises(DesktopError):
            self.monitor.check()

    def test_unhook_failure_is_reported_retained_and_close_remains_idempotent(self):
        backend = FakeBackend(fail_unhook=True)
        monitor = NavigationMonitor(_backend_factory=lambda: backend)
        monitor.start(7, (100, 200, 500, 600))
        with self.assertRaisesRegex(DesktopError, '关闭失败.*cannot unhook'):
            monitor.close()
        self.assertEqual(backend.unhooked, list(reversed(backend.installed)))
        with self.assertRaisesRegex(DesktopError, '监视失效.*cannot unhook'):
            monitor.check()
        with self.assertRaisesRegex(DesktopError, '关闭失败.*cannot unhook'):
            monitor.close()
        self.assertEqual(backend.unhooked, list(reversed(backend.installed)))

    def test_second_hook_failure_releases_first_and_reports_startup_error(self):
        self.backend.fail_kind = 13
        with self.assertRaisesRegex(DesktopError, '启动失败'):
            self.monitor.start(7, (100, 200, 500, 600))
        self.assertEqual(self.backend.unhooked, self.backend.installed)
        self.assertIsNone(self.monitor._thread)

    def test_callback_failure_is_visible_and_never_suppresses_input(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.position = None
        result = self.backend.emit(14, WM_MOUSEWHEEL, _MouseInput(pt=_Point(250, 400)))
        self.assertEqual(result, 4321)
        with self.assertRaisesRegex(DesktopError, '监视失效'):
            self.monitor.check()

    def test_unexpected_message_loop_exit_reports_error_and_unhooks(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.events.put(None)
        self.monitor._thread.join(1)
        with self.assertRaisesRegex(DesktopError, '意外结束'):
            self.monitor.check()
        self.assertEqual(self.backend.unhooked, list(reversed(self.backend.installed)))

    def test_restart_clears_changed_flag_and_does_not_leak_hooks(self):
        self.monitor.start(7, (100, 200, 500, 600))
        self.backend.emit(13, WM_KEYDOWN, _KeyboardInput(vkCode=0x22))
        self.assertTrue(self.monitor.check())
        previous = self.backend
        self.backend = FakeBackend()
        self.monitor.start(7, (100, 200, 500, 600))
        self.assertEqual(previous.unhooked, list(reversed(previous.installed)))
        self.assertFalse(self.monitor.check())


if __name__ == '__main__':
    unittest.main()
