"""Thống kê chất lượng mạng (PDR theo gap seq trong từng boot_id) và thống kê RTT ping."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Node, Ping, Reading
from ..serializers import ping_dict
from ..timeutil import from_ms


def _r(val: Optional[float], nd: int = 2) -> Optional[float]:
    return None if val is None else round(float(val), nd)


def _percentile(sorted_vals: list[float], pct: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    pos = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 2)


def compute_network_stats(
    db: Session,
    from_ms_val: Optional[int] = None,
    to_ms_val: Optional[int] = None,
) -> dict[str, Any]:
    """Tính PDR theo từng node trong khoảng [from_ms, to_ms].

    Với mỗi (node_id, boot_id):
      - expected = max_seq - min_seq + 1
      - received = số gói nhận được (duy nhất theo UNIQUE(node_id, boot_id, seq))
      - gap_count = số khoảng đứt quãng seq (seq_i - seq_{i-1} > 1)
    """
    filters = []
    if from_ms_val is not None:
        filters.append(Reading.gw_rx_at >= from_ms(from_ms_val))
    if to_ms_val is not None:
        filters.append(Reading.gw_rx_at <= from_ms(to_ms_val))

    nodes_map: dict[int, Node] = {
        n.node_id: n
        for n in db.execute(select(Node).order_by(Node.node_id.asc())).scalars().all()
    }

    # 1. Tổng hợp trung bình retry, rssi, lqi, hops theo node_id
    agg_q = select(
        Reading.node_id,
        func.avg(Reading.retry),
        func.avg(Reading.rssi),
        func.avg(Reading.lqi),
        func.avg(Reading.hops),
    )
    if filters:
        agg_q = agg_q.where(*filters)
    agg_q = agg_q.group_by(Reading.node_id)

    agg_map: dict[int, tuple[Optional[float], Optional[float], Optional[float], Optional[float]]] = {}
    for nid, avg_retry, avg_rssi, avg_lqi, avg_hops in db.execute(agg_q).all():
        agg_map[int(nid)] = (avg_retry, avg_rssi, avg_lqi, avg_hops)

    # 2. Quét (node_id, boot_id, seq) đã sắp xếp để tính expected, received, gap_count chính xác
    seq_q = select(Reading.node_id, Reading.boot_id, Reading.seq)
    if filters:
        seq_q = seq_q.where(*filters)
    seq_q = seq_q.order_by(Reading.node_id.asc(), Reading.boot_id.asc(), Reading.seq.asc())

    # per_node[nid] = [expected, received, gap_count, boot_count]
    per_node: dict[int, list[int]] = {}
    cur_key: Optional[tuple[int, int]] = None
    min_seq = max_seq = prev_seq = 0
    boot_cnt_pkt = 0
    boot_gaps = 0

    def _flush_boot() -> None:
        if cur_key is None:
            return
        nid_k, _ = cur_key
        exp_b = int(max_seq - min_seq + 1)
        acc = per_node.setdefault(nid_k, [0, 0, 0, 0])
        acc[0] += exp_b
        acc[1] += boot_cnt_pkt
        acc[2] += boot_gaps
        acc[3] += 1

    for nid, bid, seq in db.execute(seq_q.execution_options(yield_per=2000)):
        key = (int(nid), int(bid))
        s = int(seq)
        if key != cur_key:
            _flush_boot()
            cur_key = key
            min_seq = max_seq = prev_seq = s
            boot_cnt_pkt = 1
            boot_gaps = 0
        else:
            if s > prev_seq + 1:
                boot_gaps += 1
            max_seq = s
            prev_seq = s
            boot_cnt_pkt += 1
    _flush_boot()

    all_nids = sorted(set(nodes_map.keys()) | set(per_node.keys()) | set(agg_map.keys()))
    items: list[dict[str, Any]] = []
    tot_exp = tot_rx = tot_gaps = 0

    for nid in all_nids:
        node = nodes_map.get(nid)
        exp, rx, gaps, boots = per_node.get(nid, [0, 0, 0, 0])
        lost = max(0, exp - rx)
        pdr = round(100.0 * rx / exp, 2) if exp > 0 else None
        avg_retry, avg_rssi, avg_lqi, avg_hops = agg_map.get(nid, (None, None, None, None))
        hops_val: Optional[int] = None
        if node is not None and node.hops is not None:
            hops_val = int(node.hops)
        elif avg_hops is not None:
            hops_val = int(round(float(avg_hops)))

        tot_exp += exp
        tot_rx += rx
        tot_gaps += gaps

        items.append(
            {
                "node_id": nid,
                "role": node.role if node else "leaf",
                "online": bool(node.online) if node else False,
                "parent_node_id": node.parent_node_id if node else None,
                "hops": hops_val,
                "avg_hops": _r(avg_hops, 2),
                "expected": exp,
                "received": rx,
                "lost": lost,
                "pdr_pct": pdr,
                "gap_count": gaps,
                "boot_count": boots,
                "avg_retry": _r(avg_retry, 2),
                "avg_rssi": _r(avg_rssi, 1),
                "avg_lqi": _r(avg_lqi, 1),
            }
        )

    tot_lost = max(0, tot_exp - tot_rx)
    overall_pdr = round(100.0 * tot_rx / tot_exp, 2) if tot_exp > 0 else None

    return {
        "from_ms": from_ms_val,
        "to_ms": to_ms_val,
        "summary": {
            "expected": tot_exp,
            "received": tot_rx,
            "lost": tot_lost,
            "pdr_pct": overall_pdr,
            "gap_count": tot_gaps,
        },
        "nodes": items,
    }


def compute_ping_stats(
    db: Session,
    node_id: Optional[int] = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Tính thống kê RTT ping (n, avg, p50, p95, max, loss_pct) kèm danh sách thô."""
    q = select(Ping)
    if node_id is not None:
        q = q.where(Ping.node_id == node_id)
    q = q.order_by(Ping.id.desc()).limit(limit)
    rows = db.execute(q).scalars().all()

    n = len(rows)
    rtts = sorted(float(p.rtt_ms) for p in rows if p.ok and p.rtt_ms is not None)
    ok_cnt = len(rtts)
    lost_cnt = n - ok_cnt
    loss_pct = round(100.0 * lost_cnt / n, 2) if n > 0 else None

    return {
        "node_id": node_id,
        "n": n,
        "ok_count": ok_cnt,
        "lost_count": lost_cnt,
        "min": round(rtts[0], 2) if rtts else None,
        "avg": round(sum(rtts) / ok_cnt, 2) if ok_cnt > 0 else None,
        "p50": _percentile(rtts, 50.0),
        "p95": _percentile(rtts, 95.0),
        "max": round(rtts[-1], 2) if rtts else None,
        "loss_pct": loss_pct,
        "items": [ping_dict(p) for p in rows],
    }
