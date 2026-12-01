"""Compare local document passages and optionally score Chinese prose offline."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree
from zipfile import ZipFile


@dataclass
class Passage:
    location: str
    text: str

    @property
    def normalized(self):
        text = unicodedata.normalize("NFKC", self.text).casefold()
        return "".join(char for char in text if char.isalnum())


EXCLUDED_SECTION = re.compile(
    r"^(?:第?[一二三四五六七八九十\d]+[.、\s]+)?"
    r"(?:参\s*考\s*文\s*献|致\s*谢|AI\s*工具使用(?:声明|说明)|附\s*录)(?:[：:\s]|$)", re.I)
SUPPORTED = {".txt", ".md", ".pdf", ".docx"}


def prose_units(text):
    text = re.sub(r"\A---[ \t]*\n.*?\n---[ \t]*(?:\n|$)", "", text, count=1, flags=re.S)
    text = re.sub(r"(?ms)^(?:`{3,}|~{3,})[^\n]*\n.*?^(?:`{3,}|~{3,})[^\n]*(?:\n|$)", "\n", text)
    text = re.sub(r"(?s)<!--.*?-->|\$\$.*?\$\$|\\\[.*?\\\]", "", text)
    return re.split(r"\n\s*\n|(?m:$(?=\n[ \t]*#))", text)


def load_passages(path, include_appendix=False):
    suffix = path.suffix.lower()
    missing_text = []
    if suffix == ".pdf":
        page_groups = []
        try:
            import pymupdf
            with pymupdf.open(path) as document:
                for number, page in enumerate(document, 1):
                    blocks = page.get_text("blocks", sort=True)
                    page_text = "\n\n".join(block[4].strip() for block in blocks if block[-1] == 0)
                    page_text = re.sub(r"(?m)^[ \t]*\d+[ \t]*$", "", page_text)
                    if not any(char.isalnum() for char in page_text):
                        missing_text.append(number)
                    page_groups.append((f"p.{number}", prose_units(page_text)))
        except ImportError:
            # 没装 PyMuPDF 时退回 poppler：pdftotext 按 \f 分页，页码清理逻辑保持一致。
            import subprocess
            res = subprocess.run(["pdftotext", str(path), "-"],
                                 capture_output=True, text=True, check=True)
            raw_pages = res.stdout.split("\f")
            if raw_pages and not raw_pages[-1].strip():
                raw_pages = raw_pages[:-1]
            for number, page_text in enumerate(raw_pages, 1):
                page_text = re.sub(r"(?m)^[ \t]*\d+[ \t]*$", "", page_text)
                if not any(char.isalnum() for char in page_text):
                    missing_text.append(number)
                page_groups.append((f"p.{number}", prose_units(page_text)))
    elif suffix == ".docx":
        namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        paragraphs = ["".join(node.text or "" for node in para.findall(".//w:t", namespace))
                      for para in root.findall("w:body/w:p", namespace)]
        page_groups = [("docx", paragraphs)]
    elif suffix in {".txt", ".md"}:
        page_groups = [("text", prose_units(path.read_text(encoding="utf-8-sig")))]
    else:
        raise ValueError(f"Unsupported input format: {path.name}")

    passages = []
    excluded = False
    for page, blocks in page_groups:
        for index, unit in enumerate(blocks, 1):
            unit = unit.strip()
            if not unit:
                continue
            heading = re.match(r"^#{1,6}\s+([^\n]+)\n*", unit)
            label = heading[1].strip() if heading else unit.splitlines()[0].strip()
            if not include_appendix and EXCLUDED_SECTION.match(label):
                excluded = True
                continue
            if heading:
                excluded = False
                unit = unit[heading.end():]
            if excluded:
                continue
            lines = [line for line in unit.splitlines()
                     if not line.lstrip().startswith(("|", "\\", "![", "```", "~~~"))]
            unit = " ".join(lines)
            unit = re.sub(r"\$[^$\n]+\$|`[^`\n]*`", "", unit)
            unit = re.sub(r"\{\{claim:[a-zA-Z0-9_.-]+\}\}", "", unit)
            unit = re.sub(r"\[([^\]\n]+)\]\([^)\n]+\)", r"\1", unit)
            unit = " ".join(unit.split())
            if unit:
                passages.append(Passage(f"{page}:{index}", unit))
    return passages, missing_text


def shingles(text, size):
    return {text[index:index + size] for index in range(len(text) - size + 1)}


def compare(paper, sources, minimum, internal=False):
    index = defaultdict(list)
    size = min(minimum, 12)
    for source_number, (_, _, normalized) in enumerate(sources):
        for key in shingles(normalized, size):
            index[key].append(source_number)

    hits = []
    for row, passage in enumerate(paper):
        normalized = passage.normalized
        candidates = set()
        for key in shingles(normalized, size):
            candidates.update(index[key])
        matches = []
        for candidate in candidates:
            if internal and candidate >= row:
                continue
            name, other, target = sources[candidate]
            block = SequenceMatcher(None, normalized, target, autojunk=False).find_longest_match()
            if block.size >= minimum:
                matches.append((block, name, other))
        for block, name, other in sorted(
            matches, key=lambda item: (-item[0].size, item[1], item[2].location)
        )[:5]:
            hits.append({"location": passage.location, "source": name,
                         "source_location": other.location, "common_characters": block.size,
                         "shared_normalized_excerpt": normalized[block.a:block.a + min(block.size, 100)],
                         "paper_excerpt": passage.text[:180], "source_excerpt": other.text[:180]})
    return hits


def chinese_scores(passages, model_dir, ai_label):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_dir, local_files_only=True, trust_remote_code=False, use_safetensors=True
    ).eval()
    if model.config.num_labels != 2 or ai_label not in (0, 1):
        raise ValueError("Expected a binary detector and verified machine-generated label index")

    results = []
    skipped = defaultdict(int)
    limit = min(512, getattr(model.config, "max_position_embeddings", 512))
    for passage in passages:
        han = len(re.findall(r"[\u3400-\u9fff]", passage.text))
        if han < 60 or han * 2 < len(passage.normalized):
            skipped["too_short_or_not_mainly_chinese"] += 1
            continue
        inputs = tokenizer(passage.text, return_tensors="pt", verbose=False)
        if inputs.input_ids.shape[1] > limit:
            skipped["over_model_context"] += 1
            continue
        with torch.inference_mode():
            score = model(**inputs).logits.softmax(dim=-1)[0, ai_label].item()
        results.append({"location": passage.location, "model_score": round(score, 6),
                        "excerpt": passage.text[:180]})
    results.sort(key=lambda row: (-row["model_score"], row["location"]))
    return {"status": "scored" if results else "no_eligible_passages", "model": model_dir.name,
            "ai_label_index": ai_label, "scored_passages": results, "skipped": dict(skipped)}


def audit(paper, corpus, minimum, model_dir, ai_label):
    paper_hash = sha256(paper.read_bytes()).hexdigest()
    base, missing = load_passages(paper)
    indexed = []
    corpus_coverage = []
    for path in corpus:
        passages, empty_pages = load_passages(path, include_appendix=True)
        indexed.extend((str(path), passage, passage.normalized) for passage in passages)
        corpus_coverage.append({"file": str(path), "passages": len(passages),
                                "pdf_pages_without_extractable_text": empty_pages})
    own = [("同一文档", passage, passage.normalized) for passage in base]
    report = {
        "paper": str(paper),
        "paper_sha256": paper_hash,
        "passages": len(base),
        "pdf_pages_without_extractable_text": missing,
        "internal_matches": compare(base, own, minimum, internal=True),
        "corpus_status": "compared" if base and indexed else "insufficient_text_or_corpus",
        "corpus_files": corpus_coverage,
        "corpus_passages": len(indexed),
        "minimum_common_characters": minimum,
        "corpus_matches": compare(base, indexed, minimum),
        "aigc": {"status": "no_local_model"},
        "interpretation": (
            "Only local corpus overlap and optional paragraph classifier scores. "
            "Review matches, citations and author records manually. "
            "Scores are not an AI-written percentage or evidence of authorship."
        ),
    }
    if model_dir:
        try:
            report["aigc"] = chinese_scores(base, model_dir, ai_label)
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            report["aigc"] = {"status": "failed", "error": str(exc)}
    if sha256(paper.read_bytes()).hexdigest() != paper_hash:
        raise ValueError("Paper changed during the scan; rerun on the current version")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    parser.add_argument("--corpus", nargs="*", default=[], type=Path)
    parser.add_argument("--minimum", type=int, default=30)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--ai-label", type=int, choices=(0, 1))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.minimum < 12 or (args.model_dir is None) != (args.ai_label is None):
        parser.error("Use a minimum of at least 12 and provide both model directory and verified AI label, or neither.")
    paper = args.paper.resolve()
    try:
        paths = set()
        for supplied in args.corpus:
            if not supplied.exists():
                raise FileNotFoundError(supplied)
            if supplied.is_dir():
                paths.update(path.resolve() for path in supplied.rglob("*") if path.suffix.lower() in SUPPORTED)
            else:
                paths.add(supplied.resolve())
        paths.discard(paper)
        if args.out.resolve() in paths | {paper}:
            raise ValueError("Select a separate output file")
        if args.model_dir and not args.model_dir.is_dir():
            raise ValueError("Provide a local detector directory")
        report = audit(paper, sorted(paths), args.minimum, args.model_dir, args.ai_label)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, ImportError) as exc:
        parser.exit(2, f"{exc}\n")
    print(f"Passages: {report['passages']}. Source matches: {len(report['corpus_matches'])}. "
          f"AIGC: {report['aigc']['status']}.")
    if report["aigc"]["status"] == "failed":
        parser.exit(1, "Detector failed. See the audit report.\n")


if __name__ == "__main__":
    main()
