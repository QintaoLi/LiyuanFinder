"""主动匹配：为指定新增物品检查历史记录并生成内部通知。"""
from __future__ import annotations

try:
    from .common import (
        DATA_LABEL, data_path, ensure_list, next_id, normalize_item_id, now_iso,
        require_confirmation, run_cli, update_json,
    )
    from .match_items import match_items
except ImportError:
    from common import (
        DATA_LABEL, data_path, ensure_list, next_id, normalize_item_id, now_iso,
        require_confirmation, run_cli, update_json,
    )
    from match_items import match_items


def auto_match(payload: dict) -> dict:
    data_mode = payload.get("data_mode", "formal")
    payload = {**payload, "item_id": normalize_item_id(payload.get("item_id"))}
    match_payload = {
        "data_mode": data_mode,
        "item_type": payload.get("item_type"),
        "item_id": payload.get("item_id"),
        "min_score": payload.get("min_score", 45),
        "top_n": payload.get("top_n", 5),
    }
    matches = match_items(match_payload)
    candidates = matches["candidates"]
    eligible_candidates = [candidate for candidate in candidates if candidate.get("information_sufficient") is True]
    insufficient_candidates = [candidate for candidate in candidates if candidate.get("information_sufficient") is not True]
    create_notifications = payload.get("create_notifications", True)
    if not eligible_candidates or not create_notifications:
        return {
            **matches,
            "notification_count": 0,
            "duplicate_count": 0,
            "notifications": [],
            "notification_eligible_count": len(eligible_candidates),
            "suppressed_insufficient_count": len(insufficient_candidates),
            "message": (
                "候选仍保留在匹配结果中，但证据不足，不生成主动通知。"
                if candidates and not eligible_candidates else matches.get("message", "")
            ),
        }
    require_confirmation(payload)
    source_id = str(payload["item_id"])

    def mutate(current):
        records = ensure_list(current, "notifications.json")
        existing_pairs = {entry.get("pair_key") for entry in records}
        created, duplicates = [], 0
        for candidate in eligible_candidates:
            target = candidate["item"]
            lost_id = source_id if payload.get("item_type") == "lost" else target["id"]
            found_id = source_id if payload.get("item_type") == "found" else target["id"]
            pair_key = f"{lost_id}:{found_id}"
            if pair_key in existing_pairs:
                duplicates += 1
                continue
            notification = {
                "id": next_id(records, "N"),
                "pair_key": pair_key,
                "lost_item_id": lost_id,
                "found_item_id": found_id,
                "match_score": candidate["score"],
                "status": "pending_human_review",
                "ownership_determination": "not_determined",
                "created_at": now_iso(),
                "data_label": DATA_LABEL if data_mode == "test" else "正式登记数据",
            }
            records.append(notification)
            existing_pairs.add(pair_key)
            created.append(notification)
        return records, {"created": created, "duplicates": duplicates}

    result = update_json(data_path("notifications.json", data_mode), [], mutate)
    return {
        **matches,
        "notification_count": len(result["created"]),
        "duplicate_count": result["duplicates"],
        "notifications": result["created"],
        "notification_eligible_count": len(eligible_candidates),
        "suppressed_insufficient_count": len(insufficient_candidates),
        "message": "已生成内部待核查通知；未自动发送站外消息，也未认定归属。",
    }


if __name__ == "__main__":
    run_cli(auto_match)
