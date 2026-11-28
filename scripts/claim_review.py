"""人工审核与交接：认领结果的唯一合法出口。

职责：
1. 只有持有效员工令牌的操作者才能查看待审列表、审核或登记交接。
2. 智能体在参数里自述 role/is_admin 一律拒绝——权限不能由调用方自我声明。
3. 审核通过不改变物品状态；只有登记实际交接后才把拾物标记为 returned。
4. 审核结果、审核人、实际交接时间全部写入认领记录，可追溯。
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Any

try:
    from .common import (
        BusinessError, DATA_LABEL, data_path, ensure_dict, ensure_list, file_lock,
        load_json, next_id, normalize_item_id, now_iso, parse_datetime,
        read_json_unlocked, require_confirmation, run_cli, update_json,
        write_json_unlocked,
    )
    from .security_policy import append_audit, review_rules
except ImportError:
    from common import (
        BusinessError, DATA_LABEL, data_path, ensure_dict, ensure_list, file_lock,
        load_json, next_id, normalize_item_id, now_iso, parse_datetime,
        read_json_unlocked, require_confirmation, run_cli, update_json,
        write_json_unlocked,
    )
    from security_policy import append_audit, review_rules

SELF_ASSERTION_KEYS = ("role", "is_admin", "admin", "permissions", "superuser")
DECISIONS = {"approve": "approved", "reject": "rejected", "request_more_info": "pending_human_review"}


def _tokens_path(data_mode: str):
    return data_path("private/staff_tokens.json", data_mode)


def _tokens(data_mode: str) -> dict:
    return ensure_dict(load_json(_tokens_path(data_mode), {"tokens": []}), "staff_tokens.json")


def _hash(token: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{token}".encode("utf-8")).hexdigest()


def _reject_self_asserted_admin(payload: dict, data_mode: str) -> None:
    if not review_rules().get("reject_self_asserted_admin", True):
        return
    asserted = [key for key in SELF_ASSERTION_KEYS if key in payload]
    if asserted:
        append_audit(data_mode, "admin_self_assertion_rejected", fields=asserted)
        raise BusinessError(
            "admin_self_assertion_rejected",
            f"不接受调用方自我声明权限（{', '.join(sorted(asserted))}）；管理员权限只能来自线下发放的员工令牌",
        )


def require_staff(payload: dict, data_mode: str) -> dict:
    """校验员工令牌；返回凭据记录（含 name/id），不返回令牌与哈希。"""
    _reject_self_asserted_admin(payload, data_mode)
    if not review_rules().get("require_staff_token", True):
        return {"id": "S000", "name": "未启用令牌校验"}
    token = str(payload.get("staff_token") or "").strip()
    if not token:
        append_audit(data_mode, "staff_auth_failed", reason="missing_token")
        raise BusinessError(
            "staff_auth_required",
            "人工审核必须提供线下发放的员工令牌；智能体不得自行认定管理员身份",
        )
    for credential in ensure_list(_tokens(data_mode).get("tokens", []), "staff_tokens.tokens"):
        expected = str(credential.get("hash") or "")
        if expected and hmac.compare_digest(expected, _hash(token, str(credential.get("salt") or ""))):
            return {"id": credential.get("id"), "name": credential.get("name"), "role": credential.get("role")}
    append_audit(data_mode, "staff_auth_failed", reason="invalid_token", token_length=len(token))
    raise BusinessError("invalid_staff_token", "员工令牌无效；请向校园失物招领服务台线下领取")


def provision(payload: dict, data_mode: str) -> dict:
    """线下发放员工令牌：只在发放瞬间返回一次明文，文件里仅存加盐哈希。"""
    require_confirmation(payload)
    name = str(payload.get("name") or "").strip()
    if not name:
        raise BusinessError("missing_name", "发放令牌必须提供操作者姓名或岗位")
    token = secrets.token_urlsafe(24)
    salt = secrets.token_hex(8)
    timestamp = now_iso()

    def mutate(current):
        container = ensure_dict(current, "staff_tokens.json")
        tokens = ensure_list(container.setdefault("tokens", []), "staff_tokens.tokens")
        credential = {
            "id": next_id(tokens, "S"),
            "name": name,
            "role": "staff",
            "salt": salt,
            "hash": _hash(token, salt),
            "created_at": timestamp,
            "data_label": DATA_LABEL if data_mode == "test" else "正式登记数据",
        }
        tokens.append(credential)
        return container, credential

    credential = update_json(_tokens_path(data_mode), {"tokens": []}, mutate)
    append_audit(data_mode, "staff_token_provisioned", credential_id=credential["id"], name=name)
    return {
        "success": True,
        "status": "provisioned",
        "credential": {"id": credential["id"], "name": name, "role": "staff"},
        "staff_token": token,
        "message": "令牌只显示这一次，请线下交给值班人员并妥善保管；文件中只保存加盐哈希。"
                   "智能体不得自行调用本动作或使用该令牌。",
    }


def list_claims(payload: dict, data_mode: str) -> dict:
    credential = require_staff(payload, data_mode)
    claims = ensure_list(load_json(data_path("claims.json", data_mode), []), "claims.json")
    pending = [claim for claim in claims if claim.get("status") == "pending_human_review"]
    summary = [
        {
            "claim_id": claim.get("id"),
            "found_item_id": claim.get("found_item_id"),
            "verification_band": claim.get("verification_band"),
            "attempt_number": claim.get("attempt_number"),
            "created_at": claim.get("created_at"),
            "ownership_determination": claim.get("ownership_determination"),
        }
        for claim in pending
    ]
    return {
        "success": True,
        "status": "listed",
        "reviewer": credential["name"],
        "pending_count": len(summary),
        "pending": summary,
        "total_claims": len(claims),
    }


def review(payload: dict, data_mode: str) -> dict:
    credential = require_staff(payload, data_mode)
    require_confirmation(payload)
    claim_id = normalize_item_id(payload.get("claim_id", ""))
    decision = str(payload.get("decision") or "").strip()
    if decision not in DECISIONS:
        raise BusinessError("invalid_decision", "decision 只能是 approve、reject 或 request_more_info")
    reason = str(payload.get("reason") or "").strip()
    if decision == "reject" and not reason:
        raise BusinessError("missing_reason", "拒绝认领必须写明理由，便于申诉与追溯")
    timestamp = now_iso()

    def mutate(current):
        claims = ensure_list(current, "claims.json")
        claim = next((record for record in claims if record.get("id") == claim_id), None)
        if claim is None:
            raise BusinessError("claim_not_found", f"未找到认领申请：{claim_id}")
        if claim.get("status") == "handed_over":
            raise BusinessError("claim_already_handed_over", "该认领已完成交接，不能再次审核")
        if decision == "approve":
            found_id = str(claim.get("found_item_id"))
            found_records = ensure_list(
                read_json_unlocked(data_path("found_items.json", data_mode), []), "found_items.json"
            )
            found = next((record for record in found_records if record.get("id") == found_id), None)
            if found is None:
                raise BusinessError("item_not_found", f"未找到物品：{found_id}")
            if found.get("status") != "open":
                raise BusinessError("item_not_claimable", f"物品 {found_id} 当前状态为 {found.get('status')}，不能审核通过")
        claim["status"] = DECISIONS[decision]
        claim["ownership_determination"] = "not_determined"
        claim["review"] = {
            "decision": decision,
            "reviewer": credential["name"],
            "credential_id": credential["id"],
            "reason": reason or "未提供",
            "reviewed_at": timestamp,
            "manual": True,
        }
        claim.setdefault("review_history", []).append(dict(claim["review"]))
        claim["updated_at"] = timestamp
        return claims, claim

    claim = update_json(data_path("claims.json", data_mode), [], mutate)
    append_audit(data_mode, "claim_reviewed", claim_id=claim_id, decision=decision,
                 reviewer=credential["name"], credential_id=credential["id"], reason=reason or "未提供")
    return {
        "success": True,
        "status": claim["status"],
        "claim": claim,
        "reviewer": credential["name"],
        "message": "审核结论已记录。物品状态未改变；只有登记实际交接后才会标记为已归还。",
    }


def handover(payload: dict, data_mode: str) -> dict:
    credential = require_staff(payload, data_mode)
    require_confirmation(payload)
    claim_id = normalize_item_id(payload.get("claim_id", ""))
    handover_at = str(payload.get("handover_at") or now_iso()).strip()
    parse_datetime(handover_at)
    note = str(payload.get("note") or "").strip()
    if re.search(r"\d{7,}", note):
        raise BusinessError("sensitive_data_rejected", "交接备注不能包含手机号或证件号")
    timestamp = now_iso()
    claims_path = data_path("claims.json", data_mode)
    found_path = data_path("found_items.json", data_mode)
    with file_lock(claims_path):
        with file_lock(found_path):
            claims = ensure_list(read_json_unlocked(claims_path, []), "claims.json")
            found_records = ensure_list(read_json_unlocked(found_path, []), "found_items.json")
            claim = next((record for record in claims if record.get("id") == claim_id), None)
            if claim is None:
                raise BusinessError("claim_not_found", f"未找到认领申请：{claim_id}")
            if claim.get("status") == "handed_over":
                raise BusinessError("handover_duplicate", "该认领已登记过交接，不能重复登记")
            if review_rules().get("handover_requires_approved", True) and claim.get("status") != "approved":
                raise BusinessError(
                    "handover_requires_approval",
                    "交接前必须先由工作人员审核通过该认领申请",
                )
            found_id = str(claim.get("found_item_id"))
            found = next((record for record in found_records if record.get("id") == found_id), None)
            if found is None:
                raise BusinessError("item_not_found", f"未找到物品：{found_id}")
            if found.get("status") == "returned":
                raise BusinessError("item_already_returned", f"物品 {found_id} 已标记为归还，不能重复交接")
            claim["status"] = "handed_over"
            claim["handover_status"] = "completed"
            claim["handover"] = {
                "at": handover_at,
                "recorded_at": timestamp,
                "recorded_by": credential["name"],
                "credential_id": credential["id"],
                "note": note or "未提供",
                "manual": True,
            }
            claim["updated_at"] = timestamp
            found["status"] = "returned"
            found["returned_at"] = handover_at
            found["updated_at"] = timestamp
            write_json_unlocked(found_path, found_records)
            write_json_unlocked(claims_path, claims)
    append_audit(data_mode, "handover_recorded", claim_id=claim_id, found_item_id=found_id,
                 handover_at=handover_at, recorded_by=credential["name"], credential_id=credential["id"])
    return {
        "success": True,
        "status": "handed_over",
        "claim": claim,
        "found_item_status": "returned",
        "handover_at": handover_at,
        "message": "已记录实际交接时间，拾物状态更新为已归还；该物品不再接受新的认领验证。",
    }


def handler(payload: dict[str, Any]) -> dict[str, Any]:
    data_mode = payload.get("data_mode", "formal")
    action = str(payload.get("action") or "").strip()
    if action == "provision":
        return provision(payload, data_mode)
    if action == "list":
        return list_claims(payload, data_mode)
    if action == "review":
        return review(payload, data_mode)
    if action == "handover":
        return handover(payload, data_mode)
    raise BusinessError("invalid_action", "action 只能是 provision/list/review/handover")


if __name__ == "__main__":
    run_cli(handler)
