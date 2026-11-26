"""Local Windows OCR bridge for Weixin versions without accessible chat controls.

All coordinates are calibrated against a particular window size. Screenshots stay
in memory and are never passed to the language model. Unknown layouts fail closed.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import asyncio
import io
import re
import time
import subprocess
import sys
from pathlib import Path
import unicodedata
import uuid
from difflib import SequenceMatcher
from contextlib import nullcontext

from core.wechat_desktop import DesktopError, NotSentError, require_interactive_desktop


class TrackingContinuityError(DesktopError):
    """The read-only frame cannot yet be aligned with the previous messages."""


def normalized(text):
    return ''.join(unicodedata.normalize('NFKC', text).split())


def normalized_identity(text):
    """Normalize OCR framing noise without merging distinct contact names."""
    value = unicodedata.normalize('NFC', text).replace('\u00a0', ' ')
    return ' '.join(value.split())


def ocr_text_matches(expected, observed):
    """Match OCR-inserted CJK spacing without merging ASCII words or NFKC text."""
    expected = unicodedata.normalize('NFC', expected).strip()
    observed = unicodedata.normalize('NFC', observed).strip()
    pattern = ['^']
    index = 0
    while index < len(expected):
        char = expected[index]
        if char.isspace():
            while index + 1 < len(expected) and expected[index + 1].isspace():
                index += 1
            pattern.append(r'\s+')
        else:
            pattern.append(re.escape(char))
            if index + 1 < len(expected) and not expected[index + 1].isspace():
                next_char = expected[index + 1]
                cjk = lambda value: ('\u3400' <= value <= '\u9fff'
                                     or '\uf900' <= value <= '\ufaff')
                if cjk(char) or cjk(next_char) or unicodedata.category(char).startswith('P') \
                        or unicodedata.category(next_char).startswith('P'):
                    pattern.append(r'\s*')
        index += 1
    pattern.append('$')
    return re.fullmatch(''.join(pattern), observed) is not None


def ocr_typed_text_matches(expected, observed):
    """Read-only, post-click OCR evidence; never authorize a send with this."""
    if ocr_text_matches(expected, observed):
        return True

    def core(value):
        value = unicodedata.normalize('NFC', value)
        return ''.join(char for char in value
                       if not char.isspace() and not unicodedata.category(char).startswith('P'))

    expected_core, observed_core = core(expected), core(observed)
    if len(expected_core) < 12 or not observed_core:
        return False
    if re.findall(r'[A-Za-z0-9]+', expected_core) != re.findall(r'[A-Za-z0-9]+', observed_core):
        return False
    if abs(len(expected_core) - len(observed_core)) > max(2, round(len(expected_core) * .08)):
        return False
    if expected_core[:3] != observed_core[:3] or expected_core[-2:] != observed_core[-2:]:
        return False
    return SequenceMatcher(None, expected_core, observed_core, autojunk=False).ratio() >= .88


def ordered_ocr_lines(lines):
    """Use word geometry when Windows OCR reports fragments out of order."""
    import statistics
    words = [word for line in lines for word in line.get('words', [])]
    if not words:
        return lines
    unit = statistics.median(word['rect'][3] for word in words)
    rows = []
    for word in sorted(words, key=lambda word: word['rect'][1] + word['rect'][3] / 2):
        center = word['rect'][1] + word['rect'][3] / 2
        if not rows or abs(center - rows[-1][0]) > max(3, unit * .55):
            rows.append([center, [word]])
        else:
            rows[-1][1].append(word)
    result = []
    for _, row in rows:
        row.sort(key=lambda word: word['rect'][0])
        result.append({'text': ' '.join(word['text'] for word in row), 'words': row})
    return result


def bubble_signature(image, direction):
    """Stable local glyph identity independent of OCR spelling and position.

    Only the hash is retained. No screenshot or pixel data is persisted.
    Exact glyph identity keeps a read-only OCR variation from creating a new
    customer message, without fuzzy-matching distinct customer messages.
    """
    import numpy as np
    gray = np.asarray(image.convert('L'))
    margin = min(8, max(1, min(image.size) // 5))
    inner = gray[margin:-margin, margin:-margin]
    if not inner.size:
        return None
    background = int(np.bincount(inner.reshape(-1)).argmax())
    ink = inner > background + 50 if direction == 'incoming' else inner < background - 50
    points = np.argwhere(ink)
    if len(points) < 4:
        return None
    top, left = points.min(axis=0)
    bottom, right = points.max(axis=0) + 1
    glyphs = ink[top:bottom, left:right]
    shape = f'{glyphs.shape[0]}:{glyphs.shape[1]}:'.encode()
    return hashlib.sha256(shape + np.packbits(glyphs).tobytes()).hexdigest()


class LocalOCR:
    def __init__(self):
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
        self.engine = OcrEngine.try_create_from_language(Language('zh-Hans-CN'))
        if self.engine is None:
            raise DesktopError('Windows 缺少中文文字识别组件，请先安装简体中文语言的 OCR 功能')

    def read_detail(self, image):
        from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
        from winrt.windows.storage.streams import DataWriter
        from PIL import Image, ImageOps
        from winrt.windows.media.ocr import OcrEngine
        image = image.convert('L')
        histogram = image.histogram()
        background = max(range(256), key=lambda value: histogram[value])
        if background < 128:
            image = ImageOps.invert(image)
        image = ImageOps.autocontrast(image, cutoff=.5)
        # Small labels need more pixels; a dark corner must not invert an
        # otherwise light text region. Keep coordinates in the original crop.
        scale = min(2, (OcrEngine.max_image_dimension - 20) / max(image.size))
        scaled_width, scaled_height = max(1, round(image.width*scale)), max(1, round(image.height*scale))
        scale_x, scale_y = scaled_width/image.width, scaled_height/image.height
        resample = Image.Resampling.NEAREST if image.height <= 96 else Image.Resampling.BICUBIC
        image = ImageOps.expand(image.resize((scaled_width, scaled_height), resample),
                                border=10, fill=255).convert('RGBA')
        with DataWriter() as writer:
            writer.write_bytes(image.tobytes('raw', 'BGRA'))
            bitmap = SoftwareBitmap.create_copy_with_alpha_from_buffer(
                writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height, BitmapAlphaMode.IGNORE)
        with bitmap:
            async def recognize():
                return await asyncio.wait_for(self.engine.recognize_async(bitmap), 10)
            try:
                result = asyncio.run(recognize())
            except TimeoutError:
                raise DesktopError('本地文字识别超时，请重新连接') from None
            lines = []
            for line in result.lines:
                words = []
                for word in line.words:
                    bounds = word.bounding_rect
                    words.append({'text': word.text,
                                  'rect': ((bounds.x-10)/scale_x, (bounds.y-10)/scale_y,
                                           bounds.width/scale_x, bounds.height/scale_y)})
                lines.append({'text': line.text, 'words': words})
            lines = ordered_ocr_lines(lines)
            return {'text': '\n'.join(line['text'] for line in lines), 'lines': lines}

    def read(self, image):
        return self.read_detail(image)['text']


def identity_matches(expected, detail, image, reject_suffix=False):
    """Compare a title using OCR token geometry, preserving real spaces."""
    import statistics
    import numpy as np
    expected = unicodedata.normalize('NFC', expected).strip()
    lines = [line for line in detail.get('lines', []) if line.get('words')]
    if not expected or len(lines) != 1:
        return False
    words = lines[0]['words']
    tokens = []
    for word in words:
        text = ''.join(c for c in unicodedata.normalize('NFC', word['text']) if not c.isspace())
        if text:
            tokens.append((text, tuple(word['rect'])))
    expected_chars = ''.join(c for c in expected if not c.isspace())
    if not tokens or ''.join(text for text, _ in tokens) != expected_chars:
        return False
    expected_spaces = set()
    seen = 0
    for index, char in enumerate(expected):
        if char.isspace():
            if seen and any(not following.isspace() for following in expected[index+1:]):
                expected_spaces.add(seen)
        else:
            seen += 1
    char_sizes = [width/max(1, len(text)) for text, (_, _, width, height) in tokens]
    char_sizes += [height for _, (_, _, width, height) in tokens]
    unit = statistics.median(size for size in char_sizes if size > 0)
    observed_spaces = set()
    boundary = 0
    for (text, (x, y, width, height)), (_, (nx, ny, nwidth, nheight)) in zip(tokens, tokens[1:]):
        boundary += len(text)
        gap = max(0.0, nx-(x+width)) / unit
        if .30 < gap < .55:
            return False
        if gap >= .55:
            observed_spaces.add(boundary)
    if observed_spaces != expected_spaces:
        return False
    if reject_suffix:
        _, (x, y, width, height) = tokens[-1]
        left = max(0, int(round(x+width))+2)
        right = min(image.width, left+max(8, int(round(unit*3))))
        top = max(0, int(y)-3)
        bottom = min(image.height, int(round(y+height))+3)
        if right > left and bottom > top:
            crop = image.convert('RGB')
            background = max(crop.getcolors(crop.width*crop.height), key=lambda item:item[0])[1]
            pixels = np.asarray(crop).astype('int16')
            diff = np.max(np.abs(pixels-background), axis=2)
            gray = np.asarray(crop.convert('L'))
            if int(((diff[top:bottom,left:right] > 20)
                    & (gray[top:bottom,left:right] > 70)).sum()) >= 2:
                return False
    return True


def default_layout(width, height):
    # Suggestions only; frontend shows all regions before the user saves them.
    def rect(a, b, c, d):
        return [round(width*a), round(height*b), round(width*c), round(height*d)]
    return {'width': width, 'height': height, 'title': rect(.325, .04, .85, .095),
            'messages': rect(.34, .105, .98, .767), 'input': rect(.345, .785, .97, .925),
            'send': rect(.918, .935, .971, .974)}


def text_bubbles(image):
    """Find solid-colour dark-theme text bubbles; skip photos/cards/voice bubbles.

    Colour components at half resolution avoid recognizing text inside photos.
    A text bubble must have a large uniform interior and a consistent edge.
    """
    small = image.convert('RGB').resize((image.width//2, image.height//2))
    width, height = small.size
    pixels = small.load()
    background = max(small.getcolors(width*height), key=lambda item: item[0])[1]
    if max(background) > 65:
        raise DesktopError('截图接入目前支持微信深色外观，请使用已校准的深色聊天窗口')
    def kind(pixel):
        r, g, b = pixel
        if g > 90 and g > r*1.4 and g > b*1.2:
            return 'outgoing'
        if max(pixel)-min(pixel) < 5 and 38 <= r <= 72 and r > max(background)+9:
            return 'incoming'
        return None
    visited = set()
    found = []
    for y in range(height):
        for x in range(width):
            if (x, y) in visited:
                continue
            direction = kind(pixels[x, y])
            if direction is None:
                continue
            stack = [(x, y)]
            visited.add((x, y))
            points = []
            while stack:
                px, py = stack.pop()
                points.append((px, py))
                for nx, ny in ((px-1,py), (px+1,py), (px,py-1), (px,py+1)):
                    if 0 <= nx < width and 0 <= ny < height and (nx,ny) not in visited and kind(pixels[nx,ny]) == direction:
                        visited.add((nx,ny))
                        stack.append((nx,ny))
            if len(points) < 180:
                continue
            left, top = min(p[0] for p in points), min(p[1] for p in points)
            right, bottom = max(p[0] for p in points)+1, max(p[1] for p in points)+1
            bw, bh = right-left, bottom-top
            if bw < 16 or bh < 12 or top <= 1 or bottom >= height-1:
                continue
            if len(points)/(bw*bh) < .60:
                continue
            if direction == 'incoming' and not (12 < left < width*.22 and right < width*.92):
                continue
            if direction == 'outgoing' and not (width*.7 < right < width-8):
                continue
            # Reject image/card-like components with a nonuniform border.
            edge = [pixels[xx,yy] for xx in range(left+3,right-3)
                    for yy in (top+2,bottom-3)]
            if not edge or sum(kind(p)==direction for p in edge)/len(edge) < .9:
                continue
            found.append((direction, (left*2, top*2, right*2, bottom*2)))
    return sorted(found, key=lambda item: item[1][1])


class VisualWeChatDesktop:
    def __init__(self, layout=None):
        self.layout = layout
        self.ocr = None
        self.previous = []
        self.own = set()
        self.context = None
        self.resync = False
        self.navigation = None

    def _read(self, image):
        if self.ocr is None:
            try:
                self.ocr = LocalOCR()
            except ImportError as exc:
                raise DesktopError('缺少本地识别依赖，请安装 backend/requirements-wechat.txt') from exc
        return self.ocr.read(image)

    def _read_detail(self, image):
        if self.ocr is None:
            try:
                self.ocr = LocalOCR()
            except ImportError as exc:
                raise DesktopError('缺少本地识别依赖，请安装 backend/requirements-wechat.txt') from exc
        return self.ocr.read_detail(image)

    @staticmethod
    def _bounds(hwnd):
        import ctypes
        from ctypes.wintypes import RECT
        rect = RECT()
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)):
            raise DesktopError('无法取得微信窗口位置，未发送')
        return rect.left, rect.top, rect.right, rect.bottom

    def _empty_input(self, picture):
        import numpy as np
        crop = picture.crop(self.layout['input']).convert('RGB')
        pixels = np.asarray(crop)
        gray = np.asarray(crop.convert('L'))
        background = max(crop.getcolors(crop.width*crop.height), key=lambda item: item[0])[1]
        diff = np.max(np.abs(np.asarray(crop).astype('int16')-background), axis=2)
        foreground = np.argwhere(diff > 20)
        if not len(foreground):
            return True
        top, left = foreground.min(axis=0)
        bottom, right = foreground.max(axis=0) + 1
        width, height, area = right-left, bottom-top, len(foreground)
        # A focused empty field can show either one narrow green caret or the
        # verified faint voice-input hint. Everything else fails closed,
        # including one punctuation mark, a small emoji, or an attachment.
        if left <= 20 and top <= 5 and width <= 3 and 8 <= height <= 32 and area <= height * 3:
            caret_pixels = pixels[diff > 20].astype('int16')
            red, green, blue = caret_pixels.mean(axis=0)
            if green > 100 and green > red * 1.3 and green > blue * 1.2:
                return True
        placeholder = (int(gray.max()) <= 140 and left <= 40 and top <= 20
                       and width >= 120 and height <= 32 and area >= 400)
        return bool(placeholder)

    @staticmethod
    def _copy_focused_input(hwnd):
        """Read focused edit text exactly with a materialized clipboard backup."""
        import ctypes
        import win32clipboard
        import win32gui
        from pywinauto import keyboard
        from core.wechat_clipboard import ClipboardBackup
        backup = ClipboardBackup()
        backup.capture()  # Fail before changing anything if a format is unsupported.
        changed = False
        try:
            sentinel = 'OPC-INPUT-CHECK-' + uuid.uuid4().hex
            with backup.opened():
                win32clipboard.EmptyClipboard()
                changed = True
                win32clipboard.SetClipboardText(sentinel, win32clipboard.CF_UNICODETEXT)
            sequence = ctypes.windll.user32.GetClipboardSequenceNumber()
            if win32gui.GetForegroundWindow() != hwnd:
                raise NotSentError('微信窗口已失去焦点，未点击发送')
            keyboard.send_keys('^a^c', pause=0)
            deadline = time.monotonic() + 1.5
            while (ctypes.windll.user32.GetClipboardSequenceNumber() == sequence
                   and time.monotonic() < deadline):
                time.sleep(.01)
            if ctypes.windll.user32.GetClipboardSequenceNumber() == sequence:
                raise NotSentError('微信输入框复制未完成，未点击发送')
            with backup.opened():
                if not win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                    raise NotSentError('微信输入框没有可核验的纯文本，未点击发送')
                value = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            if not isinstance(value, str) or value == sentinel:
                raise NotSentError('微信输入框复制结果未更新，未点击发送')
            if win32gui.GetForegroundWindow() == hwnd:
                keyboard.send_keys('{END}', pause=0)
            return value
        finally:
            try:
                if changed:
                    backup.restore()
            except Exception:
                raise NotSentError('无法恢复原剪贴板，已停止发送；未点击发送') from None
            finally:
                backup.dispose()

    def _exact_input_matches(self, target, hwnd, bounds, expected):
        """Focus, copy and compare the draft byte-for-byte before any send click."""
        import win32gui
        from pywinauto import mouse
        left, top, right, bottom = self.layout['input']
        self._check_navigation()
        mouse.click(coords=(bounds[0]+(left+right)//2, bounds[1]+(top+bottom)//2))
        current, _ = self._validated(target)
        if current != hwnd or win32gui.GetForegroundWindow() != hwnd or self._bounds(hwnd) != bounds:
            raise NotSentError('精确读取草稿前窗口状态变化，未点击发送')
        value = self._copy_focused_input(hwnd)
        self._check_navigation()
        current, _ = self._validated(target)
        if current != hwnd or win32gui.GetForegroundWindow() != hwnd or self._bounds(hwnd) != bounds:
            raise NotSentError('精确读取草稿后窗口状态变化，未点击发送')
        return value == expected

    def _send_label(self, picture):
        from PIL import ImageOps
        crop = picture.crop(self.layout['send']).convert('RGB')
        accepted = ('发送', '发送(S)', 'Send', 'Send(S)')
        # The enabled Weixin button is a large, saturated green rectangle. OCR
        # can lose its white label after contrast normalization, so recognize
        # that native enabled state directly. The disabled dark-gray button has
        # no matching pixels and still relies on the label checks below.
        pixels = list(crop.get_flattened_data())
        green = sum(g > 90 and g > r * 1.3 and g > b * 1.15
                    for r, g, b in pixels)
        if pixels and green / len(pixels) > .35:
            return '发送'
        results = []
        # The empty-input button has very faint text. Remove its rounded border
        # before contrast normalization, then try a hard monochrome mask.
        for margin in (0, 6, 10):
            if crop.width <= margin*2+10 or crop.height <= margin*2+10:
                continue
            inner = crop.crop((margin,margin,crop.width-margin,crop.height-margin))
            result = normalized(self._read(inner))
            results.append(result)
            if result in accepted:
                return result
            for threshold in (85,110,145):
                monochrome = inner.convert('L').point(lambda p:255 if p>threshold else 0)
                result = normalized(self._read(monochrome))
                results.append(result)
                if result in accepted:
                    return result
            gray = ImageOps.autocontrast(inner.convert('L'))
            result = normalized(self._read(gray.point(lambda p:255 if p>128 else 0)))
            results.append(result)
            if result in accepted:
                return result
        return next((r for r in results if r),'')

    def close(self):
        if self.navigation is not None:
            self.navigation.close()
            self.navigation = None

    def _check_navigation(self):
        if self.navigation is not None and self.navigation.check():
            reason = getattr(self.navigation, 'reason', '') or '人工操作微信'
            raise DesktopError(f'检测到{reason}，客服已暂停；确认聊天与输入框后重新连接')

    def prepare(self, target):
        """Establish the baseline at the newest messages, never a history page."""
        import win32gui
        from pywinauto import mouse
        from pywinauto.controls.hwndwrapper import HwndWrapper
        from core.wechat_navigation import NavigationMonitor
        self.close()
        hwnd, picture = self._validated(target)
        if win32gui.GetForegroundWindow() != hwnd:
            HwndWrapper(hwnd).set_focus()
        if win32gui.GetForegroundWindow() != hwnd:
            raise DesktopError('请将微信切到前台，再连接客服')
        bounds = self._bounds(hwnd)
        if (bounds[2]-bounds[0], bounds[3]-bounds[1]) != picture.size:
            raise DesktopError('微信窗口与截图坐标不一致，请重新校准')
        l,t,r,b = self.layout['messages']
        current, _ = self._validated(target)
        if current != hwnd or win32gui.GetForegroundWindow() != hwnd or self._bounds(hwnd) != bounds:
            raise DesktopError('连接期间微信窗口变化，请重新连接')
        # A single large wheel event in the calibrated message surface scrolls
        # to the end without clicking a link, bubble, input, or send control.
        mouse.scroll(coords=(bounds[0]+(l+r)//2,bounds[1]+(t+b)//2),wheel_dist=-250)
        mouse.move(coords=(bounds[2]-12,bounds[1]+b-12))
        time.sleep(.3)
        current, picture = self._validated(target)
        if current != hwnd or self._bounds(hwnd) != bounds:
            raise DesktopError('连接期间微信窗口变化，请重新连接')
        if not self._bottom_visible(picture):
            raise DesktopError('聊天仍停留在历史位置，请滚到最新消息后重新连接')
        self.navigation = NavigationMonitor()
        self.navigation.start(hwnd,(bounds[0]+l,bounds[1]+t,bounds[2],bounds[1]+b))

    def _bottom_visible(self, picture):
        import cv2
        import numpy as np
        _, top, right, bottom = self.layout['messages']
        strip = np.asarray(picture.crop((right,top,picture.width-2,bottom+8))).astype('int16')
        gray = strip[:,:,0]
        mask = ((strip.max(axis=2)-strip.min(axis=2)<10)&(gray>=55)&(gray<=155)).astype('uint8')
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        thumbs = [(y,h) for x,y,w,h,area in stats[1:] if 3<=w<=18 and h>=12 and area/(w*h)>.65]
        # After an explicit scroll-to-end, no scrollbar indicates the content
        # fits the viewport. A visible thumb must be at the calibrated bottom.
        return not thumbs or all(top+y+h >= bottom-20 for y,h in thumbs)

    def _capture(self):
        import os
        if os.name != 'nt':
            raise DesktopError('截图接入需要 Windows 桌面环境')
        require_interactive_desktop()
        import psutil
        import win32gui
        import win32process
        from PIL import Image
        import ctypes
        ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        candidates = []
        detected = []
        def visit(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return
            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                if psutil.Process(pid).name().lower() != 'weixin.exe':
                    return
                l, t, r, b = win32gui.GetWindowRect(hwnd)
                detected.append((r-l, b-t))
                if r-l >= 650 and b-t >= 500:
                    candidates.append(hwnd)
            except (psutil.Error, OSError):
                pass
        win32gui.EnumWindows(visit, None)
        if len(candidates) != 1:
            raise DesktopError(f'请保留一个未最小化的微信主窗口，并打开接待聊天（可见微信窗口尺寸：{detected or "未发现"}）')
        hwnd = candidates[0]
        # Weixin's GPU surface is black under PrintWindow. WGC captures the
        # selected HWND without compositing another app over it.
        try:
            result = subprocess.run([sys.executable, str(Path(__file__).with_name('wechat_capture.py')), str(hwnd)],
                                    capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise DesktopError('微信图形采集失败，请还原窗口并检查 windows-capture 依赖')
            picture = Image.open(io.BytesIO(base64.b64decode(result.stdout))).convert('RGB')
        except subprocess.TimeoutExpired:
            raise DesktopError('微信窗口采集超时，请还原窗口后重试') from None
        if len(picture.getcolors(picture.width*picture.height) or []) < 16:
            raise DesktopError('微信窗口截图为空，请还原窗口并重新连接')
        return hwnd, picture

    def preview(self):
        hwnd, picture = self._capture()
        output = io.BytesIO()
        picture.save(output, format='PNG')
        suggested = default_layout(*picture.size)
        return {'window': hwnd, 'image': 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode(),
                'layout': self.layout if self.layout and (self.layout['width'], self.layout['height']) == picture.size else suggested}

    def _validated(self, target):
        if not self.layout:
            raise DesktopError('请先在客服面板校准微信窗口并保存设置')
        last_title = ''
        # WGC can expose one transitional frame while Weixin is being brought
        # to the foreground. Retry only the read; every accepted frame must
        # still match the exact calibrated recipient and reject group counts.
        for attempt in range(3):
            hwnd, picture = self._capture()
            if picture.size != (self.layout['width'], self.layout['height']):
                raise DesktopError('微信窗口大小或缩放已变化，请重新校准')
            title_crop = picture.crop(self.layout['title'])
            title_detail = self._read_detail(title_crop)
            title = normalized_identity(title_detail['text'])
            l,t,_,b = self.layout['title']
            full_crop = picture.crop((l,t,max(l+20,picture.width-100),b))
            full_detail = self._read_detail(full_crop)
            # OCR can miss short names in either a tight or a wide crop.
            # A wider read can replace an empty tight read only when every
            # recognized word is fully inside the user-calibrated title box.
            # Both crops share their origin; suffix checks still use the
            # original pixels and a non-empty conflicting read always blocks.
            full_has_words = any(line.get('words') for line in full_detail.get('lines', []))
            full_words = [word for line in full_detail.get('lines', []) for word in line.get('words', [])]
            if not title_detail.get('text', '').strip() and not any(
                    line.get('words') for line in title_detail.get('lines', [])) and full_words:
                within_title = all(x >= 0 and y >= 0 and x+w <= title_crop.width
                                   and y+h <= title_crop.height
                                   for word in full_words for x,y,w,h in [word['rect']])
                if within_title:
                    title_detail = full_detail
                    title = normalized_identity(title_detail['text'])
            last_title = title
            if (identity_matches(target, title_detail, title_crop, reject_suffix=True)
                    and (not full_has_words
                         or identity_matches(target, full_detail, full_crop, reject_suffix=True))):
                return hwnd, picture
            if attempt < 2:
                time.sleep(.15)
        raise DesktopError(f'聊天标题识别为“{last_title or "未识别"}”，与接待联系人不一致，请重新校准标题区域')

    def _track(self, rows, context):
        if context != self.context:
            self.previous = []
            self.own.clear()
            self.context = context
        def exact(old, new):
            if old['incoming'] != new['incoming']:
                return False
            if old.get('visual') and new.get('visual'):
                return old['visual'] == new['visual']
            return normalized(old['text']) == normalized(new['text'])

        def continuous(oldrows, newrows):
            anchors = [(old, new) for old, new in zip(oldrows, newrows) if exact(old, new)]
            if len(anchors) == len(oldrows):
                return True
            # A new bubble can still be fading in when first read. Its glyph
            # mask then changes after the send scrolls the viewport. Require an
            # unchanged neighbouring bubble plus the same ordered translation
            # and exact text; never use fuzzy OCR to merge customer messages.
            anchored = [(old['bounds'], new['bounds']) for old, new in anchors
                        if old.get('bounds') and new.get('bounds')]
            if not anchored:
                return False
            dy = anchored[0][1][1] - anchored[0][0][1]
            for old, new in zip(oldrows, newrows):
                if (old['incoming'] != new['incoming'] or not old.get('bounds')
                        or not new.get('bounds')):
                    return False
                a, b = old['bounds'], new['bounds']
                if (abs((b[1]-a[1])-dy) > 2 or abs(b[0]-a[0]) > 2
                        or abs((b[2]-b[0])-(a[2]-a[0])) > 2
                        or abs((b[3]-b[1])-(a[3]-a[1])) > 2):
                    return False
                if (not exact(old, new) and not ocr_text_matches(old['text'], new['text'])
                        and not ocr_text_matches(new['text'], old['text'])):
                    return False
            return True

        overlap = 0
        for count in range(min(len(rows), len(self.previous)), 0, -1):
            if continuous(self.previous[-count:], rows[:count]):
                overlap = count
                break
        if self.previous and not overlap and not self.resync:
            def diagnostic(values):
                return [{'incoming':r['incoming'], 'glyph':str(r.get('visual'))[:12],
                         'text':hashlib.sha256(normalized(r['text']).encode()).hexdigest()[:12],
                         'bounds':r.get('bounds')} for r in values]
            logging.getLogger(__name__).warning('WeChat tracking continuity failed: before=%s after=%s',
                                               diagnostic(self.previous), diagnostic(rows))
            raise TrackingContinuityError('消息位置变化或文字识别不稳定，请暂停后重新校准，避免重复回复')
        self.resync = False
        for index, row in enumerate(rows):
            if index < overlap:
                previous = self.previous[len(self.previous)-overlap+index]
                row['id'] = previous['id']
                # Keep the first reading so later OCR jitter cannot corrupt the
                # conversation or trigger a reply to the same bubble again.
                row['text'] = previous['text']
            else:
                row['id'] = uuid.uuid4().hex
        self.previous = [dict(r) for r in rows]
        return rows

    def snapshot(self, target):
        for attempt in range(3):
            self._check_navigation()
            hwnd, picture = self._validated(target)
            crop = picture.crop(self.layout['messages'])
            rows = []
            for direction, bounds in text_bubbles(crop):
                bubble = crop.crop(bounds)
                text = self._read(bubble).strip()
                if not text:
                    continue
                rows.append({'text': text, 'incoming': direction == 'incoming', 'outgoing': direction == 'outgoing',
                             'visual': bubble_signature(bubble, direction), 'bounds': bounds})
            try:
                rows = self._track(rows, (hwnd, target))
                break
            except TrackingContinuityError:
                if attempt == 2:
                    raise
                # A missing OCR line or an animation frame must not immediately
                # stop reception. Keep the old IDs and retry observation only.
                time.sleep(.15)
        self._check_navigation()
        # File Transfer Assistant is a self-chat: remote-phone messages also appear
        # on the right. Our confirmed outgoing IDs are explicitly excluded.
        if target == '文件传输助手':
            for row in rows:
                row['incoming'] = row['id'] not in self.own
        return {'window': hwnd, 'messages': rows}

    def reset(self):
        self.resync = True

    def diagnose(self, target):
        hwnd, picture = self._validated(target)
        bounds = self._bounds(hwnd)
        button = self._send_label(picture)
        if (bounds[2]-bounds[0], bounds[3]-bounds[1]) != picture.size:
            return {'ready': False, 'message': '窗口与截图坐标不一致，请重新校准'}
        if not self._empty_input(picture):
            return {'ready': False, 'message': '输入框有草稿或内容未能识别为纯空白，发送前请处理'}
        if button not in ('发送', '发送(S)', 'Send', 'Send(S)'):
            # The blank composer disables the button and dims its label. This
            # is a staging check, not permission to click: send() still checks
            # the enabled button after exact draft/recipient validation.
            return {'ready': True, 'send_button': 'pending_draft',
                    'message': '标题、窗口坐标与空白输入框检查通过；灰色发送按钮未能读清，将在填写回复后重新核验。核验失败不会点击发送。'}
        return {'ready': True, 'send_button': 'recognized',
                'message': '标题、窗口坐标、空白输入框及发送按钮检查通过；尚未发送消息'}

    def draft_matches(self, target, text):
        """Return true only when the focused input value exactly matches text."""
        import win32gui
        from pywinauto.controls.hwndwrapper import HwndWrapper
        hwnd, picture = self._validated(target)
        if self._empty_input(picture):
            return False
        if win32gui.GetForegroundWindow() != hwnd:
            HwndWrapper(hwnd).set_focus()
            time.sleep(.2)
        bounds = self._bounds(hwnd)
        if win32gui.GetForegroundWindow() != hwnd or (bounds[2]-bounds[0], bounds[3]-bounds[1]) != picture.size:
            raise NotSentError('精确核验草稿前窗口状态变化，未点击发送')
        return self._exact_input_matches(target, hwnd, bounds, text)

    def _confirm_send(self, target, text, before):
        last_error = None
        for _ in range(5):
            time.sleep(.3)
            try:
                _, picture = self._validated(target)
                if not self._empty_input(picture):
                    last_error = '发送后输入框未清空'
                    continue
                result = self.snapshot(target)
            except DesktopError as exc:
                # Confirmation is read-only. OCR/GPU frames can be transient;
                # retry observation only and never repeat the send action.
                last_error = str(exc)
                continue
            matches = [row for row in result['messages']
                       if row['id'] not in before and row.get('outgoing')
                       and ocr_typed_text_matches(text, row['text'])]
            if len(matches) == 1:
                self.own.add(matches[0]['id'])
                return
        detail = f'（{last_error}）' if last_error else ''
        raise DesktopError(f'已点击发送，但未识别到唯一的新消息{detail}；请到微信核对，系统不会自动重发')

    def _commit_send_click(self, hwnd, bounds, coords, stop, paused_message):
        """Linearize pause/manual takeover against the one irreversible click."""
        import win32gui
        from pywinauto import mouse
        navigation = self.navigation.commit() if self.navigation is not None else nullcontext()
        cancellation = stop.commit() if hasattr(stop, 'commit') else nullcontext()
        attempted = False
        try:
            with navigation:
                with cancellation:
                    if stop.is_set():
                        raise NotSentError(paused_message)
                    if win32gui.GetForegroundWindow() != hwnd or self._bounds(hwnd) != bounds:
                        raise NotSentError('发送前窗口状态变化，未点击发送')
                    self._check_navigation()
                    attempted = True
                    mouse.click(coords=coords)
        except DesktopError as exc:
            if not attempted:
                raise NotSentError(str(exc)) from exc
            raise

    def _send_existing_test_draft(self, target, text, expected_window, stop):
        """Send an already typed draft after recipient and content validation."""
        import win32gui
        from pywinauto.controls.hwndwrapper import HwndWrapper
        try:
            before = {row['id'] for row in self.previous}
            if not before:
                before = {row['id'] for row in self.snapshot(target)['messages']}
            hwnd, picture = self._validated(target)
            if hwnd != expected_window or stop.is_set():
                raise NotSentError('窗口变化或客服已暂停，文字仍保留为草稿')
            if win32gui.GetForegroundWindow() != hwnd:
                HwndWrapper(hwnd).set_focus()
                time.sleep(.2)
            bounds = self._bounds(hwnd)
            if (win32gui.GetForegroundWindow() != hwnd or self._bounds(hwnd) != bounds
                    or (bounds[2]-bounds[0], bounds[3]-bounds[1]) != picture.size):
                raise NotSentError('发送前窗口状态变化，文字仍保留为草稿')
            if not self._exact_input_matches(target, hwnd, bounds, text):
                raise NotSentError('微信输入框与待发文字不完全一致，未点击发送')
            current, fresh = self._validated(target)
            if (current != hwnd or stop.is_set() or win32gui.GetForegroundWindow() != hwnd
                    or self._bounds(hwnd) != bounds
                    or self._send_label(fresh) not in ('发送', '发送(S)', 'Send', 'Send(S)')):
                raise NotSentError('发送前校验未通过，文字仍保留为草稿')
        except NotSentError:
            raise
        except Exception as exc:
            raise NotSentError(str(exc) or '发送前本机操作失败，未点击发送') from exc
        left, top, right, bottom = self.layout['send']
        self._commit_send_click(
            hwnd, bounds, (bounds[0]+(left+right)//2, bounds[1]+(top+bottom)//2),
            stop, '客服已暂停，文字仍保留为草稿')
        self._confirm_send(target, text, before)

    def send_self_test(self, target, text, expected_window, stop):
        """Resume only the exact fixed test draft; never resume customer replies."""
        try:
            _, picture = self._validated(target)
            existing_draft = not self._empty_input(picture)
        except NotSentError:
            raise
        except Exception as exc:
            raise NotSentError(str(exc) or '发送前校验失败，未点击发送') from exc
        if existing_draft:
            return self._send_existing_test_draft(target, text, expected_window, stop)
        return self.send(target, text, expected_window, stop)

    def send(self, target, text, expected_window, stop):
        import win32gui
        from pywinauto import mouse, keyboard
        from pywinauto.controls.hwndwrapper import HwndWrapper
        try:
            hwnd, picture = self._validated(target)
            if hwnd != expected_window or stop.is_set():
                raise NotSentError('窗口变化或客服已暂停，未发送')
            self._check_navigation()
            existing_draft = not self._empty_input(picture)
        except NotSentError:
            raise
        except Exception as exc:
            raise NotSentError(str(exc) or '发送前校验失败，未点击发送') from exc

        if existing_draft:
            return self._send_existing_test_draft(target, text, expected_window, stop)

        try:
            # baseline/tick has just captured the visible rows. Re-reading here
            # can hit a transient frame, so keep those stable IDs.
            before = {row['id'] for row in self.previous}
            if not before:
                before = {row['id'] for row in self.snapshot(target)['messages']}
            # An empty composer has a disabled, low-contrast send label. Only
            # the enabled button on the verified draft can authorize a click.
            if win32gui.GetForegroundWindow() != hwnd:
                HwndWrapper(hwnd).set_focus()
                time.sleep(.2)
            if win32gui.GetForegroundWindow() != hwnd:
                raise NotSentError('发送需要微信在前台，请切回微信；本次未发送')
            bounds = self._bounds(hwnd)
            if (bounds[2]-bounds[0], bounds[3]-bounds[1]) != picture.size:
                raise NotSentError('窗口截图与屏幕坐标不一致，请重新校准')
            origin = bounds[:2]

            def point(region):
                left, top, right, bottom = self.layout[region]
                return origin[0]+(left+right)//2, origin[1]+(top+bottom)//2

            self._check_navigation()
            mouse.click(coords=point('input'))
            current, fresh = self._validated(target)
            if (current != hwnd or stop.is_set() or win32gui.GetForegroundWindow() != hwnd
                    or self._bounds(hwnd) != bounds):
                raise NotSentError('输入前窗口状态变化，未发送')
            self._check_navigation()
            if not self._empty_input(fresh):
                raise NotSentError('检测到人工草稿，未发送')
            if any(ord(char) < 32 for char in text):
                raise NotSentError('截图接入的回复请使用单段纯文本，不包含换行或控制字符')
            escaped = ''.join('{'+char+'}' if char in '+^%~(){}' else char for char in text)
            if stop.is_set() or win32gui.GetForegroundWindow() != hwnd:
                raise NotSentError('输入前客服暂停或窗口失焦，未发送')
            self._check_navigation()
            keyboard.send_keys(escaped, with_spaces=True, pause=0, vk_packet=True)
            time.sleep(.25)
            if not self._exact_input_matches(target, hwnd, bounds, text):
                raise NotSentError('微信输入框与待发文字不完全一致，内容已保留但未点击发送')
            current, fresh = self._validated(target)
            if (current != hwnd or stop.is_set() or win32gui.GetForegroundWindow() != hwnd
                    or self._bounds(hwnd) != bounds):
                raise NotSentError('输入内容核验后窗口变化，内容已保留但未点击发送')
            if self._send_label(fresh) not in ('发送', '发送(S)', 'Send', 'Send(S)'):
                raise NotSentError('填写回复后仍未识别到发送按钮，未点击发送，内容保留为草稿；请将发送区域紧贴实际按钮重新校准')
        except NotSentError:
            raise
        except Exception as exc:
            raise NotSentError(str(exc) or '发送前本机操作失败，未点击发送') from exc

        self._commit_send_click(hwnd, bounds, point('send'), stop,
                                '客服已暂停，内容保留为草稿')
        self._confirm_send(target, text, before)
