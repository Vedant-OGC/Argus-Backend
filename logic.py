"""
Argus Backend — Core Processing Logic
======================================
GPS trust scoring, mode decision, position estimation, and sensor fusion.
"""

import math
import time
import logging

from config import (
    MAX_PLAUSIBLE_SPEED_KMH,
    MAX_JUMP_DISTANCE_KM,
    SPEED_WEIGHT,
    JUMP_WEIGHT,
    GPS_TRUST_THRESHOLD,
    MIN_V2X_NODES,
    FUSION_GPS_WEIGHT,
    FUSION_V2X_WEIGHT,
    NODE_TIMEOUT_SECONDS,
)

logger = logging.getLogger("argus.logic")


# ══════════════════════════════════════════════════════════════════════
#  Utility helpers
# ══════════════════════════════════════════════════════════════════════

def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great‑circle distance in **km** between two points."""
    R = 6371.0  # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1))
         * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def rssi_to_distance_m(rssi: float, tx_power: float = -40.0, n: float = 2.5) -> float:
    """
    Rough distance estimate (metres) from RSSI using the log‑distance
    path‑loss model.  `tx_power` is the RSSI at 1 m, `n` is the
    path‑loss exponent.
    """
    return 10.0 ** ((tx_power - rssi) / (10.0 * n))


# ══════════════════════════════════════════════════════════════════════
#  GPS Spoof Detection
# ══════════════════════════════════════════════════════════════════════

_prev_gps: dict | None = None          # module‑level previous GPS reading


def calculate_gps_trust(gps_data: dict) -> dict:
    """
    Analyse the latest GPS reading against the previous one and return:

        {
            "gps_trust":   float 0‑1   (1 = fully trusted),
            "spoof_score": float 0‑1   (1 = certainly spoofed),
            "reasons":     [str, ...]
        }
    """
    global _prev_gps

    reasons: list[str] = []
    speed_suspicion = 0.0
    jump_suspicion  = 0.0

    # ── Speed check ───────────────────────────────────────────────────
    speed = gps_data.get("speed", 0)
    if speed > MAX_PLAUSIBLE_SPEED_KMH:
        speed_suspicion = min(1.0, speed / (MAX_PLAUSIBLE_SPEED_KMH * 2))
        reasons.append(
            f"Speed violation: {speed} km/h exceeds {MAX_PLAUSIBLE_SPEED_KMH} km/h"
        )

    # ── Jump check (needs a previous reading) ─────────────────────────
    if _prev_gps is not None:
        dist = haversine_km(
            _prev_gps["lat"], _prev_gps["lon"],
            gps_data["lat"],  gps_data["lon"],
        )
        if dist > MAX_JUMP_DISTANCE_KM:
            jump_suspicion = min(1.0, dist / (MAX_JUMP_DISTANCE_KM * 2))
            reasons.append(
                f"Sudden jump detected: {dist:.4f} km "
                f"(threshold {MAX_JUMP_DISTANCE_KM} km)"
            )

    # ── Aggregate ─────────────────────────────────────────────────────
    spoof_score = (SPEED_WEIGHT * speed_suspicion
                   + JUMP_WEIGHT * jump_suspicion)
    spoof_score = min(1.0, spoof_score)
    gps_trust   = round(1.0 - spoof_score, 4)
    spoof_score = round(spoof_score, 4)

    _prev_gps = {
        "lat": gps_data["lat"],
        "lon": gps_data["lon"],
        "timestamp": gps_data.get("timestamp", time.time()),
    }

    return {
        "gps_trust":   gps_trust,
        "spoof_score": spoof_score,
        "reasons":     reasons,
    }


# ══════════════════════════════════════════════════════════════════════
#  Mode Decision
# ══════════════════════════════════════════════════════════════════════

def decide_mode(gps_trust: float, nodes: dict) -> str:
    """
    Return the current navigation mode:
        "GPS"  – GPS data is trustworthy
        "V2X"  – enough cooperative nodes available
        "IMU"  – fallback (dead reckoning / last position)
    """
    if gps_trust > GPS_TRUST_THRESHOLD:
        return "GPS"
    if len(nodes) >= MIN_V2X_NODES:
        return "V2X"
    return "IMU"


# ══════════════════════════════════════════════════════════════════════
#  Position Estimation
# ══════════════════════════════════════════════════════════════════════

_last_known_position: dict | None = None   # fallback for IMU mode


def estimate_position(
    mode: str,
    gps_data: dict,
    nodes: dict,
    gps_trust: float,
) -> dict:
    """
    Compute a position dict ``{"lat": …, "lon": …}`` depending on mode.

    - **GPS**  → raw GPS coordinates
    - **V2X**  → RSSI‑weighted centroid of node positions
    - **IMU**  → last known position (simulated dead‑reckoning)
    """
    global _last_known_position

    if mode == "GPS":
        pos = {"lat": gps_data["lat"], "lon": gps_data["lon"]}

    elif mode == "V2X":
        pos = _v2x_position(nodes)
        # Optional sensor fusion: blend with GPS if partially trusted
        if gps_data and gps_trust > 0.0:
            pos = _fuse(pos, gps_data, gps_trust)

    else:  # IMU fallback
        if _last_known_position is not None:
            pos = dict(_last_known_position)
            logger.warning("IMU mode — reusing last known position")
        elif gps_data:
            pos = {"lat": gps_data["lat"], "lon": gps_data["lon"]}
            logger.warning("IMU mode — no history; using raw GPS as seed")
        else:
            pos = {"lat": 0.0, "lon": 0.0}
            logger.error("IMU mode — no position data available at all")

    _last_known_position = dict(pos)
    return pos


# ── V2X centroid (RSSI-weighted) ──────────────────────────────────────

def _v2x_position(nodes: dict) -> dict:
    """
    Weighted average of node positions.  Nodes with stronger RSSI
    (= closer) get higher weight.
    """
    if not nodes:
        return {"lat": 0.0, "lon": 0.0}

    total_weight = 0.0
    lat_sum = 0.0
    lon_sum = 0.0

    for node in nodes.values():
        # Convert RSSI to a positive weight (closer → bigger weight)
        distance = rssi_to_distance_m(node.get("rssi", -70))
        weight   = 1.0 / max(distance, 0.1)   # avoid division by zero
        lat_sum     += node["lat"] * weight
        lon_sum     += node["lon"] * weight
        total_weight += weight

    return {
        "lat": round(lat_sum / total_weight, 6),
        "lon": round(lon_sum / total_weight, 6),
    }


# ── Sensor Fusion helper ─────────────────────────────────────────────

def _fuse(v2x_pos: dict, gps_data: dict, gps_trust: float) -> dict:
    """
    Blend V2X and GPS positions.  The blend weights scale with trust:
    higher GPS trust → more GPS influence.
    """
    w_gps = FUSION_GPS_WEIGHT * gps_trust
    w_v2x = FUSION_V2X_WEIGHT + FUSION_GPS_WEIGHT * (1 - gps_trust)
    total = w_gps + w_v2x

    lat = (w_gps * gps_data["lat"] + w_v2x * v2x_pos["lat"]) / total
    lon = (w_gps * gps_data["lon"] + w_v2x * v2x_pos["lon"]) / total
    return {"lat": round(lat, 6), "lon": round(lon, 6)}


# ══════════════════════════════════════════════════════════════════════
#  Node Maintenance
# ══════════════════════════════════════════════════════════════════════

def prune_stale_nodes(nodes: dict) -> list[str]:
    """
    Remove nodes that haven't reported within ``NODE_TIMEOUT_SECONDS``.
    Returns a list of pruned node IDs.
    """
    now = time.time()
    stale = [
        nid for nid, data in nodes.items()
        if now - data.get("timestamp", 0) > NODE_TIMEOUT_SECONDS
    ]
    for nid in stale:
        del nodes[nid]
        logger.info("Pruned stale node: %s", nid)
    return stale


# ══════════════════════════════════════════════════════════════════════
#  Main Processing Pipeline
# ══════════════════════════════════════════════════════════════════════

def process_data(gps_data: dict, nodes: dict) -> dict:
    """
    Run the full pipeline and return a dashboard‑ready payload.
    """
    # 1. Prune stale nodes
    prune_stale_nodes(nodes)

    # 2. GPS trust
    if gps_data:
        trust_info = calculate_gps_trust(gps_data)
    else:
        trust_info = {"gps_trust": 0.0, "spoof_score": 1.0, "reasons": ["No GPS data"]}

    gps_trust   = trust_info["gps_trust"]
    spoof_score = trust_info["spoof_score"]
    reasons     = trust_info["reasons"]

    # 3. Mode
    mode = decide_mode(gps_trust, nodes)

    # 4. Position
    position = estimate_position(mode, gps_data, nodes, gps_trust)

    # 5. Alert string
    if spoof_score >= 0.8:
        alert = "GPS SPOOFED"
    elif spoof_score >= 0.4:
        alert = "GPS SUSPICIOUS"
    else:
        alert = "GPS OK"

    payload = {
        "mode":            mode,
        "gps_trust":       gps_trust,
        "spoof_score":     spoof_score,
        "position":        position,
        "alert":           alert,
        "v2x_nodes_count": len(nodes),
        "reasons":         reasons,
    }

    # ── Log mode changes ──────────────────────────────────────────────
    _log_mode_change(mode)
    if spoof_score >= 0.4:
        logger.warning("⚠️  SPOOF ALERT [score=%.2f]: %s", spoof_score, reasons)

    return payload


# small helper to track mode transitions
_last_mode: str | None = None


def _log_mode_change(mode: str) -> None:
    global _last_mode
    if mode != _last_mode:
        logger.info("🔄 Mode changed: %s → %s", _last_mode or "INIT", mode)
        _last_mode = mode
