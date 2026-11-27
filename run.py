"""PureProxy desktop entrypoint with PyWebView + pystray system tray."""
from __future__ import annotations

import atexit
import sys
import threading
from pathlib import Path

import pystray
import webview
from PIL import Image, ImageDraw

from src.controller import AppController
from src.kernel import is_admin, relaunch_as_admin
from src.ui.bridge import UIBridge


def _get_asset_path(filename: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "assets" / filename
    return Path(__file__).resolve().parent / "assets" / filename


def _make_tray_icon() -> Image.Image:
    icon_png = _get_asset_path("velo_icon.png")
    if icon_png.exists():
        try:
            return Image.open(icon_png).convert("RGBA")
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((4, 4, 60, 60), fill=(37, 99, 235, 255))
    draw.ellipse((20, 20, 44, 44), fill=(255, 255, 255, 255))
    return img


def main() -> int:
    if "--check" in sys.argv:
        ctrl = AppController()
        assert ctrl.kernel.mihomo_exe.exists(), "core/mihomo.exe missing"
        print("PUREPROXY_CHECK_OK")
        return 0

    if "--no-elevate" not in sys.argv and not is_admin():
        if relaunch_as_admin():
            return 0

    controller = AppController()
    atexit.register(controller.shutdown)
    bridge = UIBridge(controller)

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        web_dir = Path(sys._MEIPASS) / "src" / "ui" / "web"
    else:
        web_dir = Path(__file__).resolve().parent / "src" / "ui" / "web"
    index_url = (web_dir / "index.html").as_uri()

    window = webview.create_window(
        title="Velo",
        url=index_url,
        js_api=bridge,
        width=540,
        height=780,
        resizable=True,
        min_size=(440, 620),
    )
    bridge.set_window(window)

    tray_icon: pystray.Icon | None = None

    def on_show(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        window.show()

    def on_quit(icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        controller.shutdown()
        icon.stop()
        window.destroy()

    def setup_tray() -> None:
        nonlocal tray_icon
        menu = pystray.Menu(
            pystray.MenuItem("打开 Velo", on_show, default=True),
            pystray.MenuItem("安全退出", on_quit),
        )
        tray_icon = pystray.Icon("Velo", _make_tray_icon(), "Velo", menu)
        tray_icon.run()

    def on_closing() -> bool:
        controller.shutdown()
        if tray_icon:
            tray_icon.stop()
        return True

    window.events.closing += on_closing
    threading.Thread(target=setup_tray, daemon=True).start()
    controller.startup_restore()

    ico_path = _get_asset_path("velo.ico")
    webview.start(debug=False, icon=str(ico_path) if ico_path.exists() else None)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        import ctypes
        import traceback
        from src.storage import get_app_data_dir

        err_text = traceback.format_exc()
        try:
            log_dir = get_app_data_dir() / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / "startup_error.log").write_text(err_text, encoding="utf-8")
        except Exception:
            pass
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"PureProxy 启动失败:\n{exc}\n\n详细日志已保存至 %APPDATA%\\PureProxy\\logs\\startup_error.log",
                "PureProxy 启动错误",
                0x10,
            )
        except Exception:
            pass
        raise SystemExit(1)
