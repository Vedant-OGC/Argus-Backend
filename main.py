#!/usr/bin/env python3
"""
Argus Backend — Entry Point
=============================
Real‑time GPS spoof detection & cooperative navigation system.

Starts the MQTT client, connects to the local Mosquitto broker, and
enters an infinite loop processing incoming data.

Usage:
    python main.py
"""

import sys
import logging

from config import MQTT_BROKER_HOST, MQTT_BROKER_PORT, MQTT_KEEPALIVE, LOG_LEVEL
from mqtt_client import create_mqtt_client

# ══════════════════════════════════════════════════════════════════════
#  Logging Setup
# ══════════════════════════════════════════════════════════════════════

def _setup_logging() -> None:
    """Configure root & module loggers with a clean, timestamped format."""
    fmt = "%(asctime)s │ %(levelname)-7s │ %(name)-14s │ %(message)s"
    datefmt = "%H:%M:%S"

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    root = logging.getLogger()
    root.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
    root.addHandler(handler)


# ══════════════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════════════

def main() -> None:
    _setup_logging()
    logger = logging.getLogger("argus.main")

    logger.info("=" * 60)
    logger.info("🛰️  ARGUS BACKEND — Starting up")
    logger.info("=" * 60)

    client = create_mqtt_client()

    try:
        logger.info("Connecting to broker %s:%s …", MQTT_BROKER_HOST, MQTT_BROKER_PORT)
        client.connect(MQTT_BROKER_HOST, MQTT_BROKER_PORT, MQTT_KEEPALIVE)
    except ConnectionRefusedError:
        logger.critical(
            "❌ Could not connect to MQTT broker at %s:%s. "
            "Make sure Mosquitto is running.",
            MQTT_BROKER_HOST, MQTT_BROKER_PORT,
        )
        sys.exit(1)
    except Exception as exc:
        logger.critical("❌ Unexpected connection error: %s", exc)
        sys.exit(1)

    logger.info("Entering event loop (Ctrl+C to stop) …")
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        logger.info("🛑 Shutting down gracefully …")
    finally:
        client.disconnect()
        logger.info("Disconnected. Goodbye. 👋")


if __name__ == "__main__":
    main()
