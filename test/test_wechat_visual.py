import sys
import threading
import unittest
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from core.wechat_visual import LocalOCR, VisualWeChatDesktop, TrackingContinuityError, bubble_signature, ordered_ocr_lines, default_layout, identity_matches, normalized, normalized_identity, ocr_text_matches, ocr_typed_text_matches, text_bubbles
from core.customer_service import CancellationGate
from core.wechat_desktop import DesktopError, desktop_call
from core.customer_service import VisualLayout


class VisualTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'win32', 'Windows window discovery')
    def test_isolated_desktop_fails_before_window_enumeration(self):
        with patch('core.wechat_visual.require_interactive_desktop',
                   side_effect=DesktopError('后台无法访问你当前的桌面')), \
             patch('win32gui.EnumWindows') as enumerate_windows:
            with self.assertRaisesRegex(DesktopError, '后台无法访问'):
                VisualWeChatDesktop()._capture()
            enumerate_windows.assert_not_called()

    @staticmethod
    def detail(text, gap=0):
        words = []
        x = 10
        for token in text.split(' '):
            words.append({'text': token, 'rect': (x, 8, max(12, len(token)*16), 20)})
            x += max(12, len(token)*16) + gap
        return {'text': text, 'lines': [{'text': text, 'words': words}]}

    def test_chinese_ocr_on_synthetic_image(self):
        if sys.platform != 'win32':
            self.skipTest('Windows OCR integration')
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new('RGB', (600, 80), 'white')
        ImageDraw.Draw(image).text((10, 10), '文件传输助手 客服测试 123',
                                  font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc', 30), fill='black')
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(desktop_call, lambda: LocalOCR().read(image)).result()
        self.assertEqual(normalized(result), '文件传输助手客服测试123')

    def test_secure_ocr_text_match_preserves_ascii_spaces_and_compatibility(self):
        self.assertTrue(ocr_text_matches('客服：测试。', '客 服 ： 测 试 。'))
        self.assertTrue(ocr_text_matches('A B', 'A B'))
        self.assertFalse(ocr_text_matches('AB', 'A B'))
        self.assertFalse(ocr_text_matches('A B', 'AB'))
        self.assertFalse(ocr_text_matches('ＡＢ', 'AB'))

    def test_small_text_preserves_thin_chinese_strokes(self):
        if sys.platform != 'win32':
            self.skipTest('Windows OCR integration')
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new('RGB', (390, 64), (44,44,44))
        text = '你好一杯咖啡多少钱123'
        ImageDraw.Draw(image).text((15,15), text, font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',12), fill=(220,220,220))
        with ThreadPoolExecutor(max_workers=1) as executor:
            detail = executor.submit(desktop_call, lambda: LocalOCR().read_detail(image)).result()
        self.assertEqual(normalized(detail['text']), text)
        first = detail['lines'][0]['words'][0]['rect']
        self.assertTrue(10 <= first[0] <= 25)
        self.assertTrue(10 <= first[1] <= 30)

    def test_light_text_region_is_not_inverted_by_one_dark_corner(self):
        if sys.platform != 'win32':
            self.skipTest('Windows OCR integration')
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new('RGB', (390, 64), 'white')
        text = '你好一杯咖啡多少钱123'
        ImageDraw.Draw(image).text((15,15), text, font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18), fill=(30,30,30))
        image.putpixel((0,0), (0,0,0))
        with ThreadPoolExecutor(max_workers=1) as executor:
            value = executor.submit(desktop_call, lambda: LocalOCR().read(image)).result()
        self.assertEqual(normalized(value), text)

    def test_diagnosis_defers_faint_button_without_overriding_other_checks(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910,773))
        image = Image.new('RGB', (910,773), (31,31,31))
        driver._validated = lambda target: (1,image)
        driver._bounds = lambda hwnd: (0,0,910,773)
        driver._empty_input = lambda picture: True
        driver._send_label = lambda picture: ''
        result = driver.diagnose('客户')
        self.assertTrue(result['ready'])
        self.assertEqual(result['send_button'], 'pending_draft')
        driver._empty_input = lambda picture: False
        self.assertFalse(driver.diagnose('客户')['ready'])
        driver._bounds = lambda hwnd: (0,0,920,773)
        self.assertFalse(driver.diagnose('客户')['ready'])

    def test_typed_text_match_tolerates_real_ocr_errors_but_keeps_anchors_and_ascii(self):
        expected = '您好，已收到您的测试消息“123”，客服 Agent 读取与发送功能正常。'
        observed = '您 好 ， 已 收 到 您 的 测 试 消 息 “ 123 “\n客 服 Agent 读 取 与 发 送 功 目 匕 正 常 。'
        self.assertTrue(ocr_typed_text_matches(expected, observed))
        self.assertFalse(ocr_typed_text_matches(expected, observed.replace('123', '124')))
        self.assertFalse(ocr_typed_text_matches(expected, observed.replace('正 常', '异 常')))
        self.assertFalse(ocr_typed_text_matches('短回复', '短回夏'))

    def test_ocr_reads_low_contrast_disabled_send_label(self):
        if sys.platform != 'win32':
            self.skipTest('Windows OCR integration')
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new('RGB',(76,42),(42,42,42))
        ImageDraw.Draw(image).text((12,7),'发送',font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18),fill=(92,92,92))
        with ThreadPoolExecutor(max_workers=1) as executor:
            result = executor.submit(desktop_call, lambda:LocalOCR().read(image)).result()
        self.assertEqual(normalized(result),'发送')

    def test_real_disabled_button_fixture_is_recognized(self):
        if sys.platform != 'win32':
            self.skipTest('Windows OCR integration')
        from PIL import Image
        image=Image.open(Path(__file__).parent/'fixtures/wechat_send_disabled.png')
        driver=VisualWeChatDesktop({'send':(0,0,image.width,image.height)})
        with ThreadPoolExecutor(max_workers=1) as executor:
            result=executor.submit(desktop_call,driver._send_label,image).result()
        self.assertEqual(result,'发送')

    def test_real_active_button_fixture_is_recognized(self):
        from PIL import Image
        image=Image.open(Path(__file__).parent/'fixtures/wechat_send_active.png')
        driver=VisualWeChatDesktop({'send':(0,0,image.width,image.height)})
        self.assertEqual(driver._send_label(image),'发送')

    def test_bubbles_ignore_photo_and_center_timestamp(self):
        from PIL import Image, ImageDraw
        image = Image.new('RGB', (600, 400), (31, 31, 31))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((55, 40, 260, 80), radius=5, fill=(44,44,44))
        draw.rounded_rectangle((350, 100, 545, 145), radius=5, fill=(7,193,96))
        draw.rectangle((320, 190, 545, 350), fill='white')
        found = text_bubbles(image)
        self.assertEqual([row[0] for row in found], ['incoming', 'outgoing'])

    def test_layout_validation_rejects_overlap_and_outside(self):
        layout = default_layout(910, 773)
        VisualLayout(**layout)
        with self.assertRaises(ValueError):
            VisualLayout(**(layout | {'send': [0, 0, 100, 100]}))
        with self.assertRaises(ValueError):
            VisualLayout(**(layout | {'title': [-1, 0, 100, 20]}))

    def test_ids_survive_new_messages_and_scroll_but_rebuild_stops(self):
        driver = VisualWeChatDesktop()
        def rows(*texts):
            return [{'text': t, 'incoming': True} for t in texts]
        first = driver._track(rows('a', 'b'), (1,'客户'))
        second = driver._track(rows('a', 'b', 'c'), (1,'客户'))
        self.assertEqual(first[1]['id'], second[1]['id'])
        third = driver._track(rows('b', 'c', 'd'), (1,'客户'))
        self.assertEqual(second[1]['id'], third[0]['id'])
        with self.assertRaises(DesktopError):
            driver._track(rows('unrelated'), (1,'客户'))
        with self.assertRaises(DesktopError):
            driver._track([], (1,'客户'))
        restored = driver._track(rows('b','c','d'), (1,'客户'))
        self.assertEqual(third[0]['id'],restored[0]['id'])

    def test_unchanged_pixels_survive_ocr_spelling_jitter(self):
        driver = VisualWeChatDesktop()
        first = driver._track([{'incoming': True, 'text': '你好', 'visual': 'same-glyphs'}], (1, '客户'))
        second = driver._track([{'incoming': True, 'text': '亻尔好', 'visual': 'same-glyphs'},
                                {'incoming': False, 'text': '已收到', 'visual': 'reply-glyphs'}], (1, '客户'))
        self.assertEqual(first[0]['id'], second[0]['id'])
        self.assertEqual(second[0]['text'], '你好')
        with self.assertRaises(DesktopError):
            driver._track([{'incoming': True, 'text': '你好', 'visual': 'different-glyphs'}], (1, '客户'))

    def test_bubble_signature_preserves_actual_glyph_changes(self):
        from PIL import Image, ImageDraw
        image = Image.new('RGB', (140, 60), (44, 44, 44))
        ImageDraw.Draw(image).rectangle((22, 18, 32, 38), fill='white')
        moved = Image.new('RGB', (140, 60), (44, 44, 44))
        ImageDraw.Draw(moved).rectangle((24, 20, 34, 40), fill='white')
        self.assertEqual(bubble_signature(image, 'incoming'), bubble_signature(moved, 'incoming'))
        ImageDraw.Draw(moved).rectangle((29, 20, 31, 23), fill=(44, 44, 44))
        self.assertNotEqual(bubble_signature(image, 'incoming'), bubble_signature(moved, 'incoming'))

    def test_fading_bubble_keeps_identity_only_with_exact_neighbour_and_translation(self):
        driver = VisualWeChatDesktop()
        first = driver._track([
            {'incoming': False, 'text': '上一条回复', 'visual': 'anchor', 'bounds': (200, 80, 400, 140)},
            {'incoming': True, 'text': '我 想 要 拿 铁 ， 大 杯', 'visual': 'fading', 'bounds': (40, 180, 260, 234)},
        ], (1, '客户'))
        second = driver._track([
            {'incoming': False, 'text': '上一条回复', 'visual': 'anchor', 'bounds': (200, 20, 400, 80)},
            {'incoming': True, 'text': '我想要拿铁，大杯', 'visual': 'settled', 'bounds': (40, 120, 260, 174)},
            {'incoming': False, 'text': '已收到', 'visual': 'new', 'bounds': (200, 220, 400, 280)},
        ], (1, '客户'))
        self.assertEqual([r['id'] for r in first], [r['id'] for r in second[:2]])
        self.assertNotIn(second[2]['id'], {r['id'] for r in first})

    def test_changed_text_or_inconsistent_position_cannot_use_neighbour_anchor(self):
        for text, bounds in [('拿铁小杯', (40, 120, 260, 174)), ('拿铁大杯', (40, 135, 260, 189))]:
            driver = VisualWeChatDesktop()
            driver._track([
                {'incoming': False, 'text': '上一条回复', 'visual': 'anchor', 'bounds': (200, 80, 400, 140)},
                {'incoming': True, 'text': '拿铁大杯', 'visual': 'old', 'bounds': (40, 180, 260, 234)},
            ], (1, '客户'))
            with self.assertRaises(DesktopError):
                driver._track([
                    {'incoming': False, 'text': '上一条回复', 'visual': 'anchor', 'bounds': (200, 20, 400, 80)},
                    {'incoming': True, 'text': text, 'visual': 'new', 'bounds': bounds},
                ], (1, '客户'))

    def test_ocr_fragments_follow_word_geometry(self):
        lines = [{'words': [{'text': '功能正常', 'rect': (0, 30, 40, 15)}]},
                 {'words': [{'text': 'Agent', 'rect': (40, 5, 40, 15)}]},
                 {'words': [{'text': '客服', 'rect': (0, 5, 30, 15)}]}]
        self.assertEqual([row['text'] for row in ordered_ocr_lines(lines)], ['客服 Agent', '功能正常'])

    def test_wrong_title_or_size_blocks_read(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910, 773))
        driver._capture = lambda: (1, Image.new('RGB', (910, 773)))
        driver._read_detail = lambda _: self.detail('其他人')
        with self.assertRaises(DesktopError):
            driver.snapshot('客户')
        driver._read_detail = lambda _: self.detail('客户')
        driver._capture = lambda: (1, Image.new('RGB', (1000, 800)))
        with self.assertRaises(DesktopError):
            driver.snapshot('客户')

    def test_transient_missing_ocr_row_retries_without_replacing_old_ids(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910, 773))
        image = Image.new('RGB', (910, 773))
        driver._validated = lambda _: (1, image)
        driver._read = lambda _: '已有消息'
        first = driver._track([{'incoming': True, 'text': '已有消息'}], (1, '客户'))
        with patch('core.wechat_visual.text_bubbles', side_effect=[[], [('incoming', (40, 40, 200, 100))]]), \
                patch('core.wechat_visual.time.sleep'):
            result = driver.snapshot('客户')
        self.assertEqual(first[0]['id'], result['messages'][0]['id'])

    def test_persistent_continuity_failure_still_stops_after_bounded_observations(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910, 773))
        driver._validated = lambda _: (1, Image.new('RGB', (910, 773)))
        first = driver._track([{'incoming': True, 'text': '已有消息'}], (1, '客户'))
        with patch('core.wechat_visual.text_bubbles', return_value=[]) as scan, \
                patch('core.wechat_visual.time.sleep'):
            with self.assertRaises(TrackingContinuityError):
                driver.snapshot('客户')
        self.assertEqual(scan.call_count, 3)
        self.assertEqual(driver.previous, first)

    def test_title_validation_retries_one_transitional_frame(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910, 773))
        image = Image.new('RGB', (910, 773))
        driver._capture = lambda: (1, image)
        reads = iter([self.detail('朋友圈'), self.detail('朋友圈'),
                      self.detail('客户'), self.detail('客户')])
        driver._read_detail = lambda _: next(reads)
        with patch('core.wechat_visual.time.sleep'):
            hwnd, picture = driver._validated('客户')
        self.assertEqual(hwnd, 1)
        self.assertIs(picture, image)

    def test_short_title_accepts_empty_wide_ocr_read(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910, 773))
        image = Image.new('RGB', (910, 773), (31, 31, 31))
        driver._capture = lambda: (1, image)
        reads = iter([self.detail('小号'), {'text': '', 'lines': []}])
        driver._read_detail = lambda _: next(reads)
        hwnd, picture = driver._validated('小号')
        self.assertEqual(hwnd, 1)
        self.assertIs(picture, image)

    def test_short_title_accepts_empty_tight_read_only_inside_calibration(self):
        from PIL import Image
        layout = default_layout(910, 773) | {'title': [20, 20, 100, 60]}
        image = Image.new('RGB', (910, 773), (31, 31, 31))
        driver = VisualWeChatDesktop(layout)
        driver._capture = lambda: (1, image)
        reads = iter([{'text': '', 'lines': []}, self.detail('小号')])
        driver._read_detail = lambda _: next(reads)
        hwnd, picture = driver._validated('小号')
        self.assertEqual(hwnd, 1)
        self.assertIs(picture, image)

    def test_wide_title_fallback_rejects_outside_words_groups_and_conflicts(self):
        from PIL import Image, ImageDraw
        layout = default_layout(910, 773) | {'title': [20, 20, 100, 60]}
        image = Image.new('RGB', (910, 773), (31, 31, 31))
        outside = self.detail('小号')
        outside['lines'][0]['words'][0]['rect'] = (90, 8, 32, 20)
        empty = {'text': '', 'lines': []}
        cases = [(empty, outside, image),
                 (empty, self.detail('小号 3'), image),
                 (self.detail('其他人'), self.detail('小号'), image)]
        suffix = image.copy()
        ImageDraw.Draw(suffix).rectangle((70, 28, 75, 40), fill='white')
        cases.append((empty, self.detail('小号'), suffix))
        for tight, wide, frame in cases:
            with self.subTest(tight=tight['text'], wide=wide['text'], suffix=frame is suffix):
                driver = VisualWeChatDesktop(layout)
                driver._capture = lambda: (1, frame)
                reads = iter([tight, wide] * 3)
                driver._read_detail = lambda _: next(reads)
                with patch('core.wechat_visual.time.sleep'), self.assertRaises(DesktopError):
                    driver._validated('小号')

    def test_identity_validation_preserves_spaces_and_rejects_group_suffix(self):
        from PIL import Image
        image = Image.new('RGB', (910, 773))
        driver = VisualWeChatDesktop(default_layout(910, 773))
        driver._capture = lambda: (1, image)
        self.assertNotEqual(normalized_identity('A B'), normalized_identity('AB'))
        driver._read_detail = lambda _: self.detail('AB')
        with patch('core.wechat_visual.time.sleep'), self.assertRaises(DesktopError):
            driver._validated('A B')
        reads = iter([self.detail('客户'), self.detail('客户3')] * 3)
        driver._read_detail = lambda _: next(reads)
        with patch('core.wechat_visual.time.sleep'), self.assertRaises(DesktopError):
            driver._validated('客户')

    def test_identity_geometry_preserves_real_spaces_and_detects_hidden_group_suffix(self):
        from PIL import Image, ImageDraw
        image = Image.new('RGB', (220, 50), (31,31,31))
        self.assertTrue(identity_matches('AB', self.detail('AB'), image))
        spaced = self.detail('A B', gap=12)
        self.assertTrue(identity_matches('A B', spaced, image))
        self.assertFalse(identity_matches('AB', spaced, image))
        group = Image.new('RGB', (220, 50), (31,31,31))
        detail = self.detail('客户')
        _, (x,y,width,height) = detail['lines'][0]['words'][-1]['text'], detail['lines'][0]['words'][-1]['rect']
        ImageDraw.Draw(group).rectangle((int(x+width+4), 12, int(x+width+7), 18), fill=(220,220,220))
        self.assertFalse(identity_matches('客户', detail, group, reject_suffix=True))

    def test_self_chat_excludes_confirmed_outgoing_even_after_reconnect(self):
        from PIL import Image
        driver = VisualWeChatDesktop(default_layout(910,773))
        driver._validated = lambda _: (1, Image.new('RGB', (910,773)))
        driver._read = lambda _: '客服测试'
        with patch('core.wechat_visual.text_bubbles', return_value=[('outgoing',(10,10,200,50))]):
            first = driver.snapshot('文件传输助手')['messages'][0]
            self.assertTrue(first['incoming'])
            driver.own.add(first['id'])
            driver.reset()
            second = driver.snapshot('文件传输助手')['messages'][0]
            self.assertEqual(first['id'],second['id'])
            self.assertFalse(second['incoming'])

    def test_image_draft_is_not_considered_an_empty_input(self):
        from PIL import Image, ImageDraw
        driver = VisualWeChatDesktop(default_layout(910,773))
        driver._read = lambda _: ''
        image = Image.new('RGB',(910,773),(31,31,31))
        self.assertTrue(driver._empty_input(image))
        left,top,_,_ = driver.layout['input']
        ImageDraw.Draw(image).rectangle((left+20,top+10,left+60,top+50),fill=(110,170,220))
        self.assertFalse(driver._empty_input(image))

    def test_tiny_bright_draft_is_not_considered_empty_but_caret_is(self):
        from PIL import Image, ImageDraw
        driver = VisualWeChatDesktop(default_layout(910,773))
        driver._read = lambda _: ''
        left,top,right,bottom = driver.layout['input']
        punctuation = Image.new('RGB',(910,773),(31,31,31))
        ImageDraw.Draw(punctuation).rectangle((left+10,top+10,left+13,top+13),fill=(225,225,225))
        self.assertFalse(driver._empty_input(punctuation))
        caret = Image.new('RGB',(910,773),(31,31,31))
        ImageDraw.Draw(caret).rectangle((left+10,top+1,left+12,top+27),fill=(0,163,97))
        self.assertTrue(driver._empty_input(caret))

    def test_real_empty_input_caret_is_allowed(self):
        from PIL import Image
        image=Image.open(Path(__file__).parent/'fixtures/wechat_empty_input.png')
        driver=VisualWeChatDesktop({'input':(0,0,image.width,image.height)})
        if sys.platform == 'win32':
            with ThreadPoolExecutor(max_workers=1) as executor:
                self.assertTrue(executor.submit(desktop_call,driver._empty_input,image).result())

    def test_real_focused_placeholder_is_allowed(self):
        from PIL import Image
        image=Image.open(Path(__file__).parent/'fixtures/wechat_empty_focused_input.png')
        driver=VisualWeChatDesktop({'input':(0,0,image.width,image.height)})
        if sys.platform == 'win32':
            with ThreadPoolExecutor(max_workers=1) as executor:
                self.assertTrue(executor.submit(desktop_call,driver._empty_input,image).result())


class VisualSendTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.driver = VisualWeChatDesktop(default_layout(910,773))
        self.image = Image.new('RGB',(910,773),(31,31,31))
        self.stop = threading.Event()
        self.typed = ''
        self.clicks = []
        self.driver._validated = lambda _: (1,self.image)
        self.driver._bounds = lambda _: (0,0,910,773)
        self.driver._empty_input = lambda _: True
        self.driver._read = lambda crop: '发送' if crop.width < 100 else self.typed
        self.driver._exact_input_matches = lambda target, hwnd, bounds, expected: self.typed == expected
        self.driver.snapshot = lambda _: {'window':1,'messages': ([{'id':'out','outgoing':True,'text':'测试回复'}] if len(self.clicks)==2 else [])}
        self.modules = patch.dict(sys.modules, {
            'win32gui':SimpleNamespace(GetForegroundWindow=lambda:1),
            'pywinauto':SimpleNamespace(mouse=SimpleNamespace(click=lambda **kw:self.clicks.append(kw)), keyboard=SimpleNamespace(send_keys=self.type)),
            'pywinauto.controls.hwndwrapper':SimpleNamespace(HwndWrapper=lambda _:None),
        })
        self.modules.start()
        self.sleep = patch('core.wechat_visual.time.sleep')
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        self.modules.stop()

    def type(self,text,**kwargs):
        self.typed = text

    def test_send_confirms_outgoing_text(self):
        self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),2)
        self.assertIn('out',self.driver.own)

    def test_disabled_button_ocr_does_not_block_verified_enabled_button(self):
        self.driver._send_label = lambda picture: '发送' if self.typed else ''
        self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),2)
        self.assertIn('out',self.driver.own)

    def test_unrecognized_enabled_button_never_clicks_send(self):
        self.driver._send_label = lambda picture: ''
        with self.assertRaisesRegex(DesktopError, '未点击发送.*保留为草稿'):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(self.typed, '测试回复')
        self.assertEqual(len(self.clicks),1)

    def test_confirmation_retries_transient_read_without_resending(self):
        calls = 0
        def snapshot(_):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise DesktopError('识别抖动')
            return {'window':1,'messages':[{'id':'out','outgoing':True,'text':'测试回复'}]}
        self.driver.snapshot = snapshot
        self.driver._confirm_send('客户', '测试回复', set())
        self.assertEqual(calls, 2)
        self.assertIn('out', self.driver.own)

    def test_confirmation_failure_after_click_never_repeats_send(self):
        self.driver.snapshot = lambda _: {'window':1,'messages':[]}
        with self.assertRaisesRegex(DesktopError, '已点击发送.*不会自动重发'):
            self.driver.send('客户','测试回复',1,self.stop)
        send = self.driver.layout['send']
        send_point = ((send[0]+send[2])//2, (send[1]+send[3])//2)
        self.assertEqual([click.get('coords') for click in self.clicks].count(send_point), 1)

    def test_stop_during_typing_keeps_draft(self):
        def type_and_stop(text,**kwargs):
            self.typed = text
            self.stop.set()
        sys.modules['pywinauto'].keyboard.send_keys = type_and_stop
        with self.assertRaises(DesktopError):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),1)

    def test_pause_during_final_ocr_prevents_send_click(self):
        self.stop = CancellationGate()
        calls = 0
        def label(_):
            nonlocal calls
            calls += 1
            if self.typed:
                self.stop.set()
            return '发送'
        self.driver._send_label = label
        with self.assertRaises(DesktopError):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),1)

    def test_geometry_mismatch_and_existing_draft_prevent_input(self):
        self.driver._bounds = lambda _: (0,0,950,773)
        with self.assertRaises(DesktopError):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(self.clicks,[])
        self.driver._bounds = lambda _: (0,0,910,773)
        self.driver._empty_input = lambda _: False
        with self.assertRaises(DesktopError):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(self.clicks,[])

    def test_mismatched_input_never_clicks_send(self):
        sys.modules['pywinauto'].keyboard.send_keys = lambda *a,**kw: None
        with self.assertRaises(DesktopError):
            self.driver.send('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),1)

    def test_fuzzy_similar_existing_draft_never_clicks_send(self):
        expected = '您好，已收到您的测试消息“123”，客服 Agent 读取与发送功能正常。'
        observed = '您好，已收到您的测试消息“123“客服 Agent 读取与发送功目匕正常。'
        self.assertTrue(ocr_typed_text_matches(expected, observed))
        self.typed = observed
        self.driver._empty_input = lambda _: False
        self.driver._exact_input_matches = VisualWeChatDesktop._exact_input_matches.__get__(self.driver)
        self.driver._copy_focused_input = lambda _: observed
        with self.assertRaisesRegex(DesktopError, '不完全一致'):
            self.driver.send('客户',expected,1,self.stop)
        send = self.driver.layout['send']
        send_point = ((send[0]+send[2])//2, (send[1]+send[3])//2)
        self.assertNotIn(send_point, [click.get('coords') for click in self.clicks])

    def test_late_manual_takeover_blocks_irreversible_click(self):
        class Navigation:
            changed = False

            def check(self):
                return self.changed

            @contextmanager
            def commit(self):
                if self.changed:
                    raise DesktopError('检测到人工操作，客服已暂停；本次未发送')
                yield

        navigation = Navigation()
        self.driver.navigation = navigation

        def exact(*_):
            navigation.changed = True
            return True

        self.driver._exact_input_matches = exact
        with self.assertRaisesRegex(DesktopError, '人工操作'):
            self.driver.send('客户','测试回复',1,self.stop)
        send = self.driver.layout['send']
        send_point = ((send[0]+send[2])//2, (send[1]+send[3])//2)
        self.assertNotIn(send_point, [click.get('coords') for click in self.clicks])

    def test_target_window_change_after_exact_check_blocks_send(self):
        calls = 0

        def validated(_):
            nonlocal calls
            calls += 1
            return (2 if calls == 3 else 1), self.image

        self.driver._validated = validated
        with self.assertRaisesRegex(DesktopError, '窗口变化'):
            self.driver.send('客户','测试回复',1,self.stop)
        send = self.driver.layout['send']
        send_point = ((send[0]+send[2])//2, (send[1]+send[3])//2)
        self.assertNotIn(send_point, [click.get('coords') for click in self.clicks])

    def test_exact_self_test_draft_is_sent_without_retyping(self):
        self.typed = '测试回复'
        self.driver._empty_input = lambda _: bool(self.clicks)
        self.driver._send_label = lambda _: '发送'
        self.driver.snapshot = lambda _: {'window':1,'messages': (
            [{'id':'out','outgoing':True,'text':'测试回复'}] if self.clicks else [])}
        sys.modules['pywinauto'].keyboard.send_keys = lambda *a,**kw: self.fail('不应重复输入测试文字')
        self.driver.send_self_test('客户','测试回复',1,self.stop)
        self.assertEqual(len(self.clicks),1)
        self.assertIn('out',self.driver.own)


if __name__ == '__main__':
    unittest.main()
