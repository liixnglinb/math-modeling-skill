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


def build_report():
    checks = []

    def add(name, required, ok, detail, fix):
        checks.append({"name": name, "required": required, "ok": bool(ok),
                       "detail": detail, "fix": "" if ok else fix})

    add("python", True, sys.version_info >= (3, 10),
        platform.python_version(),
        "Install Python 3.10+ (https://www.python.org/) or use `uv run --python 3.12 ...`.")

    for module, package, purpose in (
        ("pymupdf", "PyMuPDF", "PDF structure checks and text extraction"),
        ("numpy", "numpy", "numerical solving in examples"),
        ("scipy", "scipy", "optimization solvers"),
        ("matplotlib", "matplotlib", "figures"),
    ):
        ok = module_available(module)
        add(module, module == "pymupdf", ok,
            "installed" if ok else "missing",
            f"pip install {package}  # needed for {purpose}")

    for command, purpose, fix in (
        ("pandoc", "Markdown -> LaTeX",
         "Install Pandoc (https://pandoc.org/installing.html) and ensure it is on PATH."),
        ("xelatex", "LaTeX -> PDF",
         "Install TeX Live (https://tug.org/texlive/) with CTeX and Fandol, or MiKTeX with those packages."),
    ):
        version = command_version(command)
        add(command, True, version is not None, version or "missing", fix)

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
        "Install Graphviz (https://graphviz.org/download/) for flowcharts/network diagrams; "
        "otherwise fall back to matplotlib or TikZ.")

    if shutil.which("xelatex"):
        ready, detail = xelatex_chinese_ready()
        add("xelatex-chinese", True, ready, detail,
            "Chinese compile failed. Ensure CTeX + Fandol are installed; "
            "on MiKTeX enable auto-install, or set fontset=windows/mac as appropriate.")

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
        "degraded_mode": "If pandoc/xelatex are unavailable, deliver the Markdown source and "
                         "skip PDF compilation; record the limitation in delivery.md.",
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
