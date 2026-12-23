"""Python library for INIM SmartLiving panels (SmartLAN board, TCP 5004)."""
from .client import Client, InvalidPinError, UnsupportedModelError
from .commands import ArmMode
from .const import MODELS, Model
from .extras import Nexus, RadioStatus, Thermostat, Timer
from .models import (
    AreaState,
    AreaStatus,
    Configuration,
    Event,
    LineSetting,
    Output,
    PanelInfo,
    Scenario,
    Status,
    Zone,
    ZoneState,
    ZoneStatus,
)
from .protocol import (
    SmartLivingChecksumError,
    SmartLivingCommandError,
    SmartLivingConnectionError,
    SmartLivingError,
)

__all__ = [
    "MODELS",
    "Nexus",
    "RadioStatus",
    "Thermostat",
    "Timer",
    "ArmMode",
    "InvalidPinError",
    "SmartLivingCommandError",
    "AreaState",
    "AreaStatus",
    "Client",
    "Configuration",
    "Event",
    "LineSetting",
    "Model",
    "Output",
    "PanelInfo",
    "Scenario",
    "SmartLivingChecksumError",
    "SmartLivingConnectionError",
    "SmartLivingError",
    "Status",
    "UnsupportedModelError",
    "Zone",
    "ZoneState",
    "ZoneStatus",
]
