# inim-smartliving

Python library to read INIM SmartLiving alarm panels over the local network,
through the SmartLAN/SI or SmartLAN/G board (TCP port 5004). No cloud.

It backs the SmartLiving support of the
[Inim Prime](https://github.com/Skacco/inim-prime) Home Assistant integration.

## Read only

Every request the library sends is a read (first frame byte `0x00`), and the
request builder refuses anything else. On these panels a first byte of `0x01`
is a write: an unexpected write can lock the panel until it is powered off.
Commands (arm, disarm, bypass, scenarios) are not part of this version.

## Supported panels

| Model | Status |
|---|---|
| SmartLiving 1050 / 1050L | read on a real panel (firmware 6.08) |
| SmartLiving 10100 / 10100L | addresses from a firmware 6.09 dump, not yet tested here |
| SmartLiving 515, 505 | addresses from the installer memory map, not yet tested here |

The zone areas are read on the 1050 only.

## Usage

```python
import asyncio
from inim.smartliving import Client

async def main():
    client = Client("192.168.1.50")          # password="..." if the TCP password is enabled
    config = await client.read_configuration()
    print(config.info, config.area_names)
    for zone in config.zones.values():
        print(zone.zone_id, zone.name, sorted(zone.areas))
    status = await client.read_status()
    print(status.areas, status.zones)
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
