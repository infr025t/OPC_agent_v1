"""Opt-in native clipboard integration: always restore the user's payloads."""
import io
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))


@unittest.skipUnless(sys.platform == 'win32' and os.environ.get('OPC_CLIPBOARD_TEST') == '1',
                     'native clipboard integration is opt-in')
class ClipboardIntegrationTests(unittest.TestCase):
    def test_text_image_and_registered_payload_survive_materialized_restore(self):
        import win32clipboard
        from PIL import Image
        from core.wechat_clipboard import ClipboardBackup
        original = ClipboardBackup()
        original.capture()
        try:
            custom = win32clipboard.RegisterClipboardFormat('OPC-Clipboard-Integration-Test')
            output = io.BytesIO()
            Image.new('RGB', (12, 9), (15, 90, 140)).save(output, format='BMP')
            with original.opened():
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText('客服剪贴板验证 123', win32clipboard.CF_UNICODETEXT)
                win32clipboard.SetClipboardData(win32clipboard.CF_DIB, output.getvalue()[14:])
                win32clipboard.SetClipboardData(custom, b'local fixture payload\0')
            backup = ClipboardBackup()
            backup.capture()
            expected = [(ident, kind, value) for ident, kind, value in backup.payloads if kind == 'memory']
            with backup.opened():
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText('temporary witness', win32clipboard.CF_UNICODETEXT)
            backup.restore()
            again = ClipboardBackup()
            again.capture()
            observed = [(ident, kind, value) for ident, kind, value in again.payloads if kind == 'memory']
            self.assertEqual(expected, observed)
            self.assertTrue(any(ident == custom for ident, _, _ in observed))
            self.assertTrue(any(ident == win32clipboard.CF_DIB for ident, _, _ in observed))
            backup.dispose()
            again.dispose()
        finally:
            original.restore()
            original.dispose()


if __name__ == '__main__':
    unittest.main()
