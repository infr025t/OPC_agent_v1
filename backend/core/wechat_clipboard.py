"""Materialize clipboard payloads before WeChat input verification.

Never put a delayed OLE IDataObject back on the clipboard: some Windows/WeChat
providers recursively render that object and can crash the hosting process.
Native payloads are copied first, including an independent bitmap handle.
"""
from __future__ import annotations

import ctypes
import time
from contextlib import contextmanager
from ctypes import wintypes

from core.wechat_desktop import NotSentError


class ClipboardBackup:
    def __init__(self):
        import win32clipboard
        self.clipboard = win32clipboard
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        for dll, name, args, result in (
            (self.user, 'GetClipboardData', [wintypes.UINT], wintypes.HANDLE),
            (self.user, 'SetClipboardData', [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE),
            (self.user, 'GetClipboardOwner', [], wintypes.HWND),
            (self.user, 'IsWindow', [wintypes.HWND], wintypes.BOOL),
            (self.user, 'CopyImage', [wintypes.HANDLE, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT], wintypes.HANDLE),
            (self.kernel, 'GlobalSize', [wintypes.HANDLE], ctypes.c_size_t),
            (self.kernel, 'GlobalLock', [wintypes.HANDLE], ctypes.c_void_p),
            (self.kernel, 'GlobalUnlock', [wintypes.HANDLE], wintypes.BOOL),
            (self.kernel, 'GlobalAlloc', [wintypes.UINT, ctypes.c_size_t], wintypes.HANDLE),
            (self.kernel, 'GlobalFree', [wintypes.HANDLE], wintypes.HANDLE),
            (self.gdi, 'DeleteObject', [wintypes.HANDLE], wintypes.BOOL),
        ):
            function = getattr(dll, name)
            function.argtypes, function.restype = args, result
        self.payloads = []

    @contextmanager
    def opened(self):
        for attempt in range(50):
            try:
                self.clipboard.OpenClipboard()
                break
            except Exception:
                if attempt == 49:
                    raise NotSentError('剪贴板正在被其他程序使用，未点击发送') from None
                time.sleep(.02)
        try:
            yield
        finally:
            self.clipboard.CloseClipboard()

    def capture(self):
        try:
            with self.opened():
                owner = self.user.GetClipboardOwner()
                owner_alive = bool(owner and self.user.IsWindow(owner))
                formats = []
                ident = 0
                while True:
                    ident = self.clipboard.EnumClipboardFormats(ident)
                    if not ident:
                        break
                    formats.append(ident)
                for ident in formats:
                    name = self.clipboard.GetClipboardFormatName(ident) if ident >= 0xC000 else ''
                    # These identify the old OLE owner, not a user payload.
                    if name in ('DataObject', 'Ole Private Data'):
                        continue
                    handle = self.user.GetClipboardData(ident)
                    if not handle and not owner_alive:
                        # A dead delayed-render owner advertises formats with
                        # no retrievable data. There is no user payload to back
                        # up; restoring the materialized formats also removes
                        # these unusable OLE placeholders.
                        continue
                    if ident == 2:  # CF_BITMAP owns a GDI object, not HGLOBAL.
                        duplicate = self.user.CopyImage(handle, 0, 0, 0, 0x2000) if handle else None
                        if not duplicate:
                            raise ValueError('无法备份剪贴板图片')
                        self.payloads.append((ident, 'bitmap', duplicate))
                        continue
                    if ident in (3, 9, 14, 0x82, 0x83, 0x8E):
                        raise ValueError('当前剪贴板包含未支持的句柄格式')
                    size = self.kernel.GlobalSize(handle) if handle else 0
                    if not size:
                        # DIB aliases may be synthesized from CF_BITMAP later.
                        if ident in (8, 17) and any(kind == 'bitmap' for _, kind, _ in self.payloads):
                            continue
                        raise ValueError('剪贴板格式未能完整读取')
                    if size > 64 * 1024 * 1024:
                        raise ValueError('剪贴板内容过大')
                    pointer = self.kernel.GlobalLock(handle)
                    if not pointer:
                        raise ValueError('无法锁定剪贴板数据')
                    try:
                        self.payloads.append((ident, 'memory', ctypes.string_at(pointer, size)))
                    finally:
                        self.kernel.GlobalUnlock(handle)
        except Exception:
            self.dispose()
            raise NotSentError('无法安全备份当前剪贴板，请复制一段普通文字后重试；未点击发送') from None

    def restore(self):
        # Allocate before EmptyClipboard so allocation failure leaves the current
        # clipboard untouched and all original payloads still available to retry.
        handles = []
        try:
            for ident, kind, data in self.payloads:
                if kind == 'bitmap':
                    handle = self.user.CopyImage(data, 0, 0, 0, 0x2000)
                else:
                    handle = self.kernel.GlobalAlloc(0x42, len(data))
                    pointer = self.kernel.GlobalLock(handle) if handle else None
                    if pointer:
                        ctypes.memmove(pointer, data, len(data))
                        self.kernel.GlobalUnlock(handle)
                    else:
                        if handle:
                            self.kernel.GlobalFree(handle)
                        handle = None
                if not handle:
                    raise RuntimeError('剪贴板恢复内存分配失败')
                handles.append([ident, kind, handle])
            with self.opened():
                self.clipboard.EmptyClipboard()
                for item in handles:
                    ident, kind, handle = item
                    if not self.user.SetClipboardData(ident, handle):
                        raise RuntimeError('剪贴板恢复失败')
                    item[2] = None  # Windows now owns this handle.
        finally:
            for _, kind, handle in handles:
                if handle:
                    self.gdi.DeleteObject(handle) if kind == 'bitmap' else self.kernel.GlobalFree(handle)

    def dispose(self):
        for _, kind, data in self.payloads:
            if kind == 'bitmap':
                self.gdi.DeleteObject(data)
        self.payloads = []
