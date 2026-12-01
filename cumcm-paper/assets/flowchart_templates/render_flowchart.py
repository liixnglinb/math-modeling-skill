"""把 flowchart_templates/*.html 渲染成 300 DPI PNG（可选 PDF）。

不用 matplotlib 手算坐标，也不用 Graphviz 的自动布局：HTML/CSS 负责
“卡片 + 圆角 + 柔色底框 + 箭头”，浏览器负责排版，文字永远撑开卡片、
不会溢出压线。脚本只做一件事——调本机 Chromium 内核（Edge / Chrome）
无头截图。

用法：

    python render_flowchart.py tech_roadmap_template.html \
        --out figures/tech_roadmap.png --scale 2

    # 也可输出 PDF（@page 由模板 CSS 决定，缺省按 A4 横向）
    python render_flowchart.py tech_roadmap_template.html --out figures/tech_roadmap.pdf

画布尺寸读 HTML 里的 ``<meta name="cumcm-canvas" content="1400x1000">``；
``--scale`` 是超采样倍数（2 表示 2800×2000，正文按 23cm 宽排版约合 300 DPI）。
"""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

CANVAS = re.compile(r'<meta\s+name="cumcm-canvas"\s+content="(\d+)x(\d+)"')

BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def find_browser(explicit=None):
    for name in ([explicit] if explicit else []) + [os.environ.get("CUMCM_BROWSER")]:
        if name and Path(name).is_file():
            return name
    for name in ("msedge", "google-chrome", "chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return found
    for path in BROWSERS:
        if Path(path).is_file():
            return path
    raise SystemExit("找不到无头浏览器：装 Edge/Chrome，或用 --browser / CUMCM_BROWSER 指定路径")


def render(html, out, scale=2, browser=None, timeout=None):
    html = Path(html).resolve()
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    text = html.read_text(encoding="utf-8")
    match = CANVAS.search(text)
    width, height = (int(match.group(1)), int(match.group(2))) if match else (1400, 1000)

    exe = find_browser(browser)
    common = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars",
              "--no-first-run", "--no-default-browser-check",
              f"--force-device-scale-factor={scale}"]
    # Linux 容器里 root 跑 Chromium 必须关沙箱、并把 /dev/shm 换成磁盘临时目录，
    # 否则会静默卡到超时（表现为“渲染失败”但其实什么都没输出）。
    if sys.platform.startswith("linux"):
        common += ["--no-sandbox", "--disable-dev-shm-usage"]
    if timeout is None:
        timeout = 45 if sys.platform.startswith("linux") else 120
    if out.suffix.lower() == ".pdf":
        command = common + [f"--print-to-pdf={out}", "--no-pdf-header-footer",
                            f"--window-size={width},{height}", html.as_uri()]
    else:
        command = common + [f"--screenshot={out}", f"--window-size={width},{height}",
                            html.as_uri()]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit(
            f"渲染超时（{timeout}s）：{exe}\n"
            "Linux 容器里常见原因是无头浏览器缺 --no-sandbox / 沙箱受限；"
            "可先用 AI 生图出亮点图，或改用 assets/flowchart_templates/flowchart_tikz.tex 兜底。")
    if not out.is_file():
        raise SystemExit("渲染失败：\n" + (result.stderr or result.stdout or "")[-1500:])
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="HTML 流程图 → 300 DPI PNG/PDF")
    parser.add_argument("html", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scale", type=int, default=2, help="超采样倍数，2≈300 DPI")
    parser.add_argument("--browser", help="浏览器可执行文件路径")
    args = parser.parse_args(argv)
    path = render(args.html, args.out, args.scale, args.browser)
    size = path.stat().st_size
    print(f"rendered: {path} ({size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
