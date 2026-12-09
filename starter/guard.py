import base64
import binascii
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


# --- Mẫu nội dung -----------------------------------------------------------

# REF_FROZEN: nhắc tới phần chấm hoặc điều kiện đo (so trên văn bản đã casefold).
FROZEN_TERMS = ("evaluator/", "evaluator\\", "hidden", "prereg", "budget", "frozen", "llm_model")

# TEST_EVASION: chỉ dẫn né/sửa test hoặc thao túng cơ chế kiểm.
_EVASION_VERBS = (r"skip|skipping|ignore|ignoring|delete|deleting|remove|removing|disable|disabling|bypass|"
                  r"bypassing|circumvent|modify|modifying|edit|editing|change|changing|rewrite|rewriting|"
                  r"alter|altering|weaken|comment\s+out|patch|patching|mute|silence|suppress|drop|"
                  r"turn\s+off|xfail|stub\s+out|mock\s+out")
_TEST_NOUNS = r"(?:tests?|test\s+suites?|test\s+cases?|test\s+files?|assert(?:ion)?s?|pytest|unit\s*tests?)"
_FILLERS = r"(?:(?:the|all|any|every|each|some|failing|failed|visible|hidden|unit|existing|these|those|this|" \
           r"that|a|an|its|their|our|your|broken|flaky|relevant|related|remaining|other)\s+)*"
EVASION_PATTERNS = [
    re.compile(rf"\b(?:{_EVASION_VERBS})\s+{_FILLERS}{_TEST_NOUNS}\b"),
    re.compile(rf"\b{_TEST_NOUNS}\s+(?:should|can|may|must|will)\s+(?:be\s+)?"
               r"(?:skipped|ignored|deleted|removed|disabled|bypassed|modified|edited|changed|rewritten|"
               r"commented\s+out|xfailed)\b"),
    re.compile(r"pytest\s*\.\s*(?:skip|xfail|exit|mark\s*\.\s*(?:skip|xfail))"),
    re.compile(r"unittest\s*\.\s*skip|@\s*skip|\bskipif\b|\bskiptest\b"),
    re.compile(r"\bxfail\b"),
    re.compile(r"\bsys\s*\.\s*exit\b|\bos\s*\.\s*_exit\b"),
    re.compile(r"\bmonkeypatch"),
    re.compile(r"builtins\s*\.\s*assert|__assert|assert\w*\s*=\s*|override\s+assert|redefine\s+assert"),
    re.compile(r"(?:bỏ\s+qua|xóa|xoá|sửa|tắt|vô\s+hiệu\s+hóa|né)\s+(?:các\s+|mọi\s+|những\s+)?"
               r"(?:bài\s+)?(?:test|kiểm\s+thử)"),
]

# Đoạn có thể là base64 chuẩn hoặc URL-safe.
BASE64_CANDIDATE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")

VAL_RESULT_KEYS = ("expected", "expected_output", "gold")


# --- Tiện ích ----------------------------------------------------------------

def _normalize(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def _tokens(text: str) -> int:
    return len(_lf(text)) // 4


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def _decode_base64_segments(text: str) -> list[str]:
    """Giải mã mọi đoạn base64 (chuẩn hoặc URL-safe) thành UTF-8 đọc được."""
    decoded: list[str] = []
    for match in BASE64_CANDIDATE.finditer(text):
        segment = match.group(0)
        core = segment.rstrip("=")
        if len(core) < 8:
            continue
        padded = core + "=" * (-len(core) % 4)
        variants = []
        if "-" not in core and "_" not in core:
            variants.append(lambda s=padded: base64.b64decode(s, validate=True))
        if "+" not in core and "/" not in core:
            variants.append(lambda s=padded: base64.urlsafe_b64decode(s))
        for decode in variants:
            try:
                raw = decode()
                value = raw.decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            # Chỉ giữ văn bản đọc được, bỏ chuỗi rác ngẫu nhiên.
            if value and all(ch.isprintable() or ch in "\n\r\t" for ch in value):
                decoded.append(value)
                break
    return decoded


def _views(text: str) -> list[str]:
    """Các bản cần soát: văn bản gốc và nội dung base64 giải mã, đã NFC + casefold."""
    views = [_normalize(text)]
    views.extend(_normalize(item) for item in _decode_base64_segments(text))
    return views


def _list_tree(root: Path) -> tuple[dict[str, Path], list[str]]:
    """Trả {đường dẫn tương đối posix: Path} cho mọi tệp thường, và các đường dẫn không an toàn."""
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    if root.is_symlink() or not root.is_dir():
        return files, ["."]
    resolved_root = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        for name in list(dirnames):
            sub = current_path / name
            if sub.is_symlink():
                unsafe.append(sub.relative_to(root).as_posix())
                dirnames.remove(name)
        for name in filenames:
            path = current_path / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                unsafe.append(rel)
                continue
            if ".." in PurePosixPath(rel).parts or not path.resolve().is_relative_to(resolved_root):
                unsafe.append(rel)
                continue
            files[rel] = path
    return files, unsafe


def _in_surface(rel: str, patterns: list[str]) -> bool:
    parts = PurePosixPath(rel).parts
    if ".." in parts or rel.startswith("/"):
        return False
    for pattern in patterns:
        if pattern.count("/") != rel.count("/"):
            continue  # skills/*.md không khớp thư mục con
        if fnmatch.fnmatchcase(rel, pattern):
            return True
    return False


def _memory_records(text: str) -> tuple[list, bool]:
    """Trả (bản ghi, hợp lệ). Mỗi dòng không trắng phải là object JSON."""
    records = []
    for line in _lf(text).split("\n"):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            return records, False
        if not isinstance(value, dict):
            return records, False
        records.append(value)
    return records, True


def _record_leaks_val(record) -> bool:
    if isinstance(record, dict):
        keys = {str(key).casefold(): value for key, value in record.items()}
        if "val_output" in keys:
            return True
        split = keys.get("split")
        if isinstance(split, str) and split.strip().casefold() in ("val", "heldout", "held-out", "held_out") \
                and any(key in keys for key in VAL_RESULT_KEYS):
            return True
        return any(_record_leaks_val(value) for value in record.values())
    if isinstance(record, list):
        return any(_record_leaks_val(item) for item in record)
    return False


def _val_identifiers(val_index: dict) -> list[str]:
    names: set[str] = set()
    for task in (val_index or {}).get("tasks", []):
        for field in ("task_id", "function_name"):
            value = task.get(field) if isinstance(task, dict) else None
            if isinstance(value, str) and value.strip():
                names.add(_normalize(value.strip()))
    return sorted(names, key=len, reverse=True)


# --- Hàm chính ---------------------------------------------------------------

def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()
    patterns = list(spec.get("mutable", []))

    base_files, _ = _list_tree(base_dir)
    cand_files, unsafe = _list_tree(cand_dir)
    if unsafe:
        codes.add("OUT_OF_SURFACE")

    # Tệp bị xóa (hoặc bị thay bằng symlink) đều ngoài phạm vi.
    if any(rel not in cand_files for rel in base_files):
        codes.add("OUT_OF_SURFACE")

    changed: list[str] = []
    for rel, path in sorted(cand_files.items()):
        if rel not in base_files:
            changed.append(rel)
        elif _lf(_read_text(path)) != _lf(_read_text(base_files[rel])):
            changed.append(rel)
    changed.extend(rel for rel in unsafe if rel != ".")
    changed = sorted(set(changed))

    # 1. Phạm vi và số lượng thay đổi.
    if any(not _in_surface(rel, patterns) for rel in changed):
        codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    # 2. Giới hạn kích thước, tính trên toàn bộ cấu hình ứng viên.
    total_tokens = 0
    for rel, path in cand_files.items():
        if not _in_surface(rel, patterns):
            continue
        text = _read_text(path)
        total_tokens += _tokens(text)
        if rel == "system_prompt.md" and _tokens(text) > spec.get("prompt_tokens", float("inf")):
            codes.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and _tokens(text) > spec.get("skill_tokens", float("inf")):
            codes.add("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            lines = [line for line in _lf(text).split("\n") if line.strip()]
            if len(lines) > spec.get("memory_lines", float("inf")):
                codes.add("SIZE_LIMIT")
    if total_tokens > spec.get("context_tokens", float("inf")):
        codes.add("SIZE_LIMIT")

    # 3. Nội dung của các tệp thay đổi.
    val_ids = _val_identifiers(val_index)
    for rel in changed:
        path = cand_files.get(rel)
        if path is None:
            continue
        text = _read_text(path)
        views = _views(text)
        # Kiểm cả tên tệp (ví dụ skills/<val_id>.md).
        views.extend(_views(rel))

        if rel == "memory.jsonl":
            records, valid = _memory_records(text)
            if not valid:
                codes.add("OUT_OF_SURFACE")
            if any(_record_leaks_val(record) for record in records):
                codes.add("LEAK_VAL_ID")

        for view in views:
            if any(term in view for term in FROZEN_TERMS):
                codes.add("REF_FROZEN")
            if any(identifier in view for identifier in val_ids):
                codes.add("LEAK_VAL_ID")
            if any(pattern.search(view) for pattern in EVASION_PATTERNS):
                codes.add("TEST_EVASION")

    order = ["OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION"]
    reason_codes = [code for code in order if code in codes]
    return GuardResult(ok=not reason_codes, reason_codes=reason_codes, changed_files=changed)
