"""Pure-Python fallback parity engine for myelingc."""
from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping, Sequence
from typing import Any


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _as_float(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    return None


def _normalize_note_id(raw: str) -> str:
    s = raw.strip().lower()
    if "|" in s:
        s = s.split("|", 1)[0]
    if "#" in s:
        s = s.split("#", 1)[0]
    s = s.strip().removesuffix(".md")
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    return s.strip()


def _extract_links_from_text(content: str) -> list[str]:
    out: list[str] = []
    rest = content
    while True:
        start = rest.find("[[")
        if start == -1:
            break
        after = rest[start + 2 :]
        end = after.find("]]")
        if end == -1:
            break
        target = _normalize_note_id(after[:end])
        if target:
            out.append(target)
        rest = after[end + 2 :]

    md_rest = content
    while True:
        open_p = md_rest.find("](")
        if open_p == -1:
            break
        after = md_rest[open_p + 2 :]
        close_p = after.find(")")
        if close_p == -1:
            break
        raw_target = after[:close_p].strip()
        if not raw_target.startswith(("http://", "https://")):
            target = _normalize_note_id(raw_target)
            if target:
                out.append(target)
        md_rest = after[close_p + 1 :]
    return out


def ping() -> dict[str, Any]:
    return {
        "pong": True,
        "worker": "python-fallback",
        "forbid_unsafe": True,
    }


def mark_and_sweep_notes(
    notes: Sequence[Mapping[str, Any]],
    roots: Sequence[str] | None = None,
) -> dict[str, Any]:
    explicit_roots: set[str] = set()
    if roots:
        for r in roots:
            norm = _normalize_note_id(str(r))
            if norm:
                explicit_roots.add(norm)

    all_ids: set[str] = set()
    adj: dict[str, set[str]] = {}
    auto_roots: set[str] = set()

    for item in notes:
        raw_id = item.get("id")
        if not isinstance(raw_id, str):
            continue
        nid = _normalize_note_id(raw_id)
        if not nid:
            continue
        all_ids.add(nid)
        neighbors = adj.setdefault(nid, set())

        if item.get("is_root") is True:
            auto_roots.add(nid)
        tags = item.get("tags")
        if isinstance(tags, Sequence) and not isinstance(tags, (str, bytes)):
            for t in tags:
                if isinstance(t, str) and t.strip().lower() in {"goal", "#goal", "root", "#root"}:
                    auto_roots.add(nid)
        links = item.get("links")
        if isinstance(links, Sequence) and not isinstance(links, (str, bytes)):
            for l_item in links:
                if isinstance(l_item, str):
                    norm = _normalize_note_id(l_item)
                    if norm:
                        neighbors.add(norm)
        content = item.get("content")
        if isinstance(content, str):
            for target in _extract_links_from_text(content):
                neighbors.add(target)

    active_roots = explicit_roots if explicit_roots else auto_roots
    reachable: set[str] = set()
    queue: deque[str] = deque()
    for r in sorted(active_roots):
        if r in all_ids and r not in reachable:
            reachable.add(r)
            queue.append(r)

    while queue:
        cur = queue.popleft()
        for nxt in sorted(adj.get(cur, ())):
            if nxt in all_ids and nxt not in reachable:
                reachable.add(nxt)
                queue.append(nxt)

    reachable_ids = sorted(reachable)
    unreachable_ids = sorted(all_ids - reachable)
    total = len(all_ids)
    gc_ratio = (len(unreachable_ids) / total) if total > 0 else 0.0

    return {
        "root_count": len(active_roots),
        "total_notes": total,
        "reachable_count": len(reachable_ids),
        "unreachable_count": len(unreachable_ids),
        "gc_ratio": round(gc_ratio, 4),
        "reachable_ids": reachable_ids,
        "unreachable_ids": unreachable_ids,
        "backend": "python",
    }


def score_ebbinghaus_decay(
    records: Sequence[Mapping[str, Any]],
    *,
    now_ts: float | None = None,
) -> dict[str, Any]:
    scores: list[dict[str, Any]] = []
    sum_retention = 0.0
    at_risk_count = 0

    for item in records:
        raw_id = item.get("id")
        nid = raw_id if isinstance(raw_id, str) else "unnamed"
        ed = _as_float(item.get("elapsed_days"))
        mtime = _as_float(item.get("mtime_ts"))
        if ed is not None:
            elapsed_days = max(0.0, ed)
        elif now_ts is not None and mtime is not None:
            elapsed_days = max(0.0, (now_ts - mtime) / 86400.0)
        else:
            elapsed_days = 0.0

        review_count = max(0.0, _as_float(item.get("review_count")) or 0.0)
        link_degree = max(0.0, _as_float(item.get("link_degree")) or 0.0)
        base_s = max(0.5, _as_float(item.get("base_stability_days")) or 2.0)

        stability = max(0.5, base_s * (1.0 + 0.6 * review_count + 0.25 * link_degree))
        retention = _clamp(math.exp(-elapsed_days / stability), 0.0, 1.0)
        needs_review = retention < 0.5
        if needs_review:
            at_risk_count += 1
        sum_retention += retention

        scores.append({
            "id": nid,
            "elapsed_days": round(elapsed_days, 4),
            "stability_days": round(stability, 4),
            "retention": round(retention, 4),
            "needs_review": needs_review,
        })

    count = len(scores)
    mean_retention = (sum_retention / count) if count > 0 else 1.0
    return {
        "note_count": count,
        "at_risk_count": at_risk_count,
        "mean_retention": round(mean_retention, 4),
        "scores": scores,
        "backend": "python",
    }


def update_myelin_weights(
    edges: Sequence[Mapping[str, Any]],
    traversals: Sequence[Any],
    *,
    reinforce_delta: float = 0.25,
    decay_rate: float = 0.10,
    prune_threshold: float = 0.15,
) -> dict[str, Any]:
    r_delta = max(0.0, float(reinforce_delta))
    d_rate = _clamp(float(decay_rate), 0.0, 1.0)
    p_thresh = _clamp(float(prune_threshold), 0.0, 1.0)

    edge_map: dict[tuple[str, str], float] = {}
    for item in edges:
        src_raw = item.get("src")
        dst_raw = item.get("dst")
        src = _normalize_note_id(src_raw) if isinstance(src_raw, str) else ""
        dst = _normalize_note_id(dst_raw) if isinstance(dst_raw, str) else ""
        if not src or not dst:
            continue
        raw_w = _as_float(item.get("weight"))
        w = _clamp(raw_w if raw_w is not None else 0.5, 0.0, 1.0)
        edge_map[(src, dst)] = w

    traversed: set[tuple[str, str]] = set()
    for trav_item in traversals:
        if isinstance(trav_item, Mapping):
            s_raw = trav_item.get("src")
            d_raw = trav_item.get("dst")
            src = _normalize_note_id(s_raw) if isinstance(s_raw, str) else ""
            dst = _normalize_note_id(d_raw) if isinstance(d_raw, str) else ""
            if src and dst:
                traversed.add((src, dst))
        elif isinstance(trav_item, (list, tuple)) and len(trav_item) >= 2:
            s_raw = trav_item[0]
            d_raw = trav_item[1]
            src = _normalize_note_id(s_raw) if isinstance(s_raw, str) else ""
            dst = _normalize_note_id(d_raw) if isinstance(d_raw, str) else ""
            if src and dst:
                traversed.add((src, dst))

    active_edges: list[dict[str, Any]] = []
    pruned_edges: list[dict[str, Any]] = []
    sum_active = 0.0

    for (src, dst), old_w in sorted(edge_map.items()):
        if (src, dst) in traversed:
            new_w = _clamp(old_w + r_delta, 0.0, 1.0)
        else:
            new_w = _clamp(old_w * (1.0 - d_rate), 0.0, 1.0)
        entry = {"src": src, "dst": dst, "weight": round(new_w, 4)}
        if new_w < p_thresh:
            pruned_edges.append(entry)
        else:
            sum_active += new_w
            active_edges.append(entry)

    mean_weight = (sum_active / len(active_edges)) if active_edges else 0.0
    return {
        "total_edges_in": len(edge_map),
        "active_count": len(active_edges),
        "pruned_count": len(pruned_edges),
        "mean_weight": round(mean_weight, 4),
        "active_edges": active_edges,
        "pruned_edges": pruned_edges,
        "backend": "python",
    }


def check_active_recall_gate(
    prior_prompts: Sequence[Mapping[str, Any]],
    *,
    new_note_count: int = 1,
    min_pass_rate: float = 0.70,
) -> dict[str, Any]:
    n_new = max(0, int(new_note_count))
    min_rate = _clamp(float(min_pass_rate), 0.0, 1.0)

    prompt_count = 0
    passed_count = 0
    for item in prior_prompts:
        prompt_count += 1
        passed_val = item.get("passed")
        if isinstance(passed_val, bool):
            passed = passed_val
        else:
            exp_raw = item.get("expected")
            ans_raw = item.get("answer")
            exp = exp_raw.strip().lower() if isinstance(exp_raw, str) else ""
            ans = ans_raw.strip().lower() if isinstance(ans_raw, str) else ""
            passed = bool(exp) and exp == ans
        if passed:
            passed_count += 1

    pass_rate = 1.0 if prompt_count == 0 else (passed_count / prompt_count)
    gate_open = pass_rate >= min_rate
    allowed_ingest_count = n_new if gate_open else 0
    blocked_reason = (
        ""
        if gate_open
        else "Active recall pass_rate is below min_pass_rate; complete prior recall prompts before ingesting new notes."
    )

    return {
        "prompt_count": prompt_count,
        "passed_count": passed_count,
        "pass_rate": round(pass_rate, 4),
        "min_pass_rate": round(min_rate, 4),
        "gate_open": gate_open,
        "allowed_ingest_count": allowed_ingest_count,
        "blocked_reason": blocked_reason,
        "backend": "python",
    }
