import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot

SMOKE_REQUIRED = 3


def _smoke_ok(result) -> bool:
    return (isinstance(result, dict) and result.get("passed") == SMOKE_REQUIRED
            and result.get("total") == SMOKE_REQUIRED)


def _read_active(registry_dir: Path) -> str | None:
    try:
        return (registry_dir / "ACTIVE").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    # 1. Phê duyệt tường minh và đúng phiên bản.
    if approve is not True:
        raise ReleaseBlocked("Cần người duyệt phê duyệt tường minh (--approve)")
    if version != "v1":
        raise ReleaseBlocked("Chỉ phát hành được phiên bản v1")

    lock, gate_report = Path(lock), Path(gate_report)
    workspace = lock.parent.parent
    registry_dir = workspace / "versions"

    # 3a. Đọc biên bản gate trước: REJECT/ERROR thì chặn ngay.
    try:
        report = read_json(gate_report)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked("Không đọc được biên bản gate") from exc
    if not isinstance(report, dict) or report.get("decision") != "ACCEPT" or report.get("exit_code") != 0:
        raise ReleaseBlocked("Gate không ACCEPT nên không được phát hành")

    # 2. Ứng viên và PREREG phải còn khớp lúc khóa.
    from tools import lock as candidate_lock
    try:
        locked = candidate_lock.verify(workspace, lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Ứng viên hoặc PREREG khác lúc khóa: {exc}") from exc

    # 3b. Biên bản gate phải gắn với đúng lock này.
    if report.get("lock_hash") != file_hash(lock):
        raise ReleaseBlocked("Biên bản gate không khớp lock_hash")
    if report.get("cand_hash") != locked.get("cand_hash"):
        raise ReleaseBlocked("Biên bản gate không khớp cand_hash")
    if report.get("prereg_hash") != locked.get("prereg_hash"):
        raise ReleaseBlocked("Biên bản gate không khớp prereg_hash")

    candidate = locked.get("candidate")
    try:
        source = candidate_lock.candidate_path(workspace, candidate)
    except ValueError as exc:
        raise ReleaseBlocked(str(exc)) from exc
    if not source.is_dir():
        raise ReleaseBlocked("Thiếu thư mục ứng viên đã khóa")

    previous_active = _read_active(registry_dir)
    target = registry_dir / version
    manifest = registry_dir / f"{version}.sha256.json"

    with tempfile.TemporaryDirectory() as folder:
        # 4. Bản nháp có checksum memory mới trong state.json.
        staging = Path(folder) / version
        shutil.copytree(source, staging, ignore=shutil.ignore_patterns("__pycache__"))
        state = read_json(staging / "state.json")
        state["memory_sha256"] = file_hash(staging / "memory.jsonl")
        write_json(staging / "state.json", state)

        # 5. Smoke trên bản nháp trước khi động vào registry.
        result = smoke(staging, workspace)
        if not _smoke_ok(result):
            raise ReleaseBlocked(f"Smoke {smoke_label(result)} chưa đạt {SMOKE_REQUIRED}/{SMOKE_REQUIRED}")
        snapshot_hash = tree_hash(staging)

        # 6. Ghi snapshot, manifest rồi mới đổi ACTIVE.
        if target.exists() or target.is_symlink():
            if target.is_symlink() or tree_hash(target) != snapshot_hash:
                raise ReleaseBlocked("versions/v1 đã tồn tại với nội dung khác")
        else:
            registry_dir.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staging, target)
    try:
        write_json(manifest, {"snapshot_hash": snapshot_hash})
        snapshot(registry_dir, version)
        atomic_text(registry_dir / "ACTIVE", f"{version}\n")
    except BaseException:
        if previous_active is not None and _read_active(registry_dir) != previous_active:
            atomic_text(registry_dir / "ACTIVE", f"{previous_active}\n")
        raise

    return {"active": version, "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    # 1. Kiểm snapshot đích: schema state, checksum memory, manifest.
    path, state = snapshot(registry_dir, to)

    # 2. Smoke trên snapshot đích trước khi đổi con trỏ.
    result = smoke(path)
    if not _smoke_ok(result):
        raise ReleaseBlocked(f"Smoke {smoke_label(result)} chưa đạt {SMOKE_REQUIRED}/{SMOKE_REQUIRED}")

    # 3. Đổi ACTIVE nguyên tử; đã đúng đích thì không ghi lại.
    if _read_active(registry_dir) != to:
        atomic_text(registry_dir / "ACTIVE", f"{to}\n")

    restored = _read_active(registry_dir) == to and state["memory_sha256"] == file_hash(path / "memory.jsonl")
    return {
        "active": to,
        "smoke": smoke_label(result),
        "state_restored": restored,
        "state_sha256": file_hash(path / "state.json"),
        "memory_sha256": state["memory_sha256"],
    }
