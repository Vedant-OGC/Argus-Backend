"""
Argus Backend — MQTT Client
============================
Handles connection, subscriptions, incoming messages, and publishing
processed results to the dashboard topic.
"""

import json
import time
import random
import logging

import paho.mqtt.client as mqtt

from config import (
    MQTT_BROKER_HOST,
    MQTT_BROKER_PORT,
    MQTT_KEEPALIVE,
    TOPIC_NODES_DATA,
    TOPIC_GPS_DATA,
    TOPIC_DASHBOARD_DATA,
    SIMULATE_SPOOF,
)
from logic import process_data

logger = logging.getLogger("argus.mqtt")

# ── In‑memory stores ─────────────────────────────────────────────────
nodes: dict    = {}       # { "node_A": { ... }, ... }
gps_data: dict = {}       # latest GPS reading


# ══════════════════════════════════════════════════════════════════════
#  MQTT Callbacks
# ══════════════════════════════════════════════════════════════════════

def on_connect(client: mqtt.Client, userdata, flags, rc, properties=None):
    """Called when the broker acknowledges the connection."""
    if rc == 0:
        logger.info("✅ Connected to MQTT broker at %s:%s",
                     MQTT_BROKER_HOST, MQTT_BROKER_PORT)
        client.subscribe(TOPIC_NODES_DATA)
        client.subscribe(TOPIC_GPS_DATA)
        logger.info("📡 Subscribed to: %s, %s", TOPIC_NODES_DATA, TOPIC_GPS_DATA)
    else:
        logger.error("❌ Connection failed with code %s", rc)


def on_disconnect(client: mqtt.Client, userdata, rc, properties=None):
    """Log unexpected disconnections."""
    if rc != 0:
        logger.warning("🔌 Unexpected disconnect (rc=%s). Reconnecting…", rc)


def on_message(client: mqtt.Client, userdata, msg: mqtt.MQTTMessage):
    """
    Central dispatcher: routes incoming MQTT messages to the correct
    handler, optionally injects spoofed GPS data, runs the processing
    pipeline, and publishes results.
    """
    try:
        payload = json.loads(msg.payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.error("Malformed message on %s: %s", msg.topic, exc)
        return

    topic = msg.topic

    if topic == TOPIC_NODES_DATA:
        _handle_node_data(payload)
    elif topic == TOPIC_GPS_DATA:
        _handle_gps_data(payload)
    else:
        logger.debug("Ignored message on unknown topic: %s", topic)
        return

    # Run pipeline & publish
    result = process_data(gps_data, nodes)
    publish_dashboard_data(client, result)


# ══════════════════════════════════════════════════════════════════════
#  Message Handlers
# ══════════════════════════════════════════════════════════════════════

def _handle_node_data(payload: dict) -> None:
    """Store / update a node entry."""
    node_id = payload.get("id")
    if not node_id:
        logger.warning("Node message missing 'id' — skipped")
        return
    payload.setdefault("timestamp", time.time())
    nodes[node_id] = payload
    logger.debug("📥 Node [%s] → lat=%.4f lon=%.4f rssi=%s",
                 node_id, payload.get("lat", 0), payload.get("lon", 0),
                 payload.get("rssi"))


def _handle_gps_data(payload: dict) -> None:
    """Store the latest GPS reading. Inject anomalies if simulation is on."""
    global gps_data

    if SIMULATE_SPOOF:
        payload = _inject_spoof(payload)

    payload.setdefault("timestamp", time.time())
    gps_data.update(payload)
    logger.debug("📥 GPS → lat=%.4f lon=%.4f speed=%s",
                 payload.get("lat", 0), payload.get("lon", 0),
                 payload.get("speed", "?"))


# ══════════════════════════════════════════════════════════════════════
#  Spoof Simulation
# ══════════════════════════════════════════════════════════════════════

_spoof_counter = 0


def _inject_spoof(payload: dict) -> dict:
    """
    Every 5th GPS message, inject a random anomaly:
      • Random chance of a large position jump
      • Random chance of an absurdly high speed
    """
    global _spoof_counter
    _spoof_counter += 1

    if _spoof_counter % 5 != 0:
        return payload          # pass through unchanged

    anomaly = random.choice(["jump", "speed", "both"])
    spoofed = dict(payload)     # shallow copy

    if anomaly in ("jump", "both"):
        spoofed["lat"] += random.uniform(1.0, 5.0)
        spoofed["lon"] += random.uniform(1.0, 5.0)
        logger.info("🧪 SIMULATED jump → lat=%.4f lon=%.4f",
                     spoofed["lat"], spoofed["lon"])

    if anomaly in ("speed", "both"):
        spoofed["speed"] = random.uniform(300, 900)
        logger.info("🧪 SIMULATED speed spike → %.1f km/h", spoofed["speed"])

    return spoofed


# ══════════════════════════════════════════════════════════════════════
#  Publisher
# ══════════════════════════════════════════════════════════════════════

def publish_dashboard_data(client: mqtt.Client, data: dict) -> None:
    """Publish a processed result to the dashboard topic."""
    payload = json.dumps(data)
    result = client.publish(TOPIC_DASHBOARD_DATA, payload)
    if result.rc == mqtt.MQTT_ERR_SUCCESS:
        logger.info(
            "📤 Published → mode=%s trust=%.2f spoof=%.2f alert=%s nodes=%d",
            data.get("mode"), data.get("gps_trust", 0),
            data.get("spoof_score", 0), data.get("alert"),
            data.get("v2x_nodes_count", 0),
        )
    else:
        logger.error("Failed to publish dashboard data (rc=%s)", result.rc)


# ══════════════════════════════════════════════════════════════════════
#  Client Factory
# ══════════════════════════════════════════════════════════════════════

def create_mqtt_client() -> mqtt.Client:
    """Build, configure, and return an ``mqtt.Client`` instance."""
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="argus-backend",
        protocol=mqtt.MQTTv5,
    )
    client.on_connect    = on_connect
    client.on_disconnect = on_disconnect
    client.on_message    = on_message

    client.reconnect_delay_set(min_delay=1, max_delay=30)

    return client
