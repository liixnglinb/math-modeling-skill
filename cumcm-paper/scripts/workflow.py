"""Track a modeling project, record real runs, and audit its paper evidence."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import unquote

sys.dont_write_bytecode = True
from paper import (APPENDIX, BODY, CLAIM, bind_paper, compile_paper, digest,
                   handwritten_numbers, read_json)


ARTIFACTS = {
    1: ("problem.md",),
    2: ("data.md",),
    3: ("routes.md", "assumptions.md", "symbols.md", "model.md"),
    4: ("execution.md",),
    5: ("validation.md",),
    6: ("coverage.json", "coverage.md"),
    7: ("paper.md", "claims.json", "claim-evidence.md"),
    8: ("audit.json", "review.md", "rebuttal.md"),
    9: ("build/paper.pdf", "build/paper-audit.json", "originality.json", "delivery.md"),
}
# 快跑模式：人写的过程文档收敛为 4 组核心产物——model_plan.md（审题/体检/路线/
# 假设符号/求解记录/三维验证）、claim-evidence.md、claims.json、paper.md+审稿记录；
# coverage/audit/logs/build 是机器生成或机器校验的结构化证据，不占写作注意力。
# 数值绑定、消融验证、独立审稿、版式门禁四条底线与 strict 完全一致。
EXPRESS_ARTIFACTS = {
    1: ("model_plan.md",),
    2: ("model_plan.md",),
    3: ("model_plan.md",),
    4: ("model_plan.md",),
    5: ("model_plan.md",),
    6: ("coverage.json", "coverage.md"),
    7: ("paper.md", "claims.json", "claim-evidence.md"),
    8: ("audit.json", "review.md", "rebuttal.md"),
    9: ARTIFACTS[9],
}
PACES = ("strict", "express")
# 两段式审稿的第一段：阶段 3 完成后的前置路线快审记录。推荐检查，不阻塞推进。
PRE_REVIEW_FILE = "pre_review.md"
PRE_REVIEW_STATUS = re.compile(r"^\s*pre_review_status:\s*(pass|partial|skip|hold)\b\s*(.*)$")
CONFIRMATIONS = {
    "route": ("problem.md", "routes.md"),
    "assumptions": ("routes.md", "assumptions.md", "symbols.md", "model.md"),
    "results": ("validation.md", "coverage.json", "paper.md", "audit.json", "review.md", "rebuttal.md"),
}
QUESTION = re.compile(r"^#{2,6}[ \t]+(Q[1-9]\d*(?:[.-]\d+)?)(?=[ \t:：]|$)", re.M)
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", re.M)
IMAGE = re.compile(r"!\[[^\]\n]*\]\([ \t]*(?:<([^>\n]+)>|([^\s()<>]+))")
FIGURE_CAPTION = re.compile(r"!\[([^\]\n]*)\]\([ \t]*(?:<([^>\n]+)>|([^\s()<>]+))")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
REVIEW_ISSUE = re.compile(r"\[(CRITICAL|MAJOR|MINOR)-(\d+)\]")

# Hints that a figure's title or adjacent explanation identifies source and units.
SOURCE_HINTS = ("来源", "题给", "模拟", "实测", "计算", "绘制", "自绘", "生成", "数据", "仿真")
UNIT_HINTS = ("单位", "纵轴", "横轴", "无量纲", "%", "箱", "元", "人", "次", "个", "天", "周", "年", "kg", "km")


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write_text(path, content):
    with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                            prefix=f".{path.name}.", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def required_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required")
    return value


def text_list(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    for item in value:
        required_text(item, label)
    if len(set(value)) != len(value):
        raise ValueError(f"{label} has duplicate values")
    return value


def pid_alive(pid):
    """判断 PID 是否还活着。

    注意：Windows 上 ``os.kill(pid, 0)`` 不是“探测”，而是真的调用
    ``TerminateProcess``（可能把别的进程杀掉），所以这里必须走 OpenProcess 查询。
    """
    if os.name == "nt":
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True   # 进程在但没权限探测，保守当作仍持有锁
    return True


class Project:
    def __init__(self, root):
        self.root = root.resolve()
        self.state_file = self.root / "workflow-state.json"

    def path(self, name):
        path = (self.root / name).resolve()
        if path == self.root or not path.is_relative_to(self.root):
            raise ValueError(f"Path points outside the project: {name}")
        return path

    def relative(self, name):
        return self.path(name).relative_to(self.root).as_posix()

    def file(self, name):
        path = self.path(name)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing or empty artifact: {name}")
        return path

    def text(self, name):
        return self.file(name).read_text(encoding="utf-8-sig")

    def snapshot(self, names):
        return {self.relative(name): digest(self.file(name)) for name in sorted(set(names))}

    def unchanged(self, snapshot):
        try:
            return snapshot == self.snapshot(snapshot)
        except (OSError, ValueError):
            return False

    @contextmanager
    def lock(self):
        path = self.path(".cumcm-workflow.lock")
        for _ in range(2):
            try:
                handle = path.open("x", encoding="utf-8")
                break
            except FileExistsError as exc:
                stale = self._lock_is_stale(path)
                if not stale:
                    raise ValueError(
                        "Another command is using this project; see .cumcm-workflow.lock") from exc
                # 上一次 run 被超时/异常打断留下的僵尸锁：删掉重试一次。
                path.unlink(missing_ok=True)
        else:
            raise ValueError("Another command is using this project; see .cumcm-workflow.lock")
        try:
            with handle:
                handle.write(f"{os.getpid()}\n")
            yield
        finally:
            path.unlink(missing_ok=True)

    @staticmethod
    def _lock_is_stale(path):
        """锁里的 PID 已不存在 = 僵尸锁；读不出内容也当作僵尸锁放过。"""
        try:
            pid = int(path.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            return True
        if pid <= 0:
            return True
        return not pid_alive(pid)

    def question_ids(self):
        # 快跑模式只有 model_plan.md（旧项目可能还叫 brief.md），小问清单合在里面。
        name = next((candidate for candidate in ("problem.md", "model_plan.md", "brief.md")
                     if self.path(candidate).is_file()), "problem.md")
        ids = QUESTION.findall(self.text(name))
        if not ids or len(set(ids)) != len(ids):
            raise ValueError(f"{name} needs unique Q1, Q2, ... Markdown headings")
        return ids

    def run_record(self, run_id):
        if not RUN_ID.fullmatch(run_id):
            raise ValueError(f"Invalid run ID: {run_id}")
        name = f"logs/{run_id}.json"
        record = read_json(self.file(name))
        if record["status"] != "ok":
            raise ValueError(f"Run cannot support results: {run_id}")
        for files in (record["inputs"], record["outputs"]):
            if not self.unchanged(files):
                raise ValueError(f"Run evidence changed: {run_id}")
        return name, record


def archive_outputs(project, names, run_id, category):
    archived = {}
    for name in names:
        source = project.path(name)
        if source.is_file():
            destination = project.path(f"logs/{run_id}-artifacts/{category}/{name}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.replace(destination)
            archived[name] = destination.relative_to(project.root).as_posix()
    return archived


def run_solver(project, args):
    if not RUN_ID.fullmatch(args.id):
        raise ValueError("Use a simple local run ID, such as solve-01")
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise ValueError("Provide a solver command after --")
    log_name = f"logs/{args.id}.log"
    manifest = project.path(f"logs/{args.id}.json")
    log = project.path(log_name)
    if manifest.exists() or log.exists():
        raise ValueError(f"Run ID already in use: {args.id}")

    inputs = project.snapshot(args.input)
    outputs = {project.relative(name) for name in args.output}
    if (inputs.keys() & outputs or {"workflow-state.json", ".cumcm-workflow.lock"} & outputs
            or any(name.startswith("logs/") for name in outputs)):
        raise ValueError("Solver inputs, outputs and run records must be separate files")
    for name in outputs:
        if project.path(name).exists() and not project.path(name).is_file():
            raise ValueError(f"Declared output is not a file: {name}")
    log.parent.mkdir(parents=True, exist_ok=True)
    launched = False
    with log.open("xb") as stream:
        try:
            archive_outputs(project, sorted(outputs), args.id, "before")
            launched = True
            exit_code = subprocess.run(command, cwd=project.root, stdout=stream,
                                       stderr=subprocess.STDOUT, check=False).returncode
        except (OSError, KeyboardInterrupt) as exc:
            stream.write(str(exc).encode("utf-8", errors="replace"))
            exit_code = -1

    before_folder = project.path(f"logs/{args.id}-artifacts/before")
    archived = {name: (before_folder / name).relative_to(project.root).as_posix()
                for name in outputs if (before_folder / name).is_file()}
    missing = sorted(name for name in outputs
                     if not project.path(name).is_file() or not project.path(name).stat().st_size)
    inputs_changed = not project.unchanged(inputs)
    ok = not exit_code and not missing and not inputs_changed
    failed_outputs = {}
    if ok:
        produced = project.snapshot(outputs)
    else:
        produced = {}
        if launched:
            failed_outputs = archive_outputs(project, sorted(outputs), args.id, "failed")
        for name, source in archived.items():
            if not project.path(name).exists():
                project.path(source).replace(project.path(name))
    write_json(manifest, {
        "id": args.id, "time": timestamp(), "command": command, "exit_code": exit_code,
        "status": "ok" if ok else "failed", "log": log_name,
        "inputs": inputs, "outputs": produced, "missing_outputs": missing,
        "previous_outputs": {name: source for name, source in archived.items()
                             if project.path(source).is_file()},
        "failed_outputs": failed_outputs,
        "inputs_changed": inputs_changed,
    })
    if not ok:
        raise ValueError(f"Run did not verify its outputs. See {manifest.relative_to(project.root)}")
    print(f"Recorded run {args.id} ({len(produced)} outputs).")


def question_coverage(project):
    ids = project.question_ids()
    declared = read_json(project.file("coverage.json"))["questions"]
    rows = {}
    source = next((candidate for candidate in ("problem.md", "model_plan.md", "brief.md")
                   if project.path(candidate).is_file()), "problem.md")
    files = {source, "coverage.json"}
    markdown = ["# 逐问覆盖", ""]
    if not isinstance(declared, list):
        raise ValueError("coverage.json questions must be a list")
    for row in declared:
        qid = row["id"]
        if qid in rows or qid not in ids:
            raise ValueError(f"Unknown or duplicate question in coverage.json: {qid}")
        rows[qid] = row
    if missing := [qid for qid in ids if qid not in rows]:
        raise ValueError("Coverage missing questions: " + ", ".join(missing))

    for qid in ids:
        row = rows[qid]
        status = row["status"]
        if status not in ("verified", "limited", "unanswered"):
            raise ValueError(f"{qid} has unknown coverage status: {status}")
        limitation = row.get("limitation", "")
        if status != "verified":
            required_text(limitation, f"{qid} limitation")
        answer = row.get("answer", "")
        if status != "unanswered":
            required_text(answer, f"{qid} answer")
        section = required_text(row.get("section"), f"{qid} paper section")
        claims = text_list(row.get("claims", []), f"{qid} claims")
        abstract = text_list(row.get("abstract_claims", []), f"{qid} abstract claims")
        if set(abstract) - set(claims) or (status == "unanswered" and claims):
            raise ValueError(f"{qid} abstract claims must belong to an answered part of the question")

        tracked = set()
        outputs = set()
        evidence = text_list(row.get("evidence", []), f"{qid} evidence")
        code = text_list(row.get("code", []), f"{qid} code")
        runs = text_list(row.get("runs", []), f"{qid} runs")
        for run_id in runs:
            manifest, record = project.run_record(run_id)
            files.update([manifest, *record["inputs"], *record["outputs"]])
            tracked.update(record["inputs"])
            outputs.update(record["outputs"])
        evidence_paths = {project.relative(name) for name in evidence}
        if status == "verified" or claims:
            if not evidence:
                raise ValueError(f"{qid} needs evidence")
            if row.get("method") == "code":
                if not code or not runs or {project.relative(name) for name in code} - tracked:
                    raise ValueError(f"{qid} code must be listed in a successful run's inputs")
                if evidence_paths - outputs:
                    raise ValueError(f"{qid} evidence must be produced by its recorded runs")
            elif row.get("method") != "derivation" or code or runs:
                raise ValueError(f"{qid} needs a code run or a documented derivation")
            elif not any(Path(name).suffix.lower() in {".md", ".tex", ".txt", ".pdf"}
                         for name in evidence_paths):
                raise ValueError(f"{qid} needs a written derivation in its evidence")
            for field in ("model", "validation"):
                required_text(row.get(field), f"{qid} {field}")
        files.update(evidence + code)
        for field in ("model", "validation"):
            if row.get(field):
                files.add(row[field].split("#", 1)[0])
        labels = {"verified": "已验证", "limited": "受限", "unanswered": "未答"}
        markdown.extend([
            f"## {qid} · {labels[status]}", "",
            f"- 回答　{answer or '待补充'}", f"- 论文章节　{section}",
        ])
        if limitation:
            markdown.append(f"- 限制　{limitation}")
        for label, value in (
            ("模型", row.get("model")), ("运行", "、".join(runs)),
            ("代码", "、".join(code)), ("证据", "、".join(evidence)),
            ("验证", row.get("validation")), ("数字绑定", "、".join(claims)),
        ):
            if value:
                markdown.append(f"- {label}　{value}")
        markdown.append("")

    return rows, project.snapshot(files), "\n".join(markdown) + "\n"


def paper_section(heading, body_text):
    headings = list(HEADING.finditer(body_text))
    matches = [pos for pos, item in enumerate(headings) if item[2].strip() == heading]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous paper section: {heading}")
    pos = matches[0]
    start = headings[pos]
    after = next((item.start() for item in headings[pos + 1:] if len(item[1]) <= len(start[1])),
                 len(body_text))
    return body_text[start.end():after]


def paper_warnings(text, abstract):
    """Non-blocking review leads beyond numeric bindings.

    These never fail the audit; they surface the things automatic checks can
    only flag for the independent reviewer (figure provenance/units and numbers
    written by hand instead of bound to a result)."""
    warnings = []
    titles = re.findall(r"(?m)^(?:图|表)[ \t]*\d+[ \t]{2,}[^\n]+$", text)
    for image in FIGURE_CAPTION.finditer(text):
        caption, angle, plain = image.groups()
        target = unquote(angle or plain)
        if re.match(r"^[A-Za-z]+:|^//", target):
            continue
        caption = caption.strip()
        if not caption:
            warnings.append({"type": "figure_caption_empty", "figure": target,
                             "note": "图题为空，请写出编号和名称。"})
            continue
        titles.append(caption)
        details = caption
        number = re.match(r"^图[ \t]*(\d+)", caption)
        after_image = text[image.end():].partition("\n")[2].lstrip()
        following = re.split(r"\n[ \t]*\n", after_image, maxsplit=1)[0]
        if re.match(r"^(?:图注|注)\s*[：:]", following):
            details += "\n" + following
        elif number:
            preceding = re.split(r"\n[ \t]*\n", text[:image.start()].rstrip())[-1]
            reference = re.compile(rf"图[ \t]*{number[1]}(?!\d)")
            details += "\n" + "\n".join(paragraph for paragraph in (preceding, following)
                                       if reference.search(paragraph))
        if not any(hint in details for hint in SOURCE_HINTS):
            warnings.append({"type": "figure_source_missing", "figure": target, "caption": caption,
                             "note": "请核对相邻正文或图注说明中的数据来源。"})
        if not any(hint in details for hint in UNIT_HINTS):
            warnings.append({"type": "figure_unit_missing", "figure": target, "caption": caption,
                             "note": "请核对相邻说明或坐标轴上的单位。"})
    bracketed_titles = [title for title in titles if re.search(r"[()（）]", title)]
    if bracketed_titles:
        warnings.append({"type": "caption_parentheses", "examples": bracketed_titles[:6],
                         "note": "图题和表题默认保留编号与名称。括注里的来源、单位和口径移至相邻说明。"})
    # Numbers typed by hand in the abstract bypass claim binding; list for review.
    # 与 paper.py 共用同一套过滤：年份/编号/常数/题给设定不算漏绑。
    stripped = re.sub(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|$)", "", abstract, flags=re.S)
    for hit in handwritten_numbers(stripped):
        warnings.append({"type": "abstract_handwritten_number", "value": hit["value"],
                         "context": hit["context"],
                         "note": "摘要中的手写结果数字，若为关键结果应改用 {{claim}} 绑定。"})
    # Abstract-specific review leads: no formulas, adequate length, no thousands separators.
    body_of_abstract = re.sub(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|$)", "", abstract, flags=re.S)
    if re.search(r"\$[^$]+\$|\$\$", body_of_abstract):
        warnings.append({"type": "abstract_has_formula",
                         "note": "摘要里出现公式；摘要应只给问题、模型、算法和具体结果，不放公式。"})
    han = len(re.findall(r"[㐀-鿿]", body_of_abstract))
    if han < 400:
        warnings.append({"type": "abstract_too_short", "chinese_chars": han,
                         "note": f"摘要正文约 {han} 字，偏短；单倍行距下应至少占摘要页 3/4。"})
    thousands = re.findall(r"\d{1,3}(?:,\d{3})+", text)
    if thousands:
        warnings.append({"type": "thousands_separator", "examples": thousands[:5],
                         "note": f"发现 {len(thousands)} 处千分位逗号（如 1,000）；中文习惯不写千分位逗号。"})
    # Equations numbered but never referenced is a common AI/spec flaw.
    eq_labels = len(re.findall(r"\\label\{eq:", text))
    if eq_labels and not re.search(r"\\(?:eq)?ref\{eq:", text):
        warnings.append({"type": "equation_numbers_unreferenced",
                         "note": f"有 {eq_labels} 个公式编号（\\label{{eq:}}）但正文未引用；只在后文引用时才编号。"})
    # At least half of the references should be Chinese-language sources.
    ref = re.search(r"^#{1,6}\s*参\s*考\s*文\s*献[^\n]*$", text, re.M)
    if ref:
        section = text[ref.end():].split(APPENDIX)[0]
        entries = re.findall(r"^\s*(?:\[\d+\]|\d+\s*[.、)]|[-*+])\s+(.+?)\s*$", section, re.M)
        if entries:
            chinese = sum(1 for e in entries if len(re.findall(r"[㐀-鿿]", e)) >= 4)
            if chinese * 2 < len(entries):
                warnings.append({"type": "references_mostly_non_chinese",
                                 "chinese": chinese, "total": len(entries),
                                 "note": f"参考文献中文仅 {chinese}/{len(entries)}，不足一半；"
                                         "国赛论文中文文献应不少于一半。"})
    return warnings


def audit_paper(project):
    rows, inputs, _ = question_coverage(project)
    source = project.file("paper.md")
    manifest = project.file("claims.json")
    _, bindings = bind_paper(source, manifest)
    text = project.text("paper.md")
    abstract, body_text = text.split(BODY, 1)
    body_text = body_text.split(APPENDIX, 1)[0]
    in_abstract = set(CLAIM.findall(abstract))
    in_body = set(CLAIM.findall(body_text))
    if unsupported := in_abstract - in_body:
        raise ValueError("Abstract claims absent from body: " + ", ".join(sorted(unsupported)))

    claim_owner = {}
    for qid, row in rows.items():
        section = paper_section(row["section"], body_text)
        if not section.strip():
            raise ValueError(f"{qid} has an empty paper section")
        for claim in row.get("claims", []):
            if claim in claim_owner:
                raise ValueError(f"Claim has more than one owner: {claim}")
            if claim not in CLAIM.findall(section):
                raise ValueError(f"{qid} claim absent from its section: {claim}")
            claim_owner[claim] = qid
        if missing := set(row.get("abstract_claims", [])) - in_abstract:
            raise ValueError(f"{qid} expected claims absent from abstract: {', '.join(sorted(missing))}")

    figures = sorted({project.relative(unquote(angle or plain))
                      for angle, plain in IMAGE.findall(text)
                      if not re.match(r"^[A-Za-z]+:|^//", angle or plain)})
    paths = {"paper.md", "claims.json", *figures}
    paths.update(name for stage in (2, 3, 4, 5) for name in ARTIFACTS[stage]
                 if project.path(name).is_file())
    if project.path("model_plan.md").is_file():
        paths.add("model_plan.md")
    # 流程图源文件（HTML 模板等）纳入指纹：results 更新或重写后要求重绘，
    # 杜绝流程图里的数字停留在初稿。
    if project.path("figures").is_dir():
        paths.update(project.relative(path) for path in project.path("figures").glob("*.html"))
    state = read_json(project.state_file) if project.state_file.is_file() else {"stages": {}}
    paths.update(state["stages"].get("7", {}).get("files", {}))
    for name, binding in bindings.items():
        qid = claim_owner.get(name)
        declared = binding["question"]
        if qid not in (declared, f"Q{declared}"):
            raise ValueError(f"Claim {name} is unassigned or assigned to the wrong question")
        result = project.relative(binding["file"])
        evidence = {project.relative(path) for path in rows[qid]["evidence"]}
        if result not in evidence:
            raise ValueError(f"Claim result for {qid} is missing from its evidence: {result}")
        paths.add(result)
    limited = [qid for qid, row in rows.items() if row["status"] != "verified"]
    return {
        "status": "partial" if limited else "pass",
        "questions": {qid: row["status"] for qid, row in rows.items()},
        "limited_questions": limited,
        "abstract_claims": sorted(in_abstract), "checked_claims": sorted(bindings),
        "figures": figures, "draft_revision": stage_revision(state, 7),
        "warnings": paper_warnings(text, abstract),
        "files": inputs | project.snapshot(paths),
    }


def checkpoints_current(project, state, name):
    recorded = state["confirmations"].get(name)
    if recorded is None or not project.unchanged(recorded["files"]):
        return False
    if name == "results":
        return (stage_statuses(project, state)[8] in ("complete", "partial")
                and recorded.get("review_revision") == stage_revision(state, 8))
    return True


def stage_revision(state, stage):
    return state["stages"].get(str(stage), {}).get("revision")


def artifacts_for(state, stage):
    """该阶段要求的过程文档；快跑模式只认合并档案。"""
    if state.get("pace") == "express":
        return EXPRESS_ARTIFACTS[stage]
    return ARTIFACTS[stage]


def stage_statuses(project, state):
    statuses = {}
    for stage in ARTIFACTS:
        record = state["stages"].get(str(stage))
        if record is None:
            statuses[stage] = "pending"
        elif (record.get("invalidated") or record.get("prior") != stage_revision(state, stage - 1)
              or not project.unchanged(record["files"])
              or statuses.get(stage - 1) in ("stale", "pending")):
            statuses[stage] = "stale"
        elif statuses.get(stage - 1) == "partial":
            statuses[stage] = "partial"
        else:
            statuses[stage] = record["status"]
    return statuses


def confirm(project, state, args):
    if args.checkpoint == "assumptions" and not checkpoints_current(project, state, "route"):
        raise ValueError("Record the current route confirmation first")
    if args.checkpoint == "results" and stage_statuses(project, state)[8] not in ("complete", "partial"):
        raise ValueError("Complete the independent review before confirming final results")
    state["confirmations"][args.checkpoint] = {
        "time": timestamp(), "record": required_text(args.record, "Confirmation record"),
        "files": project.snapshot(CONFIRMATIONS[args.checkpoint]),
    }
    if args.checkpoint == "results":
        state["confirmations"]["results"]["review_revision"] = stage_revision(state, 8)
    print(f"Recorded confirmation: {args.checkpoint}")


def pre_review_verdict(project):
    """前置路线快审判定：(pass|partial|skip|hold|missing|invalid, 说明)。

    只读首行 `pre_review_status:`，任何异常都退化为"缺失/格式不符"并给提示，
    绝不因此拦住阶段推进——起不了隔离子 Agent 的环境必须能照常 end-to-end 直出。
    """
    path = project.path(PRE_REVIEW_FILE)
    if not path.is_file():
        return "missing", ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = PRE_REVIEW_STATUS.match(line)
        if match:
            return match.group(1), match.group(2).strip()
        return "invalid", line.strip()[:40]
    return "invalid", "空文件"


def validate_delivery(project):
    pdf_audit = compile_paper(project.file("paper.md"), project.file("claims.json"),
                              project.path("build"), check=True)
    if not all(pdf_audit["checks"].values()):
        raise ValueError("The compiled paper has unresolved format checks")
    audit = read_json(project.file("audit.json"))
    if set(audit.get("figures", [])) - set(pdf_audit.get("dependencies", {})):
        raise ValueError("Recompile the paper with its current referenced figures")
    report = read_json(project.file("originality.json"))
    scanned = project.relative(report["paper"])
    if scanned not in ("build/paper.md", "build/paper.pdf"):
        raise ValueError("Scan the rendered Markdown or PDF for final originality review")
    if report.get("paper_sha256") != digest(project.file(scanned)):
        raise ValueError("Originality report is for a different paper revision")
    if report.get("aigc", {}).get("status") == "failed":
        raise ValueError("Retry AIGC or record the unavailable model and scan with local similarity only")
    return {scanned}


def validate_claim_evidence(project):
    """阶段 7 动笔前的论证蓝图：3–4 条主张，五列都必须有实质内容。"""
    lines = project.text("claim-evidence.md").splitlines()
    labels = ("核心主张", "支撑证据", "对比基线", "潜在质疑", "回应")
    for index, line in enumerate(lines):
        if "|" not in line or not all(label in line for label in labels):
            continue
        if index + 1 >= len(lines) or not re.fullmatch(
                r"\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*", lines[index + 1]):
            break
        rows = []
        for row in lines[index + 2:]:
            if "|" not in row:
                break
            cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
            if len(cells) != 5 or any(not cell or cell in ("—", "-", "待补") for cell in cells):
                raise ValueError("claim-evidence.md 每条主张必须填齐五列，不留空或待补")
            rows.append(cells)
        if not 3 <= len(rows) <= 4:
            raise ValueError("claim-evidence.md 必须恰好列出 3–4 条核心主张")
        return rows
    raise ValueError("claim-evidence.md 缺少五列核心主张—证据映射表")


def rebuttal_rows(text):
    rows = {}
    for line in text.splitlines():
        if "|" not in line:
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if not cells:
            continue
        match = REVIEW_ISSUE.fullmatch(cells[0])
        if not match:
            continue
        issue = match.group(0)
        if issue in rows:
            raise ValueError(f"rebuttal.md 中意见编号重复：{issue}")
        rows[issue] = cells
    return rows


def validate_rebuttal(project):
    """CRITICAL/MAJOR 必须逐条闭环；CRITICAL 还须有隔离二次复核记录。"""
    review = project.text("review.md")
    rebuttal = project.text("rebuttal.md")
    issues = {match.group(0): match.group(1) for match in REVIEW_ISSUE.finditer(review)}
    rows = rebuttal_rows(rebuttal)
    unknown = sorted(set(rows) - set(issues))
    if unknown:
        raise ValueError("rebuttal.md 含有 review.md 中不存在的意见编号：" + ", ".join(unknown))
    open_blocking = []
    for issue, severity in issues.items():
        cells = rows.get(issue)
        if severity not in ("CRITICAL", "MAJOR"):
            continue
        closed = bool(cells and len(cells) >= 5 and cells[1].upper() == severity)
        if closed:
            conclusion, location, verification = cells[2:5]
            if (not conclusion or not location or not verification
                    or any(value in ("—", "-", "待补", "待复验") for value in cells[2:5])):
                closed = False
            elif re.search(r"待|未通过|未复验|未关闭", verification):
                closed = False
            elif "已采纳" in conclusion or "已修复" in conclusion or "已关闭" in conclusion:
                closed = bool(re.search(r"通过|已复验|闭环|已关闭", verification))
            elif "说明理由" in conclusion or "不采纳" in conclusion:
                closed = len(location) >= 4 and len(verification) >= 4
            else:
                closed = False
        if not closed:
            open_blocking.append(issue)
    if open_blocking:
        raise ValueError("Unclosed review findings: " + ", ".join(sorted(open_blocking)) +
                         "；在 rebuttal.md 填齐处理结论、改动位置和复验结果")
    critical = sorted(issue for issue, severity in issues.items() if severity == "CRITICAL")
    if critical:
        status = re.search(r"^second_review_status:\s*(\S+)", rebuttal, re.M)
        reviewer = re.search(r"^second_reviewer:\s*(\S.*)$", rebuttal, re.M)
        scope = re.search(r"^second_review_scope:\s*(.+)$", rebuttal, re.M)
        covered = set()
        if scope:
            for item in re.findall(r"\[?(?:CRITICAL|MAJOR|MINOR)-\d+\]?", scope.group(1)):
                covered.add("[" + item.strip("[]") + "]")
        if (not status or status.group(1) != "pass" or not reviewer
                or not set(critical).issubset(covered)):
            raise ValueError("Secondary isolated review required for: " + ", ".join(critical) +
                             "；填写 second_review_status/second_reviewer/second_review_scope")
        who = reviewer.group(1).strip()
        # 脚本不能冒充隔离子 Agent：second_reviewer 写 src/recheck.py 之类直接拦截。
        if re.search(r"\.(?:py|sh|bat|ps1|exe)\b|[/\\]", who):
            raise ValueError("second_reviewer 不能是脚本或文件路径：CRITICAL 二次复核必须由"
                             "独立隔离上下文的子 Agent 完成，脚本自检不算独立审稿")
        if not re.search(r"隔离|独立", who) or not re.search(r"PDF|pdf|视觉|抽检", who):
            raise ValueError("second_reviewer 必须注明独立隔离上下文复核且含 PDF 视觉抽检，"
                             "例如“全新上下文隔离复核子 Agent（含 PDF 视觉抽检）”")
    return issues


def complete(project, state, args):
    stage = args.stage
    statuses = stage_statuses(project, state)
    if stage > 1 and statuses[stage - 1] not in ("complete", "partial"):
        raise ValueError(f"Stage {stage - 1} must be current before stage {stage}")
    if (args.run or args.derivation_only) and stage != 4:
        raise ValueError("--run and --derivation-only are options for stage 4")
    if args.partial and stage < 4:
        raise ValueError("Record incomplete results from stage 4 onward")
    partial = args.partial or statuses.get(stage - 1) == "partial"
    if args.partial:
        required_text(args.note, "Partial completion reason (--note)")
    files = set(artifacts_for(state, stage)) | set(args.watch)
    if stage in (4, 7) and project.path("figures").is_dir():
        # 流程图源文件自动纳入阶段 4/7 依赖指纹：改了 HTML 模板或 results 更新，
        # 阶段即 stale，必须重绘流程图再重新 complete。
        files.update(project.relative(path) for path in project.path("figures").glob("*.html"))

    if stage == 1:
        project.question_ids()
    elif stage in (3, 9):
        gates = ("route", "assumptions") if stage == 3 else ("results",)
        if state.get("pace") == "express":
            # 快跑模式不做中途强停顿：三处人工确认后置到成稿后统一复核，
            # 但审计、独立审稿、交付校验照旧，可信底线不变。
            print(f"Express 模式：跳过 {', '.join(gates)} 中途确认，定稿后统一复核。")
            if stage == 3:
                verdict, detail = pre_review_verdict(project)
                if args.skip_pre_review or verdict == "skip":
                    # 推荐检查，不是阻塞门：环境里起不了隔离子 Agent 时明确跳过。
                    print("Express 模式：前置路线快审已跳过（--skip-pre-review / "
                          "pre_review_status: skip），阶段推进不受影响。")
                elif verdict == "missing":
                    print("Express 模式建议：阶段 3 完成后先做一次前置路线快审——隔离子 Agent 只读"
                          "题面 + model_plan.md，按 references/review.md 的十条清单核查审题/约束/"
                          "痛点升维/小规模试算，写入 pre_review.md（首行 "
                          "pre_review_status: pass|partial|hold）。不具备子 Agent 环境时加 "
                          "--skip-pre-review，不阻塞后续阶段。")
                elif verdict == "hold":
                    print("[WARN] 前置路线快审为 hold：" + (detail or "见 pre_review.md") +
                          "——按流程应回退阶段 3 重选路线；若判断可继续，请在 "
                          "model_plan.md 或 rebuttal.md 记录理由。")
                elif verdict == "invalid":
                    print(f"Express 模式：前置路线快审记录格式不符（首行读作 {detail!r}），"
                          "应写 pre_review_status: pass|partial|hold|skip；本条仅提示，不阻塞推进。")
                    files.add(PRE_REVIEW_FILE)
                else:
                    files.add(PRE_REVIEW_FILE)
                    print(f"Express 模式：前置路线快审 {verdict}，已纳入阶段 3 指纹。")
        else:
            for gate in gates:
                if not checkpoints_current(project, state, gate):
                    raise ValueError(f"Missing or outdated human confirmation: {gate}")
                files.update(CONFIRMATIONS[gate])

    if stage == 4:
        if args.derivation_only and args.run:
            raise ValueError("Select solver runs or a derivation-only workflow")
        if not (args.run or args.derivation_only or args.partial):
            raise ValueError("Provide a successful run, a derivation, or an explicit partial status")
        for run_id in args.run:
            manifest, run = project.run_record(run_id)
            files.update([manifest, *run["inputs"], *run["outputs"]])
    elif stage == 5 and state.get("pace") == "express":
        # express 只省文档，不省验证：三维验证必须写在 model_plan.md 里。
        plan = project.text("model_plan.md")
        missing = [word for word in ("基线", "消融", "失效") if word not in plan]
        if missing:
            raise ValueError("model_plan.md 缺少三维验证记录：" + "、".join(missing) +
                             "；express 不放松基线对比、消融实验与失效边界")
    elif stage == 6:
        rows, evidence, markdown = question_coverage(project)
        write_text(project.path("coverage.md"), markdown)
        files.update(evidence)
        partial = partial or any(row["status"] != "verified" for row in rows.values())
    elif stage == 7:
        validate_claim_evidence(project)
        bind_paper(project.file("paper.md"), project.file("claims.json"))
    elif stage == 8:
        audit = read_json(project.file("audit.json"))
        if audit != audit_paper(project):
            raise ValueError("Re-run the consistency audit on the current artifacts")
        lines = project.text("review.md").splitlines()
        judgement = re.fullmatch(r"review_status: (pass|partial)", lines[0].strip()) if lines else None
        if not judgement or len(lines) < 3 or not re.fullmatch(r"reviewer: \S.*", lines[1]):
            raise ValueError("A completed independent review is required; see references/review.md")
        if lines[2] != f"audit_sha256: {digest(project.file('audit.json'))}":
            raise ValueError("Independent review is for a different audit revision")
        validate_rebuttal(project)
        files.update(audit["files"])
        partial = partial or audit["status"] == "partial" or judgement[1] == "partial"
    elif stage == 9:
        files.update(validate_delivery(project))

    status = "partial" if partial else "complete"
    record = {
        "status": status, "files": project.snapshot(files),
        "prior": stage_revision(state, stage - 1),
    }
    revision = sha256(json.dumps(record, sort_keys=True).encode("utf-8")).hexdigest()
    state["stages"][str(stage)] = dict(record, revision=revision, time=timestamp(), note=args.note)
    print(f"Stage {stage}: {status}.")


def rollback(state, args):
    reason = required_text(args.reason, "Rollback reason")
    for stage, record in state["stages"].items():
        if int(stage) >= args.stage:
            record["invalidated"] = True
    if args.stage <= 3:
        state["confirmations"].pop("assumptions", None)
    state["confirmations"].pop("results", None)
    state["rollbacks"].append({"stage": args.stage, "reason": reason, "time": timestamp()})
    print(f"Stage {args.stage} and later stages require re-evaluation.")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init")
    init.add_argument("--mode", choices=("training", "contest"), required=True)
    init.add_argument("--pace", choices=PACES, default=None,
                      help="strict: 九阶段全套过程文档 + 三处人工确认；"
                           "express: 过程文档收敛为 model_plan.md 等 4 组核心产物、确认后置"
                           "（默认 training=express, contest=strict）")
    for action in ("status", "coverage", "audit"):
        commands.add_parser(action)
    execute = commands.add_parser("run")
    execute.add_argument("--id", required=True)
    execute.add_argument("--input", action="append", required=True)
    execute.add_argument("--output", action="append", required=True)
    execute.add_argument("command", nargs=argparse.REMAINDER)
    mark = commands.add_parser("complete")
    mark.add_argument("stage", choices=ARTIFACTS, type=int)
    mark.add_argument("--watch", action="append", default=[])
    mark.add_argument("--run", action="append", default=[])
    mark.add_argument("--derivation-only", action="store_true")
    mark.add_argument("--partial", action="store_true")
    mark.add_argument("--skip-pre-review", action="store_true",
                      help="express 模式下跳过阶段 3 的前置路线快审（推荐检查，不阻塞推进）")
    mark.add_argument("--note", default="")
    back = commands.add_parser("rollback")
    back.add_argument("stage", choices=ARTIFACTS, type=int)
    back.add_argument("--reason", required=True)
    approve = commands.add_parser("confirm")
    approve.add_argument("checkpoint", choices=CONFIRMATIONS)
    approve.add_argument("--record", required=True)
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    project = Project(args.root)
    try:
        if args.action == "status":
            state = read_json(project.state_file)
            result = {"mode": state["mode"], "pace": state.get("pace", "strict"),
                      "pre_review": pre_review_verdict(project)[0],
                      "stages": stage_statuses(project, state),
                      "confirmed": {key: checkpoints_current(project, state, key)
                                    for key in CONFIRMATIONS}}
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        if args.action == "init":
            project.root.mkdir(parents=True, exist_ok=True)
        with project.lock():
            if args.action == "run":
                run_solver(project, args)
                return
            if args.action == "coverage":
                _, _, markdown = question_coverage(project)
                write_text(project.path("coverage.md"), markdown)
                print("Wrote coverage.md.")
                return
            if args.action == "audit":
                audit = audit_paper(project)
                report = project.path("audit.json")
                write_json(report, audit)
                print(f"Consistency audit: {audit['status']}.")
                if audit.get("warnings"):
                    print(f"Review leads (non-blocking): {len(audit['warnings'])}; see audit.json warnings.")
                print(f"audit_sha256: {digest(report)}")
                return
            if args.action == "init":
                if project.state_file.exists():
                    raise ValueError("A workflow already exists; use status to resume")
                pace = args.pace or "strict"
                state = {"mode": args.mode, "pace": pace, "stages": {},
                         "confirmations": {}, "rollbacks": []}
                print(f"Initialized {args.mode} workflow ({pace} pace).")
            else:
                state = read_json(project.state_file)
                if args.action == "confirm":
                    confirm(project, state, args)
                elif args.action == "rollback":
                    rollback(state, args)
                elif args.action == "complete":
                    complete(project, state, args)
            write_json(project.state_file, state)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
