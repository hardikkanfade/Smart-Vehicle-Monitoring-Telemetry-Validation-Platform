import random
from configs.logger import get_logger

logger = get_logger("fault_injector")

# Global fault configuration state
active_faults = {
    "packet_loss": False,
    "packet_loss_rate": 0.2,       # Probability of dropping a packet [0.0 - 1.0]
    "mqtt_disconnect": False,
    "corrupted_payload": False,
    "db_unavailability": False
}

def update_faults(config: dict):
    """
    Updates the active fault configuration.
    """
    global active_faults
    for k, v in config.items():
        if k in active_faults:
            active_faults[k] = v
            logger.info(f"FAULT INJECTOR: Config updated - {k} = {v}")

def should_drop_packet() -> bool:
    """
    Returns True if a packet should be dropped (packet loss simulation).
    """
    if active_faults["packet_loss"]:
        drop = random.random() < active_faults["packet_loss_rate"]
        if drop:
            logger.warning("FAULT INJECTED: Simulating packet loss (packet dropped).")
        return drop
    return False

def should_corrupt_payload() -> bool:
    """
    Returns True if the payload should be corrupted.
    """
    corrupt = active_faults["corrupted_payload"]
    if corrupt:
        logger.warning("FAULT INJECTED: Simulating corrupted payload.")
    return corrupt

def should_disconnect_mqtt() -> bool:
    """
    Returns True if the MQTT connection should be severed.
    """
    disconnect = active_faults["mqtt_disconnect"]
    if disconnect:
        logger.warning("FAULT INJECTED: Simulating MQTT broker disconnect.")
    return disconnect

def should_fail_db() -> bool:
    """
    Returns True if database operations should fail.
    """
    fail = active_faults["db_unavailability"]
    if fail:
        logger.warning("FAULT INJECTED: Simulating database unavailability.")
    return fail
