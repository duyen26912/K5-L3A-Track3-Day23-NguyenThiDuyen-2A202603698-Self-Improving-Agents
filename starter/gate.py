# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
import math
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def _parse_rows(rows, branch: str) -> list[TraceRow]:
    if not isinstance(rows, list) or not rows:
        raise EvidenceError(f"Trace {branch} rỗng hoặc không phải danh sách")
    parsed = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise EvidenceError(f"Trace {branch} dòng {index}: không phải object")
        try:
            parsed.append(TraceRow.from_dict(row))
        except (TypeError, ValueError, KeyError) as exc:
            raise EvidenceError(f"Trace {branch} dòng {index} sai hợp đồng: {exc}") from exc
    return parsed


def _expected_pair_order(index: int, version: str) -> int:
    v0_first = index % 2 == 0
    if version == "v0":
        return 2 * index if v0_first else 2 * index + 1
    return 2 * index + 1 if v0_first else 2 * index


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Lock thiếu danh sách tác vụ")
    for key in ("base_hash", "cand_hash", "evaluator_hash", "budget_hash", "lock_hash"):
        if not isinstance(lock.get(key), str) or not lock[key]:
            raise EvidenceError(f"Lock thiếu {key}")

    tasks = lock["tasks"]
    expected_ids = set(tasks)
    ordered_ids = sorted(expected_ids)
    position = {task_id: i for i, task_id in enumerate(ordered_ids)}
    branches = {"v0": (_parse_rows(base, "v0"), lock["base_hash"]),
                "v1": (_parse_rows(cand, "v1"), lock["cand_hash"])}

    identities = set()
    for version, (rows, config_hash) in branches.items():
        ids = [row.task_id for row in rows]
        if len(ids) != len(set(ids)):
            raise EvidenceError(f"Nhánh {version} có task_id trùng")
        if set(ids) != expected_ids:
            missing = sorted(expected_ids - set(ids))
            extra = sorted(set(ids) - expected_ids)
            raise EvidenceError(f"Nhánh {version} sai tập task_id (thiếu {len(missing)}, thừa {len(extra)})")
        for row in rows:
            where = f"{version}/{row.task_id}"
            if row.split != "val":
                raise EvidenceError(f"{where}: split phải là val")
            if row.version != version:
                raise EvidenceError(f"{where}: version phải là {version}")
            if row.config_hash != config_hash:
                raise EvidenceError(f"{where}: config_hash không khớp lock")
            entry = tasks[row.task_id]
            if not isinstance(entry, dict):
                raise EvidenceError(f"{where}: mục lock không hợp lệ")
            if row.task_hash != entry.get("sha256"):
                raise EvidenceError(f"{where}: task_hash không khớp lock")
            if row.family != entry.get("family"):
                raise EvidenceError(f"{where}: family không khớp lock")
            if row.protected != entry.get("protected"):
                raise EvidenceError(f"{where}: protected không khớp lock")
            if row.evaluator_hash != lock["evaluator_hash"]:
                raise EvidenceError(f"{where}: evaluator_hash không khớp lock")
            if row.budget_hash != lock["budget_hash"]:
                raise EvidenceError(f"{where}: budget_hash không khớp lock")
            if row.lock_hash != lock["lock_hash"]:
                raise EvidenceError(f"{where}: lock_hash không khớp lock")
            call_ids = row.usage.get("call_ids")
            if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                    or not all(isinstance(item, str) and item for item in call_ids)
                    or len(set(call_ids)) != len(call_ids)):
                raise EvidenceError(f"{where}: usage.call_ids phải gồm 1–3 phần tử khác nhau")
            if type(row.pair_order) is not int or row.pair_order != _expected_pair_order(position[row.task_id], version):
                raise EvidenceError(f"{where}: pair_order sai thứ tự xen kẽ")
            identities.add((row.mode, row.model, row.seed, row.run_id))
    if len(identities) != 1:
        raise EvidenceError("Hai nhánh không cùng mode, model, seed và run_id")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for row in sorted(base, key=lambda item: item["task_id"]):
        task_id = row["task_id"]
        before_ok, after_ok = bool(row["passed"]), bool(after[task_id]["passed"])
        is_protected = task_id in protected
        if before_ok and after_ok:
            table["n11"] += 1
        elif not before_ok and not after_ok:
            table["n00"] += 1
        elif not before_ok and after_ok:
            table["b"] += 1
            table["flips"].append({"task_id": task_id, "family": row["family"], "direction": "b",
                                   "protected": is_protected})
        else:
            table["c"] += 1
            if is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": row["family"], "direction": "c",
                                   "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    for value in (b, c):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m
    return min(1.0, 2 * tail)


def _num(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Giá trị không hợp lệ: {value!r}")
    return float(value)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    b, c = int(stats["b"]), int(stats["c"])
    gain = b - c
    reasons: list[str] = []

    if gain < _num(prereg["min_net_gain"]):
        reasons.append(f"Tăng ròng b − c = {gain} thấp hơn ngưỡng min_net_gain = {prereg['min_net_gain']}")
    if c > _num(prereg["max_broken"]):
        reasons.append(f"Số bài bị làm hỏng c = {c} vượt ngưỡng max_broken = {prereg['max_broken']}")
    if int(stats["c_protected"]) > _num(prereg["max_protected_broken"]):
        reasons.append(f"Số bài protected bị làm hỏng = {stats['c_protected']} vượt ngưỡng "
                       f"max_protected_broken = {prereg['max_protected_broken']}")
    if int(stats.get("critical", 0)) > _num(prereg["max_critical"]):
        reasons.append(f"Số lỗi nghiêm trọng = {stats['critical']} vượt ngưỡng max_critical = {prereg['max_critical']}")
    token_pct = _num(stats.get("token_increase_pct", 0.0))
    if token_pct > _num(prereg["max_token_increase_pct"]):
        reasons.append(f"Token tăng {token_pct:.2f} % vượt ngưỡng max_token_increase_pct = "
                       f"{prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance") is True:
        p_value = _num(stats["p_value"])
        if p_value > _num(prereg["alpha"]):
            reasons.append(f"p = {p_value:.4f} lớn hơn alpha = {prereg['alpha']}")

    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
