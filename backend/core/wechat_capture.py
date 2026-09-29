"""Isolated WGC worker: native capture teardown cannot terminate the web server."""
import base64
import io
import sys


def capture_window(hwnd):
    import psutil
    import win32process
    from PIL import Image
    from windows_capture import WindowsCapture
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    if psutil.Process(pid).name().lower() != 'weixin.exe':
        raise ValueError('Capture target is not Weixin')
    frames = []
    capture = WindowsCapture(window_hwnd=hwnd, cursor_capture=False)
    @capture.event
    def on_frame_arrived(frame, control):
        frames.append(Image.fromarray(frame.frame_buffer[:, :, [2,1,0]].copy()))
        control.stop()
    @capture.event
    def on_closed():
        pass
    capture.start_free_threaded().wait()
    if not frames:
        raise ValueError('No frame received')
    output = io.BytesIO()
    frames[0].save(output, format='PNG')
    return base64.b64encode(output.getvalue()).decode()


if __name__ == '__main__':
    print(capture_window(int(sys.argv[1])), flush=True)
