"""
Argus Backend — Configuration & Constants
==========================================
All tuneable thresholds, MQTT settings, and simulation flags live here.
"""

import os

# ─── MQTT Broker Settings ─────────────────────────────────────────────
MQTT_BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "localhost")
MQTT_BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", "1883"))
MQTT_KEEPALIVE   = 60

# ─── MQTT Topics ──────────────────────────────────────────────────────
TOPIC_NODES_DATA     = "nodes/data"
TOPIC_GPS_DATA       = "gps/data"
TOPIC_DASHBOARD_DATA = "dashboard/data"

# ─── GPS Spoof Detection Thresholds ──────────────────────────────────
MAX_PLAUSIBLE_SPEED_KMH  = 200      # km/h — anything above is suspicious
MAX_JUMP_DISTANCE_KM     = 1.0      # sudden jump > 1 km in one update
SPEED_WEIGHT             = 0.5      # weight of speed‑based suspicion
JUMP_WEIGHT              = 0.5      # weight of jump‑based suspicion

# ─── Mode Decision Thresholds ────────────────────────────────────────
GPS_TRUST_THRESHOLD      = 0.7      # above → use GPS
MIN_V2X_NODES            = 3        # minimum nodes required for V2X mode

# ─── Sensor Fusion Weights ───────────────────────────────────────────
FUSION_GPS_WEIGHT        = 0.6
FUSION_V2X_WEIGHT        = 0.4

# ─── Node Management ─────────────────────────────────────────────────
NODE_TIMEOUT_SECONDS     = 5        # remove nodes inactive for this long

# ─── Simulation ──────────────────────────────────────────────────────
SIMULATE_SPOOF           = True     # inject fake GPS anomalies

# ─── Logging ─────────────────────────────────────────────────────────
LOG_LEVEL                = "INFO"   # DEBUG | INFO | WARNING | ERROR
