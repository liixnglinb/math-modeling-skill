"""Check that the local toolchain can run this Skill, and print how to fix gaps.

Run before starting a project so the agent resolves environment problems up front:

    python scripts/env_check.py            # report every dependency and its fix
    python scripts/env_check.py --json     # machine-readable result for the agent
"""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def module_available(name):
    return importlib.util.find_spec(name) is not None


def command_version(command, args=("--version",)):
    path = shutil.which(command)
    if not path:
        return None
    try:
        result = subprocess.run([path, *args], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
        line = (result.stdout or result.stderr).strip().splitlines()
        return line[0] if line else "present"
    except (OSError, subprocess.SubprocessError):
        return "present"


def xelatex_chinese_ready():
    """Compile a minimal CTeX/Fandol document; the real gate for Chinese PDF output."""
    if not shutil.which("xelatex"):
        return False, "xelatex not found"
    try:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix="cumcm-env-") as folder:
            root = Path(folder)
            (root / "probe.tex").write_text(
                "\\documentclass[UTF8,fontset=fandol]{ctexart}\\begin{document}中文测试\\end{document}\n",
                encoding="utf-8")
            result = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error",
                                     "-no-shell-escape", "probe.tex"],
                                    cwd=root, capture_output=True, timeout=120)
            return (root / "probe.pdf").is_file(), "ok" if result.returncode == 0 else "compile failed"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def lualatex_chinese_ready():
    """lualatex 兜底链路的探针：ctex 可用就试 ctex，否则试 article + layout_lualatex。"""
    if not shutil.which("lualatex"):
        return False, "lualatex not found"
    layout = Path(__file__).resolve().parents[1] / "assets" / "layout_lualatex.tex"
    try:
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory(prefix="cumcm-env-") as folder:
            root = Path(folder)
            if shutil.which("kpsewhich"):
                probe = subprocess.run(["kpsewhich", "ctexart.cls"], capture_output=True, text=True)
                ctex = bool(probe.stdout.strip())
            else:
                ctex = False
            if ctex:
                body = "\\documentclass[UTF8,fontset=fandol]{ctexart}\\begin{document}中文测试\\end{document}\n"
            else:
                body = ("\\documentclass[12pt]{article}\\usepackage{geometry}\\input{%s}\n"
                        "\\begin{document}中文测试\\end{document}\n" % layout.as_posix())
            (root / "probe.tex").write_text(body, encoding="utf-8")
            result = subprocess.run(["lualatex", "-interaction=nonstopmode", "-halt-on-error",
                                     "-no-shell-escape", "probe.tex"],
                                    cwd=root, capture_output=True, timeout=180)
            return (root / "probe.pdf").is_file(), "ok" if result.returncode == 0 else "compile failed"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def build_report():
    checks = []

    def add(name, required, ok, detail, fix):
        checks.append({"name": name, "required": required, "ok": bool(ok),
                       "detail": detail, "fix": "" if ok else fix})

    add("python", True, sys.version_info >= (3, 10),
        platform.python_version(),
        "Install Python 3.10+ (https://www.python.org/) or use `uv run --python 3.12 ...`.")

    for module, package, purpose in (
        ("pymupdf", "PyMuPDF", "PDF structure checks and text extraction（缺失时用 poppler）"),
        ("numpy", "numpy", "numerical solving in examples"),
        ("scipy", "scipy", "optimization solvers"),
        ("matplotlib", "matplotlib", "figures"),
    ):
        ok = module_available(module)
        add(module, False, ok,
            "installed" if ok else "missing",
            f"pip install {package}  # needed for {purpose}")

    for command, purpose, fix in (
        ("pandoc", "Markdown -> LaTeX（缺失时改用 .tex 直通模式）",
         "Install Pandoc (https://pandoc.org/installing.html) and keep it on PATH. "
         "装不上也可以：直接写 paper.tex，用 `paper.py paper.tex claims.json --input-format tex`。"),
        ("xelatex", "LaTeX -> PDF（首选引擎）",
         "Install TeX Live (https://tug.org/texlive/). 没有 xelatex 时脚本自动改用 lualatex。"),
    ):
        version = command_version(command)
        add(command, False, version is not None, version or "missing", fix)

    # 这三项是“链路级”要求：同类工具有一个能用就够。
    engines = [name for name in ("xelatex", "lualatex") if shutil.which(name)]
    add("latex-engine", True, bool(engines), ", ".join(engines) or "missing",
        "至少装一个 LaTeX 引擎（xelatex 或 lualatex），否则无法生成 PDF。")
    pdf_backend = "pymupdf" if module_available("pymupdf") else (
        "poppler" if shutil.which("pdftotext") and shutil.which("pdfinfo") else None)
    add("pdf-check", True, pdf_backend is not None, pdf_backend or "missing",
        "装 PyMuPDF（pip install pymupdf），或 poppler 的 pdfinfo + pdftotext。")

    lua_version = command_version("lualatex")
    add("lualatex", False, lua_version is not None, lua_version or "missing (xelatex 的替补引擎)",
        "装 lualatex（TeX Live 自带）可让缺 xelatex 的机器仍有排版能力。")

    ctex = None
    if shutil.which("kpsewhich"):
        probe = subprocess.run(["kpsewhich", "ctexart.cls"], capture_output=True, text=True)
        ctex = bool(probe.stdout.strip())
    add("ctex", False, ctex, "ctexart.cls 可用" if ctex else "ctexart.cls 缺失（自动改用 article + layout_lualatex.tex）",
        "装 ctex 宏包，或接受兜底版式（assets/layout_lualatex.tex）。")

    for tool, purpose in (("pdfinfo", "读取页数/页面尺寸/元数据"),
                          ("pdftotext", "抽取正文与首页关键词")):
        add(tool, False, shutil.which(tool) is not None,
            "present" if shutil.which(tool) else "missing (PyMuPDF 缺失时的 PDF 校验后备)",
            "安装 poppler-utils（Windows 可用 conda/msys2），或确保 PyMuPDF 可用。")

    dot_version = command_version("dot", args=("-V",))
    if dot_version is None:
        # Fall back to a portable Graphviz unpacked under the workspace tools/ folder,
        # which works even when the PATH change has not reached this session yet.
        workspace = Path(__file__).resolve().parents[2]
        portable = sorted(workspace.glob("tools/Graphviz-*/bin/dot.exe"))
        if portable:
            dot_version = command_version(str(portable[-1]), args=("-V",))
            os.environ["PATH"] = str(portable[-1].parent) + os.pathsep + os.environ.get("PATH", "")
    add("graphviz", False, dot_version is not None, dot_version or "missing (optional)",
        "Install Graphviz (https://graphviz.org/download/) for network/topology diagrams; "
        "流程图没有 Graphviz 时用 HTML 模板或 TikZ，禁止 matplotlib 手绘。")

    # 流程图首选 HTML/CSS 模板 + 无头浏览器（见 assets/flowchart_templates/）。
    browser = os.environ.get("CUMCM_BROWSER") if Path(
        os.environ.get("CUMCM_BROWSER", "")).is_file() else None
    browser = browser or next((path for path in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    ) if Path(path).is_file()), None) or shutil.which("msedge") or shutil.which("google-chrome") \
        or shutil.which("chrome") or shutil.which("chromium")
    add("headless-browser", False, browser is not None,
        browser or "missing (optional，可由 TikZ 兜底)",
        "装 Edge/Chrome 后用 assets/flowchart_templates/render_flowchart.py 出 300 DPI 流程图；"
        "没有浏览器时改用 assets/flowchart_templates/flowchart_tikz.tex。")

    # 流程图渲染路由：html（无头浏览器/Playwright 可用）或 tikz（直接填词兜底）。
    # 值为 tikz 时禁止在线安装浏览器依赖，也禁止退回 matplotlib 手绘（见 figures.md）。
    playwright = module_available("playwright")
    flowchart_backend = "html" if (browser or playwright) else "tikz"
    add("flowchart_backend", False, True,
        flowchart_backend + (" (%s)" % (browser or "playwright") if flowchart_backend == "html"
                             else " (无无头浏览器：直接用 flowchart_tikz.tex 填词出图，勿装依赖)"),
        "")

    if shutil.which("xelatex"):
        ready, detail = xelatex_chinese_ready()
        add("xelatex-chinese", True, ready, detail,
            "Chinese compile failed. Ensure CTeX + Fandol are installed; "
            "on MiKTeX enable auto-install, or set fontset=windows/mac as appropriate.")
    elif shutil.which("lualatex"):
        ready, detail = lualatex_chinese_ready()
        add("lualatex-chinese", True, ready, detail,
            "中文编译失败：装 ctex，或确认系统有宋体/黑体（Windows）或 Noto CJK（Linux）。")

    # Optional: only needed for the offline AIGC paragraph signal.
    for module, package in (("torch", "torch"), ("transformers", "transformers")):
        ok = module_available(module)
        add(module, False, ok, "installed" if ok else "missing (optional)",
            f"pip install {package}  # only for the optional offline AIGC signal")

    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print JSON for the agent")
    args = parser.parse_args()
    checks = build_report()
    required_failed = [c for c in checks if c["required"] and not c["ok"]]
    result = {
        "ready": not required_failed,
        "degraded_mode": "回退链：缺 pandoc → 写 paper.tex 走 --input-format tex；"
                         "缺 xelatex → 自动用 lualatex（无 ctex 时用 layout_lualatex.tex）；"
                         "缺 PyMuPDF → 用 poppler 校验。三类工具全都不可用时才退回"
                         "“只交付 Markdown 源稿并记录限制”。",
        "checks": checks,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for c in checks:
            flag = "OK " if c["ok"] else ("REQ" if c["required"] else "opt")
            print(f"[{flag}] {c['name']}: {c['detail']}")
            if not c["ok"]:
                print(f"       fix: {c['fix']}")
        print()
        if required_failed:
            print("NOT READY. Resolve the REQ items above before compiling. "
                  "Until then, use degraded mode: deliver Markdown and note the limitation.")
        else:
            print("READY. All required dependencies are present.")
    sys.exit(1 if required_failed else 0)


if __name__ == "__main__":
    main()
