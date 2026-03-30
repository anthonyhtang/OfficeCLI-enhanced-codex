#!/usr/bin/env python3
import argparse
import io
import json
import random
import re
import shutil
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import xml.etree.ElementTree as ET


TOKEN_RE = re.compile(r"\s+|[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*|[^\w\s]", re.UNICODE)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Apply tracked revisions to a DOCX using paragraph-level rewrite targets."
    )
    parser.add_argument("docx", help="Path to the input DOCX")
    parser.add_argument(
        "--revisions-json",
        required=True,
        help="JSON file mapping paragraph indices to replacement text",
    )
    parser.add_argument("--author", default="Codex")
    parser.add_argument("--seed", type=int, default=20260330)
    parser.add_argument("--min-delay", type=int, default=60)
    parser.add_argument("--max-delay", type=int, default=120)
    parser.add_argument(
        "--start-time",
        help="UTC start time in ISO format, default: now",
    )
    parser.add_argument(
        "--backup",
        help="Optional backup DOCX path. Default: <name>.before-trackchanges.docx",
    )
    return parser.parse_args()


def load_revisions(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return {int(k): str(v) for k, v in data.items()}


def iter_nsmap(xml_bytes: bytes):
    nsmap = {}
    for _, item in ET.iterparse(io.BytesIO(xml_bytes), events=("start-ns",)):
        prefix, uri = item
        nsmap[prefix or ""] = uri
    return nsmap


def qn(nsmap, name: str):
    prefix, local = name.split(":", 1)
    return f"{{{nsmap[prefix]}}}{local}"


def root_opening_tag(xml_bytes: bytes):
    text = xml_bytes.decode("utf-8", errors="replace")
    return re.search(r"<[^!?][^>]*>", text).group(0)


def replace_root_opening(serialized: bytes, opening_tag: str):
    text = serialized.decode("utf-8")
    text = re.sub(r"<[^!?][^>]*>", opening_tag, text, count=1)
    return text.encode("utf-8")


def paragraph_text(p, nsmap):
    parts = []
    for elem in p.iter():
        if elem.tag in {qn(nsmap, "w:t"), qn(nsmap, "w:delText")} and elem.text:
            parts.append(elem.text)
    return "".join(parts)


def first_run_props(p, nsmap):
    for child in p:
        if child.tag == qn(nsmap, "w:r"):
            rpr = child.find(qn(nsmap, "w:rPr"))
            if rpr is not None:
                return deepcopy(rpr)
    return None


def tokenize(text: str):
    return TOKEN_RE.findall(text)


def render_tokens(tokens):
    return "".join(tokens)


def grouped_diffs(old_text: str, new_text: str):
    from difflib import SequenceMatcher

    old_tokens = tokenize(old_text)
    new_tokens = tokenize(new_text)
    matcher = SequenceMatcher(a=old_tokens, b=new_tokens, autojunk=False)
    pieces = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            pieces.append(("equal", render_tokens(old_tokens[i1:i2])))
            continue

        deleted = render_tokens(old_tokens[i1:i2])
        inserted = render_tokens(new_tokens[j1:j2])
        if deleted:
            pieces.append(("delete", deleted))
        if inserted:
            pieces.append(("insert", inserted))

    merged = []
    for kind, text in pieces:
        if not text:
            continue
        if merged and merged[-1][0] == kind:
            merged[-1] = (kind, merged[-1][1] + text)
        else:
            merged.append((kind, text))
    return merged


def preserve_space(elem, text):
    if text.startswith(" ") or text.endswith(" "):
        elem.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    elem.text = text


def append_plain_run(parent, text, rpr, nsmap):
    run = ET.SubElement(parent, qn(nsmap, "w:r"))
    if rpr is not None:
        run.append(deepcopy(rpr))
    t = ET.SubElement(run, qn(nsmap, "w:t"))
    preserve_space(t, text)


def append_revision(parent, kind, text, rpr, nsmap, rev_id, author, stamp):
    tag = "w:ins" if kind == "insert" else "w:del"
    rev = ET.SubElement(
        parent,
        qn(nsmap, tag),
        {
            qn(nsmap, "w:id"): str(rev_id),
            qn(nsmap, "w:author"): author,
            qn(nsmap, "w:date"): stamp,
        },
    )
    run = ET.SubElement(rev, qn(nsmap, "w:r"))
    if rpr is not None:
        run.append(deepcopy(rpr))
    text_tag = qn(nsmap, "w:t") if kind == "insert" else qn(nsmap, "w:delText")
    t = ET.SubElement(run, text_tag)
    preserve_space(t, text)


def main():
    args = parse_args()
    docx_path = Path(args.docx)
    revisions = load_revisions(Path(args.revisions_json))
    backup_path = Path(args.backup) if args.backup else docx_path.with_name(
        f"{docx_path.stem}.before-trackchanges{docx_path.suffix}"
    )

    if args.start_time:
        start_time = datetime.fromisoformat(args.start_time.replace("Z", "+00:00"))
        if start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=timezone.utc)
        else:
            start_time = start_time.astimezone(timezone.utc)
    else:
        start_time = datetime.now(timezone.utc)

    shutil.copy2(docx_path, backup_path)
    with ZipFile(backup_path, "r") as zin:
        files = {name: zin.read(name) for name in zin.namelist()}

    original_doc = files["word/document.xml"]
    nsmap = iter_nsmap(original_doc)
    for prefix, uri in nsmap.items():
        if prefix:
            ET.register_namespace(prefix, uri)

    document = ET.fromstring(original_doc)
    body = document.find(".//w:body", {"w": nsmap["w"]})
    paragraphs = [child for child in list(body) if child.tag == qn(nsmap, "w:p")]
    rng = random.Random(args.seed)
    revision_id = 1
    current_time = start_time

    for index in sorted(revisions):
        p = paragraphs[index - 1]
        old_text = paragraph_text(p, nsmap)
        new_text = revisions[index]
        if not old_text.strip() or old_text == new_text:
            continue

        pieces = grouped_diffs(old_text, new_text)
        rpr = first_run_props(p, nsmap)
        ppr = p.find(qn(nsmap, "w:pPr"))
        for child in list(p):
            if child is not ppr:
                p.remove(child)

        for kind, text in pieces:
            if kind == "equal":
                append_plain_run(p, text, rpr, nsmap)
                continue

            current_time += timedelta(seconds=rng.randint(args.min_delay, args.max_delay))
            stamp = current_time.isoformat(timespec="seconds").replace("+00:00", "Z")
            append_revision(p, kind, text, rpr, nsmap, revision_id, args.author, stamp)
            revision_id += 1

    new_doc = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    new_doc = replace_root_opening(new_doc, root_opening_tag(original_doc))

    original_text = original_doc.decode("utf-8", errors="replace")
    current_root = new_doc.decode("utf-8", errors="replace")
    if "xmlns:a=" not in current_root.split(">", 1)[0] and "xmlns:a=" in original_text:
        xmlns_pairs = dict(re.findall(r'xmlns:([A-Za-z0-9]+)="([^"]+)"', original_text))
        match = re.search(r"(<w:document\s+)([^>]*)(>)", current_root)
        attrs = match.group(2)
        for prefix, uri in xmlns_pairs.items():
            token = f'xmlns:{prefix}="{uri}"'
            if token not in attrs:
                attrs += " " + token
        current_root = current_root[: match.start()] + match.group(1) + attrs + match.group(3) + current_root[match.end() :]
        new_doc = current_root.encode("utf-8")

    files["word/document.xml"] = new_doc

    tmp_path = docx_path.with_suffix(".tmp.docx")
    with ZipFile(tmp_path, "w", ZIP_DEFLATED) as zout:
        for name, payload in files.items():
            zout.writestr(name, payload)
    tmp_path.replace(docx_path)

    print(f"Applied tracked revisions to {docx_path}")
    print(f"Backup written to {backup_path}")


if __name__ == "__main__":
    main()
