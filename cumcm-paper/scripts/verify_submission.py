"""复核已定稿的参赛作品目录或外层 ZIP，输出实际文件的 MD5 与核验结果。"""

import argparse
import hashlib
import io
import json
import re
import stat
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from package import (AI_DETAIL_NAME, MAX_BYTES, PAPER_NAME, SUPPORT_NAME,
                     TOP_FOLDER_ZH, paper_ai_statement, pdf_text_and_meta,
                     support_exclusion_reason)


def zip_members(archive):
    """Check paths before reading from a ZIP. Directory entries are optional."""
    files = {}
    seen = set()
    for info in archive.infolist():
        name = info.orig_filename.removesuffix("/")
        parts = name.split("/")
        key = name.casefold()
        if (re.search(r"[\\:\x00-\x1f]", name)
                or any(not part or part.endswith((".", " ")) for part in parts)
                or stat.S_ISLNK(info.external_attr >> 16)):
            raise ValueError(f"ZIP 路径无效 {info.orig_filename!r}")
        if key in seen:
            raise ValueError(f"ZIP 路径重复 {name}")
        seen.add(key)
        if not info.is_dir():
            files[name] = info
    file_keys = {name.casefold() for name in files}
    for name in files:
        if any(parent.as_posix().casefold() in file_keys for parent in PurePosixPath(name).parents):
            raise ValueError(f"ZIP 中的文件占用了目录路径 {name}")
    return files


def check_crc(archive):
    bad = archive.testzip()
    if bad is not None:
        raise ValueError(f"ZIP 完整性校验失败 {bad}")


def check_payloads(sizes):
    if PAPER_NAME not in sizes or sizes.keys() - {PAPER_NAME, SUPPORT_NAME}:
        raise ValueError(f"提交版应含 {PAPER_NAME} 及可选的 {SUPPORT_NAME}，发现 {sorted(sizes)}")
    for name, size in sizes.items():
        if not 0 < size <= MAX_BYTES:
            raise ValueError(f"{name} 大小为 {size} 字节，提交版要求非空且不超过 {MAX_BYTES} 字节")


def load_submission(target):
    if target.is_dir():
        entries = {p.name: p for p in target.iterdir()}
        if any(not p.is_file() for p in entries.values()):
            raise ValueError("提交目录内应只有待提交的文件")
        check_payloads({name: p.stat().st_size for name, p in entries.items()})
        return {name: p.read_bytes() for name, p in entries.items()}, None

    with target.open("rb") as stream:
        with zipfile.ZipFile(stream) as archive:
            files = zip_members(archive)
            prefix = "参赛作品/" if all(name.startswith("参赛作品/") for name in files) else ""
            contents = {name.removeprefix(prefix): info for name, info in files.items()}
            check_payloads({name: info.file_size for name, info in contents.items()})
            directories = {info.filename for info in archive.infolist() if info.is_dir()}
            if directories - {prefix}:
                raise ValueError(f"提交 ZIP 中发现多余目录 {sorted(directories - {prefix})}")
            check_crc(archive)
            data = {name: archive.read(info) for name, info in contents.items()}
        stream.seek(0)
        digest = hashlib.md5()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return data, digest.hexdigest()


def appendix_paths(text):
    heading = re.search(
        r"(?m)^[ \t]*附[ \t]*录[ \t]*(?:A|[1１])[ \t]*(?:(?:支撑材料)?文件列表)?[ \t]*$", text)
    if heading is None:
        return set()
    section = re.split(
        r"(?m)^[ \t]*附[ \t]*录[ \t]*(?:[B-Z]|[2-9２-９]\d*|[1１]\d+)(?=[ \t\n]|$)",
        text[heading.end():], maxsplit=1)[0]
    prefixes = tuple(folder + "/" for folder in TOP_FOLDER_ZH.values())
    paths = set()
    for line in section.splitlines():
        name = re.split(r"[ \t]{2,}", line.strip(), maxsplit=1)[0]
        if re.match(r"^AI[ \t]*工具使用详情\.pdf(?:[ \t]|$)", name):
            paths.add(AI_DETAIL_NAME)
        elif name.startswith(prefixes):
            if re.search(r"(?:/|\.[A-Za-z0-9]{1,8})$", name):
                paths.add(name)
                continue
            # Some PDF extractors put a short separator between the two columns.
            first_cell = re.match(r"^(.+?\.[A-Za-z0-9]{1,8})(?=[ \t]+\S)", name)
            if first_cell:
                paths.add(first_cell[1])
    return paths


def indexed(name, paths):
    return name in paths or any(path.endswith("/") and name.startswith(path) for path in paths)


def inspect_pdf(blob, path, identity):
    path.write_bytes(blob)
    text, meta = pdf_text_and_meta(path, page_separator="\n\f\n")
    if not text.strip():
        raise ValueError(f"{path.name} 需要包含可提取的正文")
    if path.name == PAPER_NAME and meta.get("author", "").strip():
        raise ValueError(f"{PAPER_NAME} 的 Author 元数据非空")
    if any(word in text or any(word in value for value in meta.values()) for word in identity):
        raise ValueError(f"{path.name} 命中待核对的身份关键词")
    return text


def verify(target, compare_with=None, expect_ai=False, identity=()):
    data, outer_md5 = load_submission(target)
    if compare_with is not None:
        approved, _ = load_submission(compare_with)
        if data != approved:
            different = sorted(name for name in data.keys() | approved.keys()
                               if data.get(name) != approved.get(name))
            raise ValueError(f"与对照版本内容不同 {different}")

    support_names = set()
    detail = None
    if SUPPORT_NAME in data:
        with zipfile.ZipFile(io.BytesIO(data[SUPPORT_NAME])) as support:
            files = zip_members(support)
            support_names = set(files)
            if not support_names:
                raise ValueError(f"{SUPPORT_NAME} 没有文件")
            for name in sorted(support_names):
                root, separator, _ = name.partition("/")
                if ((name != AI_DETAIL_NAME and (not separator or root not in TOP_FOLDER_ZH.values()))
                        or support_exclusion_reason(name)):
                    raise ValueError(f"支撑包中发现不属于提交清单的文件 {name}")
                if any(word in name for word in identity):
                    raise ValueError(f"{SUPPORT_NAME} 内文件名命中待核对的身份关键词")
            check_crc(support)
            if AI_DETAIL_NAME in files:
                detail = support.read(files[AI_DETAIL_NAME])

    with TemporaryDirectory(prefix="cumcm-check-") as folder:
        scratch = Path(folder)
        paper = inspect_pdf(data[PAPER_NAME], scratch / PAPER_NAME, identity)
        if detail is not None:
            inspect_pdf(detail, scratch / AI_DETAIL_NAME, identity)

    first_page = paper.split("\f", 1)[0]
    if re.search(r"(?m)^[^\S\n]*摘\s*要[^\S\n]*$", first_page) is None:
        raise ValueError(f"{PAPER_NAME} 首页未找到摘要标题")
    _, declaration = paper_ai_statement(paper)
    if expect_ai and declaration != "used":
        raise ValueError("已知使用了 AI，论文参考文献前应有使用声明")
    if declaration == "used" and detail is None:
        raise ValueError(f"论文声明使用了 AI，支撑包根目录缺少 {AI_DETAIL_NAME}")
    if declaration == "unused" and detail is not None:
        raise ValueError("论文声明未使用 AI，支撑材料中有使用详情")

    paths = appendix_paths(paper)
    missing = {name for name in paths if name not in support_names
               and not (name.endswith("/") and any(p.startswith(name) for p in support_names))}
    if missing:
        raise ValueError(f"附录所列路径在支撑包中缺失 {sorted(missing)}")
    review = []
    if support_names and not paths:
        review.append("请对照实际支撑包检查附录文件清单")
    elif paths:
        unlisted = sorted(name for name in support_names if not indexed(name, paths))
        if unlisted:
            review.append(f"支撑包有 {len(unlisted)} 个文件未匹配到附录路径，请核对清单：{unlisted[:5]}")
    if declaration is None:
        review.append("未识别到模板 AI 声明，请按当届规定核对实际声明")

    return {
        "archive_md5": outer_md5,
        "files": {name: {"bytes": len(blob), "md5": hashlib.md5(blob).hexdigest()}
                  for name, blob in data.items()},
        "support_files": len(support_names),
        "appendix_paths_checked": len(paths),
        "ai_statement": declaration,
        "ai_detail_present": detail is not None,
        "compared_with": str(compare_with) if compare_with is not None else None,
        "review": review,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="实际提交目录或外层 ZIP")
    parser.add_argument("--compare-with", type=Path, help="与已确认版本逐文件比较")
    parser.add_argument("--expect-ai", action="store_true", help="已知使用了 AI，要求声明与附件都在")
    parser.add_argument("--identity", default="", help="逗号分隔的姓名、学校等身份关键词")
    args = parser.parse_args()
    identity = tuple(word.strip() for word in args.identity.split(",") if word.strip())
    try:
        report = verify(args.target, args.compare_with, args.expect_ai, identity)
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, zlib.error) as error:
        parser.exit(1, f"核验失败：{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
