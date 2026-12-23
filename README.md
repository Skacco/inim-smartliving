# inim-smartliving

Python library to read and command INIM SmartLiving alarm panels over the local network,
through the SmartLAN/SI or SmartLAN/G board (TCP port 5004). No cloud.

It backs the SmartLiving support of the
[Inim Prime](https://github.com/Skacco/inim-prime) Home Assistant integration.

## Reads and commands

Reading the configuration and the status only sends read requests (first
frame byte `0x00`). Commands are writes (first byte `0x01`): the library only
builds the few documented ones (arm/disarm areas, zone exclusion, scenarios,
alarm memory reset), each with its fixed payload length, and never retries
them. An unexpected write can lock the panel until it is powered off.

## Supported panels

| Model | Status |
|---|---|
| SmartLiving 1050 / 1050L | read on real panels (firmware 6.08 and 5.11) |
| SmartLiving 10100 / 10100L | read on a real panel (firmware 6.07) |
| SmartLiving 515, 505 | from SmartLeague, not yet tested |

Firmware 1.0 to 5.1 on every model (505 from 2.1): addresses from SmartLeague
(`maps.py`), read on a real panel only on the 1050 5.11.

## Usage

```python
import asyncio
from inim.smartliving import ArmMode, Client

async def main():
    client = Client("192.168.1.50")          # password="..." if the TCP password is enabled
    config = await client.read_configuration()
    print(config.info, config.area_names)
    for zone in config.zones.values():
        print(zone.zone_id, zone.name, sorted(zone.areas))
    status = await client.read_status()
    print(status.areas, status.zones)
    await client.set_areas("123456", {1: ArmMode.AWAY})   # user PIN
    await client.close()

asyncio.run(main())
```

## Notes

- The SmartLAN board accepts one client at a time: while the library is
  connected, the installer software and apps that connect locally cannot.
- With the TCP password enabled on the board, pass it as `password`: it is
  sent right after connecting. With a wrong password the panel closes the
  connection.

## Credits

Protocol details from the work of
[Tiziano Zorzo](https://github.com/Tizianoz93/inim-smartliving-protocol),
[matteoraf](https://github.com/matteoraf/ha-inim_smartliving_alarm_panel) and
[EnrCol](https://github.com/EnrCol/ha-inim_smartliving_alarm_panel).

## License

GPLv3. Not affiliated with INIM Electronics.
