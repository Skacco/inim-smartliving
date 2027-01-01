"""High-level read-only client for a SmartLiving panel."""
from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any

from .const import (
    NAME_LENGTH,
    ARM_ADDRESS,
    AREAS_STATUS_ADDRESS,
    COMMAND_RESULT_BAD_PIN,
    COMMAND_RESULT_OK,
    EXCLUDE_ADDRESS,
    RESET_MEMORY_ADDRESS,
    SCENARIO_ADDRESS,
    BANK_MAIN,
    BANK_NAMES,
    ALT_CONFIG_BASE,
    CONFIG_BASE,
    DEFAULT_PORT,
    DEFAULT_TIMEOUT,
    FIRMWARE_ADDRESS,
    FIRMWARE_LENGTH,
    SERIAL_ADDRESS,
    SERIAL_LENGTH,
    EVENT_LENGTH,
    EVENT_POINTER_ADDRESS,
    EVENT_POINTER_LENGTH,
    FIXED_OUTPUTS,
    NAME_POINTERS_ADDRESS,
    NAME_POINTERS_LENGTH,
    OUTPUT_ADDRESS,
    OUTPUT_NAMES_POINTER,
    NAME_LENGTH,
    TERMINAL_RECORD_SIZE,
    TERMINAL_TYPE_DOUBLE_ZONE,
    DOUBLE_ZONE_INDEX_FLAG,
    ZONES_ALARM_MEMORY_ADDRESS,
    ZONES_ALARM_MEMORY_LENGTH,
    ZONES_ENABLED_ADDRESS,
    ZONES_ENABLED_LENGTH,
    ZONES_STATUS_ADDRESS,
    ZONES_STATUS_LENGTH,
    Model,
    model_from_firmware,
)
from .models import Configuration, Event, LineSetting, Output, PanelInfo, Scenario, Status, Zone

# a zone whose position in the terminal table is not known (firmware 5.x)
NO_PHYSICAL_INDEX = -1
from .parsing import (
    is_output_type,
    active_scenarios,
    area_status_length,
    parse_area_status,
    parse_scenarios,
    parse_names,
    parse_panel_info,
    parse_serial,
    parse_terminal_table,
    parse_terminal_types,
    parse_zone_areas,
    parse_zone_status,
    event_address,
    output_state_layout,
    parse_event,
    parse_name_pointer,
    parse_output_states,
)
from .commands import (
    ArmMode,
    arm_payload,
    exclude_payload,
    output_payload,
    reset_memory_payload,
    scenario_payload,
)
from . import extras, programming
from .maps import MAPS, firmware_family
from .const import Model
from .protocol import Protocol, SmartLivingCommandError, SmartLivingError


class UnsupportedModelError(SmartLivingError):
    """The panel reported a model this library has no addresses for."""


class InvalidPinError(SmartLivingCommandError):
    """The panel refused the PIN for this command."""


class Client:
    """Reads and commands a SmartLiving panel through its SmartLAN board.

    Call ``read_configuration()`` once, then ``read_status()`` as often as
    needed. Commands (arm, disarm, exclude, scenarios, memory reset) take the
    user PIN and are never retried.
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        password: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        logger: logging.Logger | None = None,
        username: str | None = None,
        encrypted: bool = False,
    ) -> None:
        self._protocol = Protocol(host, port, password, timeout, logger, username=username, encrypted=encrypted)
        self._model: Model | None = None
        self._configuration: Configuration | None = None
        self._terminal_records = b""

    @property
    def model(self) -> Model | None:
        return self._model

    @property
    def configuration(self) -> Configuration | None:
        return self._configuration

    async def close(self) -> None:
        await self._protocol.close()

    async def read_panel_info(self) -> PanelInfo:
        raw = await self._protocol.read(BANK_MAIN, FIRMWARE_ADDRESS, FIRMWARE_LENGTH)
        info = parse_panel_info(raw)
        serial = parse_serial(await self._protocol.read(BANK_MAIN, SERIAL_ADDRESS, SERIAL_LENGTH))
        info = PanelInfo(firmware=info.firmware, model=info.model, raw=info.raw, serial=serial)
        model = model_from_firmware(info.raw)
        self._model = await self._adapt_layout(model, info.firmware) if model is not None else None
        return info

    async def _names(self, address: int, count: int) -> dict[int, str]:
        bank = getattr(self._model, "names_bank", BANK_NAMES)
        raw = await self._protocol.read(bank, address, count * NAME_LENGTH)
        return parse_names(raw, count)

    async def _config(self, offset: int, length: int) -> bytes:
        assert self._model is not None
        return await self._protocol.read(BANK_MAIN, self._model.config_base + offset, length)

    async def read_configuration(self) -> Configuration:
        """Model, names, zones (with their areas) and outputs."""
        info = await self.read_panel_info()
        model = self._model
        if model is None:
            raise UnsupportedModelError(f"unsupported panel {info.raw!r}")

        try:
            self._configuration = await self._read_tables(info, model)
        except SmartLivingError as err:
            if model.verified:
                raise
            # Addresses of a model not verified on a real panel, or of another
            # firmware: keep the areas (the live status addresses are the same
            # on every model) so the panel can still be studied.
            self._protocol._log.warning(
                "%s %s: configuration not readable at the known addresses (%s); "
                "areas only", model.name, info.firmware, err,
            )
            self._configuration = Configuration(
                info=info, area_names={}, scenario_names={}, zones={}, outputs={}, partial=True,
            )
        return self._configuration

    async def _adapt_layout(self, model: Model, firmware: str = "") -> Model:
        """The model as this panel's firmware lays its memory out: the tables
        of its firmware family (maps.MAPS), names where the pointers at
        0x4014 say, as SmartLeague.

        Through a SmartLAN/G the configuration starts at 0xFF0000 (10100
        6.07, 1050 5.11 and 6.09), through a SmartLAN/SI at 0x010000
        (1050 6.08)."""
        base = ALT_CONFIG_BASE if self._protocol.smartlan_g else CONFIG_BASE
        pointers = await self._protocol.read(BANK_MAIN, NAME_POINTERS_ADDRESS, NAME_POINTERS_LENGTH)
        family = firmware_family(firmware)
        tables = MAPS.get((model.name, family))
        if tables is None:
            self._protocol._log.warning("%s firmware %s: tables not known, names only", model.name, firmware)
            return replace(
                model, names_base_5x=base, events=False, extras=False, double_zones=False, verified=False,
                names_bank=BANK_NAMES)

        def names(address: int, default: int) -> int:
            pointer = parse_name_pointer(pointers, address - NAME_POINTERS_ADDRESS)
            return base + (pointer or default - model.config_base)

        first = base + parse_name_pointer(pointers, 0)
        real = family == "6.0" or (model.name, family) == ("SmartLiving 1050", "5.1")
        return replace(
            model, family=family, config_base=base, area_names=first,
            zone_names=names(0x4016, model.zone_names), scenario_names=names(0x4024, model.scenario_names),
            names_bank=tables["names_bank"], events=model.events and family == "6.0",
            verified=model.verified and real,
            **{k: tables[k] for k in (
                "zone_records", "zone_record_size", "terminal_records", "terminal_table",
                "scenario_records", "scenario_record_size")},
        )

    async def _read_tables_5x(self, info: PanelInfo, model: Model) -> Configuration:
        """Firmware 5.x: the 6.08 name tables at 0xFF0000 + pointer. Every
        zone with a name is listed (the terminal table is not known yet),
        without exclusion; scenarios still named "SCENARIO 0nn" are left out."""
        base = model.names_base_5x
        assert base is not None
        pointers = await self._protocol.read(BANK_MAIN, NAME_POINTERS_ADDRESS, NAME_POINTERS_LENGTH)
        first = parse_name_pointer(pointers, 0)
        # offsets of the tables from the area names, as on 6.08
        start = base + first
        area_names = await self._names(start, model.areas)
        zone_names = await self._names(start + model.zone_names - model.area_names, model.zones)
        scenario_names = await self._names(start + model.scenario_names - model.area_names, model.scenarios)
        scenarios = {
            sid: Scenario(sid, name, {})
            for sid, name in scenario_names.items()
            if name and not re.fullmatch(r"SCENARIO\s+\d+", name.strip(), re.IGNORECASE)
        }
        zones = {z: Zone(z, name, NO_PHYSICAL_INDEX) for z, name in zone_names.items() if name}
        output_pointer = parse_name_pointer(pointers, OUTPUT_NAMES_POINTER - NAME_POINTERS_ADDRESS)
        fixed_names = await self._names(base + output_pointer, FIXED_OUTPUTS)
        outputs = {}
        for j, default in enumerate(("Relè", "OC1", "OC2")):
            output_id = model.zones + 1 + j
            outputs[output_id] = Output(
                output_id, fixed_names.get(j + 1) or default, j, state_bit=model.zones + j, fixed=True,
            )
        return Configuration(
            info=info, area_names=area_names, scenario_names=scenario_names,
            zones=zones, outputs=outputs, scenarios=scenarios,
        )

    async def _read_tables(self, info: PanelInfo, model: Model) -> Configuration:
        if model.names_base_5x is not None:
            return await self._read_tables_5x(info, model)
        area_names = await self._names(model.area_names, model.areas)
        # with double zones the name table holds the second zones too (+zones)
        zone_names = await self._names(model.zone_names, model.zones * (2 if model.double_zones else 1))
        scenario_names = await self._names(model.scenario_names, model.scenarios)
        scenarios = parse_scenarios(
            await self._config(model.scenario_records, model.scenarios * model.scenario_record_size),
            model.scenario_record_size,
            scenario_names,
            model.areas,
        )

        table = parse_terminal_table(await self._config(model.terminal_table, model.physical_terminals))
        self._terminal_records = await self._config(model.terminal_records, model.zones * TERMINAL_RECORD_SIZE)
        types = parse_terminal_types(self._terminal_records, model.zones)
        zone_areas: dict[int, frozenset[int]] = {}
        if model.zone_records is not None:
            zone_areas = parse_zone_areas(
                await self._config(model.zone_records, 2 * model.zones * model.zone_record_size),
                2 * model.zones,
                model.areas,
                model.zone_record_size,
            )

        zones: dict[int, Zone] = {}
        outputs: dict[int, Output] = {}
        for terminal, physical_index in sorted(table.items()):
            if terminal > model.zones:
                continue
            name = zone_names.get(terminal, "")
            if is_output_type(types.get(terminal, 0)):
                # Physical index 0-2 is also the command index of a fixed
                # output: such a terminal output would be ambiguous.
                if physical_index >= FIXED_OUTPUTS:
                    outputs[terminal] = Output(terminal, name, physical_index, state_bit=terminal - 1)
            else:
                areas = zone_areas.get(terminal, frozenset())
                zones[terminal] = Zone(terminal, name, physical_index, areas)
                if model.double_zones and types.get(terminal) == TERMINAL_TYPE_DOUBLE_ZONE:
                    second = terminal + model.zones
                    zones[second] = Zone(
                        second, zone_names.get(second, ""), physical_index,
                        zone_areas.get(second, areas), double_of=terminal,
                    )

        pointers = await self._protocol.read(BANK_MAIN, NAME_POINTERS_ADDRESS, NAME_POINTERS_LENGTH)
        output_names_offset = parse_name_pointer(pointers, OUTPUT_NAMES_POINTER - NAME_POINTERS_ADDRESS)
        fixed_names: dict[int, str] = {}
        if output_names_offset:
            fixed_names = await self._names(model.config_base + output_names_offset, FIXED_OUTPUTS)
        for j, default in enumerate(("Relè", "OC1", "OC2")):
            output_id = model.zones + 1 + j
            outputs[output_id] = Output(
                output_id, fixed_names.get(j + 1) or default, j,
                state_bit=model.zones + j, fixed=True,
            )

        # an output number the panel does not have is no output (VerificaUscita)
        scenarios = {
            sid: sc if sc.output is None or sc.output in outputs else replace(sc, output=None)
            for sid, sc in scenarios.items()
        }
        return Configuration(
            info=info,
            area_names=area_names,
            scenario_names=scenario_names,
            zones=zones,
            outputs=outputs,
            scenarios=scenarios,
        )

    async def read_memory(self, bank: int, address: int, length: int) -> bytes:
        """Raw read, for troubleshooting (banks 0-4). Only reads. Types 2-0xFD
        (top byte of the address) are devices on the bus; type 1 is read as
        memory (configuration through a SmartLAN/SI)."""
        if 2 <= address >> 16 <= 0xFD:
            return await self._protocol.read_device(bank, address, length)
        return await self._protocol.read(bank, address, length)

    # ------------------------------------------------------------------
    # Timers, thermostats, radio devices, Nexus, supply (models with
    # `extras`; see extras.py). Read only.
    # ------------------------------------------------------------------
    def _layout(self) -> dict | None:
        """The addresses of this panel (maps.MAPS), or None."""
        model = self._model
        if model is None or model.names_base_5x is not None:
            return None
        return MAPS.get((model.name, model.family))

    def _extras_model(self) -> Model | None:
        return self._model if self._layout() is not None else None

    @property
    def supports_timers(self) -> bool:
        return self._layout() is not None

    @property
    def supports_thermostats(self) -> bool:
        layout = self._layout()
        return layout is not None and layout["thermostat"] is not None

    @property
    def supports_radio(self) -> bool:
        layout = self._layout()
        return layout is not None

    @property
    def supports_peripherals(self) -> bool:
        layout = self._layout()
        return layout is not None

    @property
    def supports_panel_status(self) -> bool:
        """Panel status ("Stato centrale"), battery and Nexus pages."""
        layout = self._layout()
        return layout is not None and self._model is not None and self._model.family == "6.0"

    async def _names_of(self, kind: str, fixed_offset: int, count: int) -> dict[int, str]:
        """Names of timers, keypads, ...: at the fixed offset (10100 6.x) or
        where the name pointer at 0x4014 + ... says."""
        model = self._model
        layout = self._layout()
        assert model is not None and layout is not None
        if (model.name, model.family) == ("SmartLiving 10100", "6.0"):
            return await self._names(model.config_base + fixed_offset, count)
        pointers = await self._protocol.read(
            BANK_MAIN, NAME_POINTERS_ADDRESS, extras.NAME_POINTERS_END - NAME_POINTERS_ADDRESS)
        pointer = parse_name_pointer(pointers, extras.NAME_POINTER[kind] - NAME_POINTERS_ADDRESS)
        return await self._names(model.config_base + pointer, count) if pointer else {}

    async def read_timers(self) -> dict[int, extras.Timer]:
        """{timer: Timer}; {} on models without known addresses."""
        layout = self._layout()
        if layout is None:
            return {}
        count, active_address, enabled_offset = layout["timers"]
        size = (count + 7) // 8
        names = await self._names_of("timer", extras.TIMER_NAMES_OFFSET, count)
        active = extras.bits(await self._protocol.read(BANK_MAIN, active_address, size))
        enabled = extras.bits(await self._config(enabled_offset, size))
        return {
            t: extras.Timer(t, names.get(t, ""), t in active, t in enabled)
            for t in range(1, count + 1)
        }

    async def set_timer_enabled(self, timer: int, enabled: bool) -> None:
        """Enable or disable a timer (1-based): its bit in the user timer
        mask ("eep_user_timer_enable", the one read_timers reads), written
        like the code enable mask next to it (SmartLeague's
        ScriviUserCodeEnabled: type 255 at the read address), read back."""
        layout = self._writable("timers")
        count, _, enabled_offset = layout["timers"]
        if not 1 <= timer <= count:
            raise ValueError(f"timer {timer} out of range")
        await self._set_mask_bit(enabled_offset, timer, enabled)

    async def _write_bytes(self, address: int, data: bytes) -> None:
        """Programming memory write as SmartLeague does it (type 255, at the
        read address), one byte at a time, each read back; bytes already
        holding the value are skipped."""
        current = await self._protocol.read(BANK_MAIN, address, len(data))
        for i, value in enumerate(data):
            if i < len(current) and current[i] == value:
                continue
            await self._protocol.write_eeprom(BANK_MAIN, address + i, bytes([value]))
            back = await self._protocol.read(BANK_MAIN, address + i, 1)
            if not back or back[0] != value:
                raise SmartLivingCommandError(
                    f"write {address + i:06x}: read back {back[0] if back else None}, expected {value}")

    async def _set_mask_bit(self, offset: int, index: int, on: bool) -> None:
        model = self._extras_model()
        assert model is not None
        address = model.config_base + offset + (index - 1) // 8
        bit = 1 << ((index - 1) % 8)
        current = (await self._protocol.read(BANK_MAIN, address, 1))[0]
        new = current | bit if on else current & ~bit
        if new != current:
            await self._write_bytes(address, bytes([new]))

    def _writable(self, feature: str) -> dict:
        layout = self._layout()
        model = self._model
        if layout is None or feature not in layout or model is None:
            raise SmartLivingCommandError(f"{feature} not supported on this panel")
        return layout

    @property
    def supports_codes(self) -> bool:
        layout = self._layout()
        return bool(layout and "codes" in layout)

    @property
    def supports_timer_programs(self) -> bool:
        layout = self._layout()
        return bool(layout and "timer_program" in layout)

    def _names_offset(self, kind: str) -> int:
        return {"code": extras.CODE_NAMES_OFFSET, "key": extras.KEY_NAMES_OFFSET}[kind]

    async def read_codes(self) -> dict[int, extras.Code]:
        """{code: Code}: name, enabled, areas, timer. PINs are not read."""
        layout = self._layout()
        model = self._model
        if not layout or "codes" not in layout or model is None:
            return {}
        count, size, offset, enable_offset = layout["codes"]
        names = await self._names_of("code", self._names_offset("code"), count)
        enabled = extras.bits(await self._config(enable_offset, (count + 7) // 8))
        raw = await self._config_chunks(offset, count * size)
        return {
            c: extras.parse_code(c, names.get(c, ""), raw[(c - 1) * size:c * size], c in enabled, model.areas)
            for c in range(1, count + 1) if len(raw) >= c * size
        }

    async def read_keys(self) -> dict[int, extras.Key]:
        """{key: Key}: name, enabled, programmed, areas, timer."""
        layout = self._layout()
        model = self._model
        if not layout or "keys" not in layout or model is None:
            return {}
        count, size, offset, enable_offset, programmed_offset = layout["keys"]
        names = await self._names_of("key", self._names_offset("key"), count)
        mask = (count + 7) // 8
        enabled = extras.bits(await self._config(enable_offset, mask))
        # up to 5.0 there is no mask of the programmed keys: the enabled ones
        programmed = enabled if programmed_offset is None else extras.bits(await self._config(programmed_offset, mask))
        raw = await self._config_chunks(offset, count * size)
        return {
            k: extras.parse_key(
                k, names.get(k, ""), raw[(k - 1) * size:k * size], k in enabled, k in programmed, model.areas)
            for k in range(1, count + 1) if len(raw) >= k * size
        }

    async def _program_names(self, count: int) -> dict[int, str]:
        """Names of the programmable events (6.0; not in the panel before)."""
        model = self._model
        if model is None or model.family != "6.0" or not count:
            return {}
        if model.name == "SmartLiving 10100":
            return await self._names(model.config_base + extras.PROGRAM_NAMES_OFFSET, count)
        raw = await self._protocol.read(BANK_MAIN, extras.PROGRAM_NAMES_POINTER, 2)
        pointer = parse_name_pointer(raw, 0)
        return await self._names(model.config_base + pointer, count) if pointer else {}

    @property
    def supports_programming(self) -> bool:
        layout = self._layout()
        return layout is not None and programming.layout_of(self._model.name, self._model.family) is not None

    async def read_programming(self) -> dict[str, Any]:
        """The panel's programming (see programming.py), read only and without
        PINs: {"areas", "zones", "scenarios", "outputs", "keypads", "readers",
        "phonebook", "codes", "keys", "programs", "sirens", "output_events",
        "phone_events"}; numbers are 1-based, as on the keypad."""
        if self._configuration is None:
            await self.read_configuration()
        config, model, layout = self._configuration, self._model, self._layout()
        assert config is not None and model is not None
        table = programming.layout_of(model.name, model.family)
        if layout is None or table is None:
            return {}
        family = model.family
        terminals, areas = table["terminals"], table["areas"]
        present = {
            kind: extras.bits(await self._config(*layout["present"][kind])) for kind in ("keypad", "reader", "siren")
            if kind in layout["present"]
        }
        codes_layout, keys_layout = layout["codes"], layout["keys"]
        names = programming.Names({
            "area": config.area_names, "scenario": config.scenario_names,
            "zone": {z.zone_id: z.name for z in config.zones.values()},
            "output": {o.output_id: o.name for o in config.outputs.values()},
            "code": await self._names_of("code", extras.CODE_NAMES_OFFSET, table["codes"]),
            "key": await self._names_of("key", extras.KEY_NAMES_OFFSET, table["keys"]),
            "keypad": await self._names_of("keypad", extras.KEYPAD_NAMES_OFFSET, table["keypads"]),
            "reader": await self._names_of("reader", extras.NAMES_OFFSET["reader"], table["readers"]),
            "phone": await self._names_of("phone", extras.PHONE_NAMES_OFFSET, table["phones"]),
            "timer": await self._names_of("timer", extras.TIMER_NAMES_OFFSET, table["timers"]),
            "program": await self._program_names(table["programs"]),
        }, terminals, programming.FUNCTIONS_5 if family >= "5.0" else programming.FUNCTIONS)
        events = programming.Events(table, family, names)
        result: dict[str, Any] = {}

        offset, size = table["area_records"]
        result["areas"] = programming.parse_areas(await self._config_chunks(offset, size * areas), size, areas, family)

        size = model.zone_record_size
        zones = await self._config_chunks(model.zone_records, 2 * terminals * size)
        records = await self._config_chunks(model.terminal_records, terminals * programming.TERMINAL_SIZE)
        result["zones"] = {}
        for zone in config.zones.values():
            first = (zone.double_of or zone.zone_id) - 1
            record = zones[(zone.zone_id - 1) * size:zone.zone_id * size]
            if len(record) == size:
                terminal = records[first * programming.TERMINAL_SIZE:(first + 1) * programming.TERMINAL_SIZE]
                item = result["zones"][zone.zone_id] = programming.parse_zone(record, terminal)
                if zone.double_of is None and (line := programming.parse_line(terminal)) is not None:
                    item["balance"], item["thresholds"] = programming.BALANCES[line[1]], list(line[0])

        fixed = await self._config(table["fixed_outputs"], 2 * FIXED_OUTPUTS)
        more = None
        if table["more_output_options"] is not None:
            more = await self._config_chunks(table["more_output_options"], terminals + FIXED_OUTPUTS)
        result["outputs"] = {}
        for output in config.outputs.values():
            index = output.output_id - 1
            if output.fixed:
                time, options = fixed[2 * (index - terminals)], fixed[2 * (index - terminals) + 1]
            else:
                time, options = records[index * programming.TERMINAL_SIZE + 9:index * programming.TERMINAL_SIZE + 11]
            result["outputs"][output.output_id] = programming.parse_output(
                time, options, more[index] if more else None)

        result["scenarios"] = {
            s.scenario_id: {"name": s.name, "modes": dict(s.modes), "output": s.output}
            for s in config.scenarios.values()
        }

        size = programming.KEYPAD_SIZE
        raw = await self._config_chunks(table["keypad_records"], size * table["keypads"])
        result["keypads"] = {}
        for keypad in sorted(present["keypad"]):
            record = raw[(keypad - 1) * size:keypad * size]
            if len(record) < size:
                continue
            keys = [
                f"F{k + 1}: {names.function(record[2 + 3 * k], record[3 + 3 * k])}"
                for k in range(programming.FUNCTION_KEYS) if record[2 + 3 * k] not in programming.NO_FUNCTION
            ]
            result["keypads"][keypad] = {
                "name": names.of("keypad", keypad, f"Tastiera {keypad}"),
                "areas": programming.mask_ids(int.from_bytes(record[:2], "little"), areas), "keys": keys,
                "options": programming.bits(record[38] & (0xFF if family >= "3.0" else 1), programming.KEYPAD_OPTIONS),
            }

        size = programming.READER_SIZE
        raw = await self._config_chunks(table["reader_records"], size * table["readers"])
        result["readers"] = [
            {
                "index": reader, "name": names.of("reader", reader, f"Lettore {reader}"),
                "areas": programming.mask_ids(int.from_bytes(record[:2], "little"), areas),
                "functions": {
                    led: names.function(record[2 + 2 * k], record[3 + 2 * k])
                    for k, led in enumerate(programming.READER_LEDS)
                },
            }
            for reader in sorted(present["reader"])
            if len(record := raw[(reader - 1) * size:reader * size]) == size
        ]

        offset, size = table["phone_records"]
        raw = await self._config_chunks(offset, size * table["phones"])
        result["phonebook"] = [
            programming.parse_phone(
                raw[(n - 1) * size:n * size], names.of("phone", n, f"Numero {n}"), n, areas, family)
            for n in range(1, table["phones"] + 1)
        ]

        result["codes"] = await self._programmed_codes(codes_layout, table, names, family)
        result["keys"] = await self._programmed_keys(keys_layout, table, names, family)

        # events: what each one switches on and who it calls
        offset, size = table["event_records"]
        raw = await self._config_chunks(offset, size * events.count)
        added = b""
        if table["added_outputs"] is not None:
            added = await self._config(table["added_outputs"], 24)
        codes_used = {c["index"] for c in result["codes"]}
        keys_used = {k["index"] for k in result["keys"]}
        in_use = {
            "zone": set(config.zones), "terminal": set(config.zones), "code": codes_used, "key": keys_used,
            "area": {z for zone in config.zones.values() for z in zone.areas}, "keypad": present["keypad"],
            "reader": present["reader"], "scenario": set(config.scenarios),
        }

        programs = []
        if table["equations"] is not None:
            size_eq = programming.EQUATION_SIZE
            block = await self._config_chunks(table["equations"], size_eq * table["programs"])
            for n in range(1, table["programs"] + 1):
                formula = programming.equation_text(block[(n - 1) * size_eq:n * size_eq], events)
                if formula:
                    name = names.of("program", n, "")
                    programs.append({"index": n, "formula": formula, **({"name": name} if name else {})})
        in_use["program"] = {p["index"] for p in programs}

        def used(kind: str | None, index: int) -> bool:
            return kind not in in_use or index + 1 in in_use[kind]

        by_output, by_phone = programming.parse_event_effects(raw, size, events, added, config.outputs, used)
        # an event can point to a number that is not programmed: nobody is called
        numbers = {p["index"] for p in result["phonebook"] if p["number"]}
        by_phone = {n: e for n, e in sorted(by_phone.items()) if n in numbers}
        result["output_events"] = dict(sorted(by_output.items()))
        result["phone_events"] = {n: programming.group_events(e) for n, e in by_phone.items()}
        for program in programs:
            title = f"Evento programmabile ({names.object('program', program['index'] - 1)})"
            for key, when in (("on", "attivazione"), ("off", "ripristino")):
                found = [names.output(o) for o, e in sorted(by_output.items()) if {"event": title, "when": when} in e]
                if found:
                    program[key] = found
            calls = [names.of("phone", n, f"Numero {n}") for n, e in sorted(by_phone.items()) if any(t == title for t, _ in e)]
            if calls:
                program["calls"] = calls
        result["programs"] = programs

        result["sirens"] = []
        if table["siren_records"] is not None and present.get("siren"):
            size = programming.SIREN_SIZE
            raw = await self._config_chunks(table["siren_records"], size * max(present["siren"]))
            siren_names = await self._names_of("siren", extras.NAMES_OFFSET["siren"], max(present["siren"]))
            siren_events = programming.Events(table, family, names, sirens=True)
            result["sirens"] = [
                {
                    "index": siren, "name": (siren_names.get(siren) or "").strip() or f"Sirena {siren}",
                    "events": programming.parse_siren(raw[(siren - 1) * size:siren * size], siren_events, used),
                }
                for siren in sorted(present["siren"])
            ]
        for number, scenario in result["scenarios"].items():
            title = f"Applicazione scenario ({names.scenario(number)})"
            own = [scenario["output"]] if scenario["output"] else []
            for key, when in (("on", "attivazione"), ("off", "ripristino")):
                ids = (own if key == "on" else []) + [
                    o for o, e in sorted(by_output.items()) if {"event": title, "when": when} in e]
                if ids:
                    scenario[key] = [names.output(o) for o in dict.fromkeys(ids)]
        return result

    async def _programmed_codes(self, layout, table, names, family: str) -> list[dict[str, Any]]:
        """The user codes with a name of their own (no PIN is in this table)."""
        count, size, offset, enable_offset = layout
        enabled = extras.bits(await self._config(enable_offset, (count + 7) // 8))
        raw = await self._config_chunks(offset, count * size)
        menus = programming.CODE_MENUS if family >= "3.0" else programming.CODE_MENUS_OLD
        options = programming.CODE_OPTIONS if family >= "5.1" else programming.CODE_OPTIONS_OLD
        result = []
        for code in range(1, count + 1):
            name = names.of("code", code, "")
            record = raw[(code - 1) * size:code * size]
            if programming.is_default_name(name) or len(record) < size:
                continue
            at = 4 + 2 * programming.FUNCTION_KEYS + 2 * programming.GENERIC_KEYS
            mask = int.from_bytes(record[at + 2:at + 2 + table["output_mask"]], "little")
            result.append({
                "index": code, "name": name, "enabled": code in enabled,
                "areas": programming.mask_ids(int.from_bytes(record[:2], "little"), table["areas"]),
                "menus": programming.bits(int.from_bytes(record[2:4], "little"), menus),
                "keys": [
                    f"F{k + 1}: {names.function(record[4 + 2 * k], record[5 + 2 * k])}"
                    for k in range(programming.FUNCTION_KEYS) if record[4 + 2 * k] not in programming.NO_FUNCTION
                ],
                "options": programming.bits(record[at], options), "timer": record[at + 1],
                "outputs": [
                    names.output(o) for o in sorted(self._configuration.outputs) if mask >> (o - 1) & 1
                ],
            })
        return result

    async def _programmed_keys(self, layout, table, names, family: str) -> list[dict[str, Any]]:
        count, size, offset, enable_offset, _ = layout
        enabled = extras.bits(await self._config(enable_offset, (count + 7) // 8))
        raw = await self._config_chunks(offset, count * size)
        functions = (size - 4) // 2          # 1 on 1.0 (6 bytes), 4 after (12)
        result = []
        for key in range(1, count + 1):
            name = names.of("key", key, "")
            record = raw[(key - 1) * size:key * size]
            if programming.is_default_name(name) or len(record) < size:
                continue
            result.append({
                "index": key, "name": name, "enabled": key in enabled,
                "areas": programming.mask_ids(int.from_bytes(record[:2], "little"), table["areas"]),
                "options": programming.bits(record[2 + 2 * functions], programming.KEY_OPTIONS),
                "timer": record[3 + 2 * functions],
                "functions": [
                    names.function(record[2 + 2 * k], record[3 + 2 * k])
                    for k in range(functions) if record[2 + 2 * k] not in programming.NO_FUNCTION
                ],
            })
        return result

    async def read_timer_programs(self) -> dict[int, extras.TimerProgram]:
        """{timer: TimerProgram}: two on/off slots per weekday, exceptions, areas."""
        layout = self._layout()
        model = self._model
        if not layout or "timer_program" not in layout or model is None:
            return {}
        count = layout["timers"][0]
        offset, size = layout["timer_program"]
        raw = await self._config_chunks(offset, count * size)
        return {
            t: extras.parse_timer_program(t, raw[(t - 1) * size:t * size], model.areas)
            for t in range(1, count + 1) if len(raw) >= t * size
        }

    async def set_timer_day(self, timer: int, weekday: int, slots: list[tuple[str | None, str | None]]) -> None:
        """Set a weekday (0 = Sunday ... 6 = Saturday) of a timer to up to two
        (on, off) slots, "HH:MM" or None. Written as ScriviTimer_600 does
        (type 255 at the read address), byte by byte, each read back."""
        layout = self._writable("timer_program")
        count = layout["timers"][0]
        offset, size = layout["timer_program"]
        if not 1 <= timer <= count:
            raise ValueError(f"timer {timer} out of range")
        if not 0 <= weekday < extras.TIMER_DAYS:
            raise ValueError(f"weekday {weekday} out of range")
        fmt = extras.TIMER_FORMATS[size]
        data = extras.timer_day_bytes(slots, fmt)
        assert self._model is not None
        address = self._model.config_base + offset + (timer - 1) * size + weekday * fmt.day_length
        await self._write_bytes(address, data)

    async def set_timer_exceptions(self, timer: int, items: list[extras.TimerException]) -> None:
        """Replace the 15 exceptions of a timer (empty ones 0xFF), byte by
        byte as set_timer_day; only the bytes that change are written."""
        layout = self._writable("timer_program")
        count = layout["timers"][0]
        offset, size = layout["timer_program"]
        if not 1 <= timer <= count:
            raise ValueError(f"timer {timer} out of range")
        fmt = extras.TIMER_FORMATS[size]
        data = extras.timer_exceptions_bytes(items, fmt.exceptions)
        assert self._model is not None
        address = (self._model.config_base + offset + (timer - 1) * size
                   + extras.TIMER_DAYS * fmt.day_length)
        await self._write_bytes(address, data)

    async def _config_chunks(self, offset: int, length: int) -> bytes:
        """A configuration read split in reads of at most 200 bytes."""
        data = bytearray()
        while len(data) < length:
            data += await self._config(offset + len(data), min(200, length - len(data)))
        return bytes(data)

    @property
    def line_settings(self) -> dict[int, LineSetting]:
        """{zone: LineSetting} of the wired terminals (the first zone of a
        double one), from the configuration already read."""
        config, model = self._configuration, self._model
        if config is None or model is None:
            return {}
        first_keypad = model.physical_terminals - extras.KEYPAD_TERMINALS * model.keypads
        result = {}
        for zone in config.zones.values():
            index = zone.physical_index
            if zone.double_of is not None or index < 0:
                continue
            at = (zone.zone_id - 1) * TERMINAL_RECORD_SIZE
            line = programming.parse_line(self._terminal_records[at:at + TERMINAL_RECORD_SIZE])
            if line is None:
                continue
            if index < extras.CENTRAL_TERMINALS:
                location = ("panel", 0, index + 1)
            elif index < first_keypad:
                device, slot = divmod(index - extras.CENTRAL_TERMINALS, extras.EXPANSION_TERMINALS)
                location = ("expansion", device + 1, slot + 1)
            else:
                device, slot = divmod(index - first_keypad, extras.KEYPAD_TERMINALS)
                location = ("keypad", device + 1, slot + 1)
            result[zone.zone_id] = LineSetting(*line, location)
        return result

    async def read_zone_values(self) -> dict[int, float]:
        """{zone: line resistance in kΩ} of the zones on the panel's own
        terminals, on expansions and on keypads (SmartLeague's
        LeggiValoreSoglia: units of 10 Ω, shown on the scale of the thresholds;
        100 = open line). Missing expansions and keypads are not read, as
        SmartLeague does."""
        config = self._configuration
        layout = self._layout()
        model = self._model
        if config is None or layout is None or model is None:
            return {}
        result: dict[int, float] = {}
        onboard = await self._protocol.read(
            BANK_MAIN, layout["zone_values"], 2 * extras.CENTRAL_TERMINALS)
        first_keypad = model.physical_terminals - extras.KEYPAD_TERMINALS * model.keypads
        missing = {}
        for kind in ("expansion", "keypad"):
            address, size = layout["missing"][kind]
            missing[kind] = extras.bits(await self._protocol.read(BANK_MAIN, address, size))
        pages: dict[tuple[str, int], bytes | None] = {}
        for zone_id, zone in config.zones.items():
            index = zone.physical_index
            if zone.double_of is not None or index < 0:
                continue
            if index < extras.CENTRAL_TERMINALS:
                result[zone_id] = extras.line_value(onboard[2 * index:2 * index + 2])
                continue
            if index < first_keypad:
                kind, address, per_device = "expansion", extras.EXPANSION_VALUES_ADDRESS, extras.EXPANSION_TERMINALS
                bank, slot = divmod(index - extras.CENTRAL_TERMINALS, per_device)
            else:
                kind, address, per_device = "keypad", extras.KEYPAD_VALUES_ADDRESS, extras.KEYPAD_TERMINALS
                bank, slot = divmod(index - first_keypad, per_device)
            if bank + 1 in missing[kind]:
                continue
            if (kind, bank) not in pages:
                try:
                    pages[kind, bank] = await self._protocol.read_device(bank, address, 2 * per_device)
                except (SmartLivingError, ValueError):
                    pages[kind, bank] = None
            page = pages[kind, bank]
            if page is not None and len(page) >= 2 * slot + 2:
                result[zone_id] = extras.line_value(page[2 * slot:2 * slot + 2])
        return result

    async def read_thermostats(self) -> dict[int, extras.Thermostat]:
        """{keypad: Thermostat} for the keypads with a thermostat."""
        model = self._extras_model()
        if model is None or not self.supports_thermostats:
            return {}
        keypads = [k for k in sorted(extras.bits(await self._config(*self._layout()["present"]["keypad"])))
                   if k <= extras.KEYPADS]
        if not keypads:
            return {}
        names = await self._names_of("keypad", extras.KEYPAD_NAMES_OFFSET, max(keypads))
        program_bank, program_offset = self._layout()["thermostat"]
        result: dict[int, extras.Thermostat] = {}
        for keypad in keypads:
            bank = keypad - 1
            flag = await self._protocol.read_device(bank, extras.THERMOSTAT_FLAG_ADDRESS, 1)
            if not flag or flag[0] == 0:
                continue
            temperature = extras.parse_temperature(
                await self._protocol.read_device(bank, extras.THERMOSTAT_TEMP_ADDRESS, 2))
            program = await self._protocol.read(
                program_bank,
                model.config_base + program_offset + bank * extras.THERMOSTAT_PROGRAM_SIZE,
                extras.THERMOSTAT_PROGRAM_SIZE,
            )
            result[keypad] = extras.Thermostat(
                keypad, names.get(keypad, f"Tastiera {keypad}"), temperature,
                extras.setpoint(program[2]) if len(program) > 2 else None,
                program[0] if program else 0,
                program[1] if len(program) > 1 else None,
                bytes(program),
            )
        return result

    @property
    def thermostat_write_verified(self) -> bool:
        """Thermostat writes checked on a real panel of this kind (10100 6.x);
        elsewhere they follow SmartLeague (same block, same 0xFD write) and
        every write is read back."""
        layout = self._layout()
        return bool(layout and (self._model.name, self._model.family) == ("SmartLiving 10100", "6.0"))

    async def set_thermostat_setpoint(self, keypad: int, temperature: float) -> None:
        """Set the manual setpoint of a keypad's thermostat (keypad 1-based)."""
        await self._write_thermostat(
            keypad, extras.THERMOSTAT_SETPOINT_INDEX, extras.setpoint_byte(temperature))

    async def set_thermostat_mode(self, keypad: int, mode: int) -> None:
        """Mode: 0 off, 1 manual, 2 daily, 3 weekly, 4 antifreeze."""
        if mode not in extras.THERMOSTAT_MODES:
            raise ValueError(f"thermostat mode {mode} unknown")
        await self._write_thermostat(keypad, extras.THERMOSTAT_MODE_INDEX, mode)

    async def set_thermostat_season(self, keypad: int, season: int) -> None:
        """Season: 0 winter, 1 summer."""
        if season not in extras.THERMOSTAT_SEASONS:
            raise ValueError(f"thermostat season {season} unknown")
        await self._write_thermostat(keypad, extras.THERMOSTAT_SEASON_INDEX, season)

    async def set_thermostat_daily(self, keypad: int, temperatures) -> None:
        """The daily program: 24 set points from 00:00."""
        await self._write_thermostat_points(
            keypad, [(extras.daily_index(h), t) for h, t in enumerate(_hours(temperatures))])

    async def set_thermostat_weekly_day(self, keypad: int, day: int, temperatures) -> None:
        """One day (0 = Monday) of the weekly program: 24 set points from 00:00."""
        await self._write_thermostat_points(
            keypad, [(extras.weekly_index(day, h), t) for h, t in enumerate(_hours(temperatures))])

    async def _write_thermostat_points(self, keypad: int, points) -> None:
        """Set points of a program, one byte at a time; only those that change."""
        model = self._extras_model()
        if model is None or not self.supports_thermostats:
            raise SmartLivingCommandError("thermostat writes not supported on this panel")
        program_bank, program_offset = self._layout()["thermostat"]
        base = model.config_base + program_offset + (keypad - 1) * extras.THERMOSTAT_PROGRAM_SIZE
        block = await self._protocol.read(program_bank, base, extras.THERMOSTAT_PROGRAM_SIZE)
        for index, temperature in points:
            value = extras.setpoint_byte(float(temperature))
            if index < len(block) and block[index] == value:
                continue
            await self._write_thermostat(keypad, index, value)

    async def _write_thermostat(self, keypad: int, index: int, value: int) -> None:
        """One byte of a keypad's thermostat block, as SmartLeague and the Inim
        Home app write it (configuration memory at its read address with 0xFD
        for 0xFF: seen in the app on a 10100 6.07, the same 253 in
        SmartLeague's ScriviPRGTermostato on 5.x and 6.x), then read back."""
        model = self._extras_model()
        layout = self._layout()
        if model is None or not self.supports_thermostats:
            raise SmartLivingCommandError("thermostat writes not supported on this panel")
        if not 1 <= keypad <= extras.KEYPADS:
            raise ValueError(f"keypad {keypad} out of range")
        program_bank, program_offset = layout["thermostat"]
        address = (model.config_base + program_offset
                   + (keypad - 1) * extras.THERMOSTAT_PROGRAM_SIZE + index)
        await self._protocol.write_memory(program_bank, address, bytes([value]))
        back = await self._protocol.read(program_bank, address, 1)
        if not back or back[0] != value:
            raise SmartLivingCommandError(
                f"thermostat write {program_bank:02x}:{address:06x}: read back "
                f"{back[0] if back else None}, expected {value}")

    async def read_radio(self) -> dict[int, extras.RadioStatus]:
        """{zone: RadioStatus} for the zones on radio receivers (expansions)."""
        if self._extras_model() is None or not self.supports_radio:
            return {}
        if self._configuration is None:
            await self.read_configuration()
        assert self._configuration is not None
        by_physical: dict[int, int] = {
            z.physical_index: z.zone_id for z in self._configuration.zones.values() if z.double_of is None
        }
        banks = sorted({
            (p - extras.CENTRAL_TERMINALS) // extras.EXPANSION_TERMINALS
            for p in by_physical if p >= extras.CENTRAL_TERMINALS
        })
        result: dict[int, extras.RadioStatus] = {}
        # only the radio expansions: a wired one does not answer these pages
        # (the panel closes the connection). The type comes from the
        # expansion's own page (SmartLeague's "Dettaglio periferiche"); an
        # expansion that does not answer it is left out.
        types: dict[int, int] = self.__dict__.setdefault("_expansion_types", {})
        for bank in banks:
            if bank > 0x0F:
                break
            if bank not in types:
                try:
                    raw = await self._protocol.read_device(bank, extras.DETAIL_ADDRESS["expansion"], extras.DETAIL_LENGTH)
                except SmartLivingError:
                    continue
                device_type = extras.parse_detail("expansion", raw)[0]
                if device_type is None:
                    continue
                types[bank] = device_type
            if types[bank] not in extras.RADIO_EXPANSION_TYPES:
                continue
            battery = await self._protocol.read_device(bank, extras.RADIO_BATTERY_ADDRESS, extras.EXPANSION_TERMINALS)
            for slot in range(min(len(battery), extras.EXPANSION_TERMINALS)):
                zone = by_physical.get(extras.CENTRAL_TERMINALS + bank * extras.EXPANSION_TERMINALS + slot)
                if zone is None or not 1 <= battery[slot] <= 100:
                    continue
                field = await self._protocol.read_device(bank, extras.RADIO_FIELD_ADDRESS + slot, 1)
                status = extras.parse_radio(field[0], battery[slot]) if field else None
                if status is not None:
                    result[zone] = status
        return result

    async def read_nexus(self) -> extras.Nexus | None:
        """The Nexus (GSM) module, or None."""
        if not self.supports_panel_status:
            return None
        try:
            raw = await self._protocol.read_device(BANK_MAIN, extras.NEXUS_ADDRESS, extras.NEXUS_LENGTH)
        except SmartLivingError:
            return None
        return extras.parse_nexus(raw)

    async def read_battery_voltage(self) -> float | None:
        if not self.supports_panel_status:
            return None
        return extras.parse_battery_voltage(
            await self._protocol.read(BANK_MAIN, extras.POWER_ADDRESS, extras.POWER_LENGTH))

    async def read_panel_status(self) -> extras.PanelStatus | None:
        """Faults and flags of SmartLeague's "Stato centrale", and the battery voltage."""
        if not self.supports_panel_status:
            return None
        return extras.parse_panel_status(
            await self._protocol.read(BANK_MAIN, extras.POWER_ADDRESS, extras.POWER_LENGTH))

    async def read_peripherals(self, details: bool = True) -> list[extras.Peripheral]:
        """Readers, keypads, expansions and sirens on the bus (SmartLeague's
        "Dettaglio periferiche"): present, missing, tampered and, with
        details, type, firmware and supply voltage."""
        model = self._extras_model()
        if model is None or not self.supports_peripherals:
            return []
        result: list[extras.Peripheral] = []
        layout = self._layout()
        for kind in extras.PERIPHERAL_KINDS:
            if kind not in layout["present"]:      # sirens on the bus: from 3.0
                continue
            offset, length = layout["present"][kind]
            present = sorted(i for i in extras.bits(await self._config(offset, length))
                             if i <= extras.MAX_COUNT[kind])
            if not present:
                continue
            missing = extras.bits(await self._protocol.read(BANK_MAIN, *layout["missing"][kind]))
            tampered = extras.bits(await self._protocol.read(BANK_MAIN, *layout["tampered"][kind]))
            names = await self._names_of(kind, extras.NAMES_OFFSET[kind], max(present))
            for index in present:
                device_type = firmware = voltage = None
                if details and kind in extras.DETAIL_ADDRESS and index not in missing:
                    try:
                        raw = await self._protocol.read_device(index - 1, extras.DETAIL_ADDRESS[kind], extras.DETAIL_LENGTH)
                    except (SmartLivingError, ValueError):   # ValueError: a device page the protocol cannot read
                        raw = b""
                    device_type, firmware, voltage = extras.parse_detail(kind, raw)
                result.append(extras.Peripheral(
                    kind = kind, index = index, name = names.get(index, ""),
                    missing = index in missing, tampered = index in tampered,
                    device_type = device_type, model = extras.DEVICE_TYPES.get(device_type) if device_type is not None else None,
                    firmware = firmware, voltage = voltage,
                ))
        return result

    async def read_status(self) -> Status:
        """Live state of areas and of the configured zones."""
        if self._configuration is None or self._model is None:
            await self.read_configuration()
        assert self._configuration is not None and self._model is not None
        model = self._model
        # Same lengths on every model (they cover 100 zones).
        areas_raw = await self._protocol.read(BANK_MAIN, AREAS_STATUS_ADDRESS, area_status_length(model.areas))
        # two bits per zone; with double zones the block goes on for the
        # second zones (SmartLeague reads 51 bytes on a 10100)
        states_length = max(ZONES_STATUS_LENGTH, 2 * 2 * model.zones // 8 + 1)
        states = await self._protocol.read(BANK_MAIN, ZONES_STATUS_ADDRESS, states_length)
        enabled = await self._protocol.read(BANK_MAIN, ZONES_ENABLED_ADDRESS, ZONES_ENABLED_LENGTH)
        _, output_length = output_state_layout(model.zones, FIXED_OUTPUTS)
        memory = await self._protocol.read(
            BANK_MAIN, ZONES_ALARM_MEMORY_ADDRESS, max(ZONES_ALARM_MEMORY_LENGTH, output_length),
        )
        areas = parse_area_status(areas_raw, model.areas)
        return Status(
            areas=areas,
            zones=parse_zone_status(states, enabled, memory, list(self._configuration.zones)),
            active_scenarios=active_scenarios(self._configuration.scenarios, areas),
            outputs=parse_output_states(
                memory, model.zones, FIXED_OUTPUTS,
                {o.output_id: o.state_bit for o in self._configuration.outputs.values()},
            ),
        )

    async def read_events(self, count: int = 30, skip: int = 0) -> list[Event]:
        """The newest `count` events, newest first, leaving out the `skip`
        newest ones. Fewer than `count`: the log ends there. Read on a real 1050 and
        10100 with firmware 6.x; elsewhere at SmartLeague's addresses
        (LeggiLogger): check the result with parsing.plausible_events."""
        if self._model is None:
            await self.read_panel_info()
        model = self._model
        layout = self._layout()
        if model is None or layout is None:
            return []
        base, capacity = layout["events"]
        if model.family == "6.0" and model.names_bank == BANK_NAMES:
            raw = await self._protocol.read(BANK_MAIN, EVENT_POINTER_ADDRESS, EVENT_POINTER_LENGTH)
            pointer, full = raw[0] | (raw[1] << 8), True
        else:
            # the next record to write, then whether the ring is full
            address, size = layout["event_head"]
            raw = await self._protocol.read(address >> 16, model.config_base + (address & 0xFFFF), 2 * size)
            pointer = int.from_bytes(raw[:size], "little")
            full = any(raw[size:2 * size])
            if pointer > capacity:
                return []
        events = []
        for back in range(skip, skip + count):
            if not full and back >= pointer:
                break
            address = event_address(pointer, back, base & 0xFFFF, EVENT_LENGTH, capacity)
            if address is None:
                break
            data = await self._protocol.read(base >> 16, model.config_base + address, EVENT_LENGTH)
            if not any(data):
                break
            events.append(parse_event(data, address, model.areas, model.family))
        return events

    async def _command(self, address: int, payload: bytes) -> None:
        result = await self._protocol.command(address, payload)
        if result == COMMAND_RESULT_BAD_PIN:
            raise InvalidPinError("PIN refused by the panel")
        if result != COMMAND_RESULT_OK:
            raise SmartLivingCommandError(f"command refused by the panel (result {result:#04x})")

    async def set_areas(self, pin: str, modes: dict[int, ArmMode]) -> None:
        """Arm or disarm areas, e.g. {1: ArmMode.AWAY, 2: ArmMode.DISARM}."""
        await self._command(ARM_ADDRESS, arm_payload(pin, modes))

    async def reset_alarm_memory(self, pin: str, areas: set[int]) -> None:
        await self._command(RESET_MEMORY_ADDRESS, reset_memory_payload(pin, areas))

    async def set_zone_excluded(self, pin: str, zone_id: int, excluded: bool) -> None:
        if self._configuration is None:
            await self.read_configuration()
        assert self._configuration is not None
        zone = self._configuration.zones.get(zone_id)
        if zone is None:
            raise ValueError(f"zone {zone_id} is not programmed")
        # the second zone of a double terminal: the same physical index with
        # 0x100 added (as the Inim Home app sends it on a 10100)
        # (the same command on every firmware, SmartLeague EseguiComando)
        if zone.physical_index == NO_PHYSICAL_INDEX:
            raise SmartLivingCommandError("zone exclusion is not supported on this firmware yet")
        index = zone.physical_index + (DOUBLE_ZONE_INDEX_FLAG if zone.double_of is not None else 0)
        await self._command(EXCLUDE_ADDRESS, exclude_payload(pin, index, excluded))

    async def activate_scenario(self, pin: str, scenario: int) -> None:
        """Scenario 1-30."""
        await self._command(SCENARIO_ADDRESS, scenario_payload(pin, scenario))

    async def set_output(self, pin: str, output_id: int, on: bool) -> None:
        if self._configuration is None:
            await self.read_configuration()
        assert self._configuration is not None
        output = self._configuration.outputs.get(output_id)
        if output is None:
            raise ValueError(f"output {output_id} is not programmed")
        await self._command(OUTPUT_ADDRESS, output_payload(pin, output.physical_index, on))


def _hours(temperatures) -> list:
    points = list(temperatures)
    if len(points) != 24:
        raise ValueError(f"24 set points needed, got {len(points)}")
    return points
