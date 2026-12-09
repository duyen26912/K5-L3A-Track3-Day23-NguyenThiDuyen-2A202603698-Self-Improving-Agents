import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

EVENT_FIELDS = ("suite", "passed", "attempt", "failed_tags")

SYSTEM_MESSAGE = (
    "You improve the instructions of a Python bugfix agent. You receive summaries of its repeated "
    "failures on the dev split and its current configuration. Propose exactly one change as a single "
    "JSON object with the fields change_type (edit_prompt, add_skill or add_memory), target_file, "
    "content, target_cluster, hypothesis, predicted_delta_pp and predicted_token_change_pct. "
    "Base every instruction on the reported failures and keep the change small and general."
)


def _summarize_event(event) -> dict:
    """Chỉ giữ các trường tóm tắt được phép, bỏ mọi trường khác của evaluator."""
    if not isinstance(event, dict):
        return {}
    summary = {key: event[key] for key in EVENT_FIELDS if key in event}
    if "failed_tags" in summary:
        summary["failed_tags"] = list(summary["failed_tags"] or [])
    return summary


def _read_config(config_dir: Path) -> dict:
    """Ánh xạ đường dẫn tương đối của prompt, skill, memory sang nội dung snapshot."""
    config_dir = Path(config_dir)
    config: dict[str, str] = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = prompt.read_text(encoding="utf-8")
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                config[f"skills/{path.name}"] = path.read_text(encoding="utf-8")
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = memory.read_text(encoding="utf-8")
    return config


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    # Từ chối mọi cụm ngoài dev, kể cả cụm không được chọn làm card.
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split", "dev") != "dev":
            raise ValueError("Proposer chỉ nhận cụm thuộc split dev")
        for item in cluster.get("evidence") or []:
            if isinstance(item, dict) and item.get("split", "dev") != "dev":
                raise ValueError("Evidence của proposer chỉ được thuộc split dev")

    limit = max(0, min(3, int(max_cards)))
    cards = []
    for cluster in clusters[:limit]:
        events = [_summarize_event(item.get("event")) for item in cluster.get("evidence") or []
                  if isinstance(item, dict)]
        cards.append({
            "key": cluster["key"],
            "count": len(cluster.get("task_ids") or []),
            "events": events,
        })

    payload = {"split": "dev", "cards": cards, "config": _read_config(config_dir)}
    return [
        {"role": "system", "content": SYSTEM_MESSAGE},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError(f"Thư mục ứng viên đã tồn tại: {out_dir}")

    kind, target = proposal.change_type, proposal.target_file
    if kind == "edit_prompt" and target != "system_prompt.md":
        raise ValueError("edit_prompt chỉ được sửa system_prompt.md")
    if kind == "add_memory" and target != "memory.jsonl":
        raise ValueError("add_memory chỉ được sửa memory.jsonl")
    if kind == "add_skill" and not (target.startswith("skills/") and target.endswith(".md")
                                    and target.count("/") == 1 and ".." not in target):
        raise ValueError("add_skill cần đường dẫn skills/<tên>.md")
    if kind not in ("edit_prompt", "add_skill", "add_memory"):
        raise ValueError(f"change_type không hợp lệ: {kind}")

    base_target = base_dir / target
    before = base_target.read_text(encoding="utf-8") if base_target.is_file() else ""
    content = proposal.content

    if kind == "edit_prompt":
        after = content
    elif kind == "add_skill":
        if base_target.exists():
            raise ValueError(f"Skill đã tồn tại: {target}")
        after = content if content.endswith("\n") else content + "\n"
    else:  # add_memory
        addition = content.strip("\r\n")
        if not addition.strip():
            raise ValueError("Memory thêm vào rỗng")
        prefix = before if (not before or before.endswith("\n")) else before + "\n"
        after = prefix + addition + "\n"

    if after.replace("\r\n", "\n") == before.replace("\r\n", "\n") or not after.strip():
        raise ValueError("Đề xuất không tạo thay đổi nào")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir, symlinks=True)
    try:
        destination = out_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        with open(destination, "w", encoding="utf-8", newline="") as handle:
            handle.write(after)
        write_candidate_record(out_dir, proposal, before, after)
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
