import json
from dataclasses import dataclass


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _require_dev(row: dict, where: str) -> None:
    if not isinstance(row, dict) or row.get("split") != "dev":
        raise SplitError(f"{where}: cần split 'dev', nhận {row.get('split') if isinstance(row, dict) else row!r}")


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows: list[dict] = []
    with open(path, encoding="utf-8") as handle:  # tệp thiếu -> OSError
        for lineno, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            row = json.loads(line)  # JSON lỗi -> json.JSONDecodeError (là ValueError)
            if not isinstance(row, dict):
                raise ValueError(f"Dòng {lineno}: cần object JSON")
            _require_dev(row, f"Dòng {lineno}")
            rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")

    groups: dict[str, dict] = {}
    for index, row in enumerate(rows):
        _require_dev(row, f"Row {index}")
        if row.get("passed"):
            continue
        tags = row.get("failed_tags") or []
        if not tags:
            continue
        key = f"{row['family']}:{tags[0]}"
        group = groups.setdefault(key, {"task_ids": [], "evidence": [], "seen": set()})
        task_id = row["task_id"]
        if task_id not in group["seen"]:
            group["seen"].add(task_id)
            group["task_ids"].append(task_id)
        # Evidence: event test_result trượt, lấy nguyên văn từ trace (không bịa).
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("type") == "test_result" and event.get("passed") is False:
                group["evidence"].append({"task_id": task_id, "split": "dev", "event": dict(event)})

    clusters: list[Cluster] = []
    for key in sorted(groups):
        group = groups[key]
        task_ids = sorted(group["task_ids"])
        if len(task_ids) < min_size or len(group["evidence"]) < 2:
            continue
        evidence = sorted(group["evidence"],
                          key=lambda item: (item["task_id"], item["event"].get("suite", ""),
                                            item["event"].get("attempt", 0)))
        clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence))
    return clusters
