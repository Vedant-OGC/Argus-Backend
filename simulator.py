#!/usr/bin/env python3
"""
Argus Simulator
================
Publishes fake ESP32 node + GPS data to the local MQTT broker so
you can test the backend without real hardware.

Usage:
    python simulator.py
"""

import json
import time
import random
import logging

import paho.mqtt.client as mqtt

from config import (
    MQTT_BROKER_HOST,
    MQTT_BROKER_PORT,
    TOPIC_NODES_DATA,
    TOPIC_GPS_DATA,
    TOPIC_DASHBOARD_DATA,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("simulator")

# ── Base coordinates (Pune, India) ────────────────────────────────────
BASE_LAT = 18.5204
BASE_LON = 73.8567

# ── Node definitions ─────────────────────────────────────────────────
NODE_IDS = ["node_A", "node_B", "node_C", "node_D"]


def random_node_payload(node_id: str) -> dict:
    """Generate a realistic ESP32 node payload with small random drift."""
    return {
        "id":        node_id,
        "lat":       BASE_LAT + random.uniform(-0.001, 0.001),
        "lon":       BASE_LON + random.uniform(-0.001, 0.001),
        "rssi":      random.randint(-80, -30),
        "timestamp": int(time.time()),
    }


def random_gps_payload(spoof: bool = False) -> dict:
    """Generate a GPS payload. If ``spoof`` is True, inject large anomalies."""
    if spoof:
        return {
            "lat":       BASE_LAT + random.uniform(2.0, 5.0),
            "lon":       BASE_LON + random.uniform(2.0, 5.0),
            "speed":     random.uniform(400, 900),
            "direction": random.randint(0, 359),
            "timestamp": int(time.time()),
        }
    return {
        "lat":       BASE_LAT + random.uniform(-0.0005, 0.0005),
        "lon":       BASE_LON + random.uniform(-0.0005, 0.0005),
        "speed":     random.uniform(0, 60),
        "direction": random.randint(0, 359),
        "timestamp": int(time.time()),
    }


def on_dashboard_message(client, userdata, msg):
    """Pretty‑print dashboard results so you can watch the system work."""
    try:
        data = json.loads(msg.payload)
        logger.info(
            "📊 DASHBOARD │ mode=%-3s │ trust=%.2f │ spoof=%.2f │ "
            "alert=%-14s │ nodes=%d │ pos=(%.4f, %.4f)",
            data.get("mode"), data.get("gps_trust", 0),
            data.get("spoof_score", 0), data.get("alert"),
            data.get("v2x_nodes_count", 0),
            data.get("position", {}).get("lat", 0),
            data.get("position", {}).get("lon", 0),
        )
        if data.get("reasons"):
            for r in data["reasons"]:
                logger.info("   ⚠️  %s", r)
    except Exception as exc:
        logger.error("Dashboard parse error: %s", exc)


def main() -> None:
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="argus-simulator",
        protocol=mqtt.MQTTv5,
    )

    client.connect(MQTT_BROKER_HOST, MQTT_BROKER_PORT)
    client.subscribe(TOPIC_DASHBOARD_DATA)
    client.on_message = on_dashboard_message
    client.loop_start()

    logger.info("🚀 Simulator started — publishing fake data …")
    logger.info("   Press Ctrl+C to stop.\n")

    cycle = 0
    try:
        while True:
            cycle += 1

            # ── Publish node data (every 500 ms) ─────────────────────
            for nid in NODE_IDS:
                payload = random_node_payload(nid)
                client.publish(TOPIC_NODES_DATA, json.dumps(payload))
                logger.debug("→ Node %s published", nid)

            # ── Publish GPS data (every 1 s — i.e. every 2nd cycle) ──
            if cycle % 2 == 0:
                # Every 10th GPS reading is a spoof
                spoof = (cycle % 20 == 0)
                payload = random_gps_payload(spoof=spoof)
                tag = " [SPOOFED]" if spoof else ""
                client.publish(TOPIC_GPS_DATA, json.dumps(payload))
                logger.debug("→ GPS published%s", tag)

            time.sleep(0.5)

    except KeyboardInterrupt:
        logger.info("\n🛑 Simulator stopped.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
