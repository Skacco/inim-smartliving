"""Read-only Python library for INIM SmartLiving panels (SmartLAN board, TCP 5004)."""
from .client import Client, UnsupportedModelError
from .const import MODELS, Model
from .models import (
    AreaState,
    AreaStatus,
    Configuration,
    Output,
    PanelInfo,
    Status,
    Zone,
    ZoneState,
    ZoneStatus,
)
from .protocol import (
    SmartLivingChecksumError,
    SmartLivingConnectionError,
    SmartLivingError,
)

__all__ = [
    "MODELS",
    "AreaState",
    "AreaStatus",
    "Client",
    "Configuration",
    "Model",
    "Output",
    "PanelInfo",
    "SmartLivingChecksumError",
    "SmartLivingConnectionError",
    "SmartLivingError",
    "Status",
    "UnsupportedModelError",
    "Zone",
    "ZoneState",
    "ZoneStatus",
]
