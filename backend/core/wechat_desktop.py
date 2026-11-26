"""Conservative UIA adapter for an already opened Weixin 4.x private chat.

No process injection, credential extraction, global hotkeys or coordinate clicks.
Unsupported/ambiguous controls are a connection error, never a successful send.
"""
from __future__ import annotations

import hashlib
import os
import time


class DesktopError(RuntimeError):
    pass


class NotSentError(DesktopError):
    """The send action definitely did not reach the irreversible click."""


def desktop_status():
    """Report desktop visibility without reading windows or changing focus."""
    if os.name != 'nt':
        return {'available': False, 'message': '个人微信接入需要 Windows 桌面环境'}
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.GetProcessWindowStation.restype = wintypes.HANDLE
    user32.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    user32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def object_name(handle):
        buffer = ctypes.create_unicode_buffer(256)
        needed = wintypes.DWORD()
        if user32.GetUserObjectInformationW(handle, 2, buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):
            return buffer.value
        return ''

    station = object_name(user32.GetProcessWindowStation())
    desktop = object_name(user32.GetThreadDesktop(kernel32.GetCurrentThreadId()))
    if station.lower() != 'winsta0' or desktop.lower() != 'default':
        return {'available': False,
                'message': '后台无法访问你当前的桌面。请关闭此后台，在电脑桌面上双击 start_project.cmd 重新启动，再连接微信。'}
    return {'available': True, 'message': '后台可访问当前桌面'}


def require_interactive_desktop():
    status = desktop_status()
    if not status['available']:
        raise DesktopError(status['message'])


class WeChatDesktop:
    def _chat(self, target):
        if os.name != 'nt':
            raise DesktopError('个人微信接入需要 Windows 桌面环境')
        require_interactive_desktop()
        try:
            import psutil
            from pywinauto import Desktop
        except ImportError:
            raise DesktopError('缺少桌面依赖，请安装 backend/requirements-wechat.txt') from None
        matches = []
        found_process = False
        for window in Desktop(backend='uia').windows():
            try:
                if psutil.Process(window.process_id()).name().lower() != 'weixin.exe':
                    continue
                found_process = True
                headers = [e for e in window.descendants(control_type='Text')
                           if e.element_info.automation_id.endswith('.current_chat_name_label')]
                if len(headers) != 1 or headers[0].window_text() != target:
                    continue
                groups = [e for e in window.descendants(control_type='Text')
                          if e.element_info.automation_id.endswith('.current_chat_count_label')
                          and e.window_text().strip()]
                if groups:
                    raise DesktopError('仅接待一对一聊天，当前窗口为群聊')
                lists = [e for e in window.descendants(control_type='List') if e.window_text() in ('消息', 'Messages', '訊息')]
                edits = [e for e in window.descendants(control_type='Edit') if e.element_info.automation_id == 'chat_input_field']
                if len(lists) == 1 and len(edits) == 1:
                    matches.append((window, lists[0], edits[0]))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if len(matches) != 1:
            if not found_process:
                raise DesktopError('未找到运行中的微信 4.x，请先在本机登录微信')
            raise DesktopError('无法唯一识别指定联系人的消息列表和输入框。请打开该私聊；若微信不提供可访问性控件，此版本暂无法接入。')
        return matches[0]

    def snapshot(self, target):
        window, messages, _ = self._chat(target)
        rows = []
        for item in messages.children(control_type='ListItem')[-100:]:
            runtime = item.element_info.runtime_id
            if not runtime:
                raise DesktopError('消息缺少稳定标识，无法安全监听')
            content = item.window_text()
            ident = hashlib.sha256(f'{window.handle}:{runtime}:{content}'.encode()).hexdigest()
            # Only accept a text bubble explicitly exposing this contact's avatar.
            avatars = [b for b in item.descendants(control_type='Button') if b.window_text().strip() and b.is_visible()]
            incoming = outgoing = False
            if item.class_name() == 'mmui::ChatTextItemView' and len(avatars) == 1:
                avatar = avatars[0]
                bounds = messages.rectangle()
                middle = (bounds.left + bounds.right) / 2
                incoming = avatar.window_text() == target and avatar.rectangle().right < middle
                outgoing = avatar.window_text() != target and avatar.rectangle().left > middle
            rows.append({'id': ident, 'text': content[:8000], 'incoming': incoming, 'outgoing': outgoing})
        return {'window': window.handle, 'messages': rows}

    def send(self, target, text, expected_window, stop):
        window, _, edit = self._chat(target)
        if window.handle != expected_window:
            raise NotSentError('微信窗口已经变化，请重新连接')
        if stop.is_set():
            raise NotSentError('客服已暂停，未发送')
        if edit.get_value().strip():
            raise NotSentError('微信输入框中已有草稿，请先处理草稿再发送')
        buttons = [b for b in window.descendants(control_type='Button') if b.window_text() in ('发送(S)', 'Send(S)', '发送', 'Send')]
        if len(buttons) != 1:
            raise NotSentError('无法唯一识别发送按钮，未发送')
        before = {row['id'] for row in self.snapshot(target)['messages']}
        if stop.is_set():
            raise NotSentError('客服已暂停，未发送')
        if edit.get_value().strip():
            raise NotSentError('输入框新增了人工草稿，未发送')
        edit.set_edit_text(text)
        current, _, current_edit = self._chat(target)
        if current.handle != expected_window or current_edit.get_value() != text or stop.is_set():
            raise NotSentError('发送前校验失败，内容保留为微信草稿')
        buttons[0].invoke()
        for _ in range(10):
            result = self.snapshot(target)
            if any(r['id'] not in before and r.get('outgoing') and r['text'] == text for r in result['messages']):
                return
            time.sleep(0.2)
        raise DesktopError('发送操作已提交，但无法确认结果；请在微信核对，系统不会自动重发')


def desktop_call(fn, *args):
    """Each serialized worker call owns its COM initialization."""
    if os.name != 'nt':
        return fn(*args)
    try:
        import pythoncom
    except ImportError:
        raise DesktopError('缺少桌面依赖，请安装 backend/requirements-wechat.txt') from None
    pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    try:
        return fn(*args)
    finally:
        pythoncom.CoUninitialize()
