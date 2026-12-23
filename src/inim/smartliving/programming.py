"""The panel's programming, read only: area times, zone types and options,
outputs, keypads, readers, phone book, codes, keys, events and programmable
events. Records as SmartLeague reads them (Centrale5.dll, Leggi*) and names
them (CreaRiepilogo*). PINs are not in these tables and are never read.

Texts are in Italian, as in SmartLeague."""
from __future__ import annotations

import re
from typing import Any, Final

from .programming_maps import EVENT_TYPES, PROGRAMMING

ZONE_TYPES: Final = (
    "Immediata", "Ritardata", "Ritardata visualizzabile", "Percorso", "24 Ore", "Tecnologica",
    "Inserimento", "Disinserimento", "Commutazione", "Inseguimento", "Ronda",
    "Uscita di emergenza no tel.", "Uscita di emergenza",
)
ZONE_OPTIONS: Final = ("Interna", "Autoescludibile", "Non escludibile", "Campanello", "Test")
ZONE_OPTIONS_1: Final = (
    "Autoesclusione senza reinclusione", "Blocca inserimento se aperta", "Tempo ingresso 2",
    "Ultima uscita", "Reinclusione al disinserimento", "Rapina", "Guasto",
)
# bits 0, 1 and 3 (normally closed, monostable, flashing) are fields of their own
OUTPUT_OPTIONS: Final = {2: "Buzzer", 4: "Non disattivare", 6: "Dimmer", 7: "Uso relè"}
PHONE_TYPES: Final = (
    "Nullo", "Vocale", "Ademco 10bps", "Ademco 14bps", "Franklin 20bps", "Radionics 40bps",
    "Scantronic 10bps", "Contact ID", "SIA", "Ademco express", "Cesa", "SIA-IP", "Cloud",
)
PHONE_SIA_IP: Final = 11
CODE_MENUS: Final = (
    "Gestione allarmi", "Inserimenti", "Funzioni vocali", "Attivazioni", "Visualizzazione",
    "Controllo uscite", "Data/ora", "Imposta tastiera", "Cambio PIN", "Numeri telefono",
    "Richiesta teleassistenza", "Richiesta straordinario", "Termostato", "Teleassistenza Nexus",
    "Codici", "Timer",
)
# firmware up to 2.1 has no "Numeri telefono" menu: the next ones come first
CODE_MENUS_OLD: Final = CODE_MENUS[:9] + ("Richiesta teleassistenza", "Richiesta straordinario")
KEY_OPTIONS: Final = {0: "Ronda", 1: "Servizio", 2: "Usa funzioni", 3: "Non disinserisce", 7: "Via radio"}
KEYPAD_OPTIONS: Final = (
    "Senza temperatura", "Muta tempo di uscita", "Muta tempo di ingresso", "Suono uscite",
    "Senza campanello", "LED spenti a riposo", "Senza supervisione", "Senza sabotaggio",
)
READER_LEDS: Final = ("Rosso", "Giallo", "Verde", "Blu")
FUNCTIONS: Final = (   # 1-based in the records
    "Esegui inserimenti", "Ferma allarmi", "Cancella telefonate", "Cancella memoria",
    "Attivazione uscita", "Disattivazione uscita", "Straordinario", "Richiedi assistenza",
    "Informazioni vocali", "Ascolto ambiente", "Chiamata citofono", "Menu inserimenti",
    "Menu gestione allarmi", "Menu funzioni vocali", "Menu attivazioni", "Menu visualizzazione",
    "Menu stato Nexus", "Menu imposta tastiera", "Menu attivazione zone", "Casella vocale",
    "Menu gestione uscite", "Abilitazione risponditore", "Abilitazione teleassistenza",
    "Abilitazione codici", "Abilitazione chiavi", "Abilitazione timer", "Attivazione auto-inserimenti",
    "Visualizzazione registro eventi", "Visualizzazione registro allarmi", "Visualizzazione registro guasti",
    "Visualizzazione registro inserimenti", "Visualizzazione stato impianto", "Visualizzazione stato zone",
    "Cambio codice PIN", "Ora/data", "Visualizzazione guasti", "Menu termostato", "Panico",
)
# from 5.0 on the 16th is the areas' status (InizializzaMacro)
FUNCTIONS_5: Final = FUNCTIONS[:15] + ("Stato aree",) + FUNCTIONS[16:]
# option bits of the user codes: 5.1 and 6.0, then the firmware before
CODE_OPTIONS: Final = {0: "Filtro su aree", 3: "Aiuto vocale", 4: "Accesso remoto", 5: "Ronda", 6: "Codice fisso", 7: "Utente primario"}
CODE_OPTIONS_OLD: Final = {0: "Utente primario", 1: "Filtro su aree", 4: "Aiuto vocale", 5: "Accesso remoto", 6: "Ronda", 7: "Codice fisso"}
EMERGENCY: Final = ("Emergenza incendio", "Emergenza sanitaria", "Emergenza pubblica sicurezza")
OPERATORS: Final = {2: "XOR", 3: "+", 4: ">", 5: "<", 6: ">=", 7: "<=", 8: "!=", 9: "==", 10: "AND", 11: "OR", 12: "NOT"}
FUNCTION_KEYS: Final = 12
GENERIC_KEYS: Final = 10
PHONE_DIGITS: Final = 20
KEYPAD_SIZE: Final = 39
READER_SIZE: Final = 10
TERMINAL_SIZE: Final = 12
EQUATION_SIZE: Final = 48
NO_FUNCTION: Final = (0, 0xFF)

_DEFAULT_NAME = re.compile(r"(CODICE|CHIAVE|NUMERO|TIMER|EV\.?\s*PROG\.?)\s*\d+", re.IGNORECASE)


# SmartLeague's "Bilanciamento", as in the terminal record
BALANCES: tuple[str, ...] = (
    "Normalmente aperto", "Normalmente chiuso", "Bilanciato", "Doppio bilanciamento",
    "Zona doppia", "Zona doppia con EOL", "Personalizzato",
)
SIREN_SIZE = 40


def event_name(family: str | None, code: int) -> str | None:
    """Name of a log event (low 7 bits of its code): the numbering changes
    with the firmware family (12 is the area disarming on 6.0, the memory
    reset before)."""
    types = EVENT_TYPES.get(family or "") or EVENT_TYPES["6.0"]
    index = code & 0x7F
    return types[index][0] if index < len(types) else None


def bits(value: int, labels) -> list[str]:
    pairs = labels.items() if isinstance(labels, dict) else enumerate(labels)
    return [name for bit, name in pairs if value >> bit & 1]


def seconds(value: int) -> int:
    """A time byte: seconds, minutes with the top bit."""
    return (value & 0x7F) * (60 if value & 0x80 else 1)


def time_text(value: int) -> str:
    return f"{value & 0x7F} {'min' if value & 0x80 else 's'}"


def mask_ids(value: int, count: int) -> list[int]:
    """1-based numbers of the bits set."""
    return [i + 1 for i in range(count) if value >> i & 1]


def parse_areas(raw: bytes, size: int, count: int, family: str) -> dict[int, dict[str, Any]]:
    result = {}
    # 1.x and 2.x: no second entry time, everything after it one byte earlier;
    # on 1.0 the option bits are one place higher and there is no queue reset
    second = size >= 7
    shift = 1 if family == "1.0" else 0
    for area in range(1, count + 1):
        rec = raw[(area - 1) * size:area * size]
        if len(rec) < size or rec == b"\xff" * size:
            continue
        options = rec[6 if second else 5]
        result[area] = {
            "exit": time_text(rec[0]), "entry": time_text(rec[1]), "entry2": time_text(rec[2]) if second else None,
            "warning": rec[3 if second else 2], "patrol": rec[5 if second else 4],
            "autoreset": bool(options >> (5 + shift) & 1), "partial_autoarm": bool(options >> (6 + shift) & 1),
            "cancel_queue": bool(options & 0x80) if not shift else False,
            "timer": options & 0x0F,
        }
    return result


def parse_zone(rec: bytes, terminal: bytes) -> dict[str, Any]:
    """One zone: 9 bytes, 8 up to 2.1 (without the second option byte)."""
    at = 5 if len(rec) >= 9 else 4
    options = bits(rec[3], ZONE_OPTIONS) + (bits(rec[4], ZONE_OPTIONS_1) if at == 5 else [])
    cycles, duration, sensitivity, pulses = rec[at:at + 4]
    detector = "Tapparella" if terminal[6:7] and terminal[6] & 0x80 else (
        "Inerziale" if terminal[6:7] and terminal[6] & 0x40 else "Generica")
    if detector == "Inerziale":
        # SmartLeague: inertial time in "durata", sensitivity in units
        sensitivity_ms, time = duration * 15, sensitivity & 0x7F
    else:
        sensitivity_ms = (duration & 0x7F) * (60000 if duration & 0x80 else 15)
        time = seconds(sensitivity)
    return {
        "type": ZONE_TYPES[rec[2]] if rec[2] < len(ZONE_TYPES) else f"Tipo {rec[2]}",
        "detector": detector, "inertial": detector == "Inerziale", "autoexclude": bool(rec[3] & 0x02),
        "options": options, "cycles": cycles, "sensitivity_ms": sensitivity_ms, "time": time, "pulses": pulses,
    }


def parse_output(time: int, options: int, more: int | None) -> dict[str, Any]:
    others = bits(options, OUTPUT_OPTIONS)
    if more is None:          # dimmers and relay use: 6.0 only, as the second option byte
        others = [o for o in others if o in ("Buzzer", "Non disattivare")]
    elif more & 1:
        others.append("Domotica")
    return {
        "time": seconds(time), "monostable": bool(options & 0x02), "normally_closed": bool(options & 0x01),
        "flashing": bool(options & 0x08), "options": others,
    }


def parse_phone(rec: bytes, name: str, index: int, areas: int, family: str) -> dict[str, Any]:
    number = rec[:PHONE_DIGITS].split(b"\xff")[0].replace(b"\x00", b" ").decode("latin-1").strip()
    kind = rec[PHONE_DIGITS]
    if kind == PHONE_SIA_IP and number.isdigit() and len(number) >= 12:
        number = ".".join(str(int(number[i:i + 3])) for i in (0, 3, 6, 9)) + (f":{number[13:]}" if number[13:] else "")
    result = {
        "index": index, "name": name, "number": number,
        "type": PHONE_TYPES[kind] if kind < len(PHONE_TYPES) else f"Tipo {kind}",
        "code": "".join(f"{d:X}" for d in rec[PHONE_DIGITS + 2:PHONE_DIGITS + (6 if family < "3.0" else 8)]),
    }
    at = {31: PHONE_DIGITS + 9, 32: PHONE_DIGITS + 10}.get(len(rec))
    if at is not None:
        result["areas"] = mask_ids(int.from_bytes(rec[at:at + 2], "little"), areas)
    return result


def parse_line(record: bytes) -> tuple[tuple[float, ...], int, int] | None:
    """(thresholds in kΩ, balance, detector) of a terminal record; None when
    the terminal has no balancing (not used)."""
    thresholds = tuple(b / 10 for b in record[:5])
    if len(record) < TERMINAL_SIZE or not all(0 < a < b for a, b in zip(thresholds, thresholds[1:])):
        return None
    if record[5] >= len(BALANCES):
        return None
    return thresholds, record[5], record[6] & 0xC0


def parse_siren(record: bytes, events: "Events", used) -> dict[str, list[str]]:
    """A siren's events: 5 for the green LED, 5 for the red one, 5 that
    switch it off (2 bytes each, top bit = inverted, 0x7FFF = none). Events of
    objects the panel does not use are left out, as SmartLeague does."""
    result: dict[str, list[str]] = {}
    for title, first in (("LED verde", 0), ("LED rosso", 5), ("Spegnimento", 10)):
        result[title] = lines = []
        for k in range(first, first + 5):
            value = int.from_bytes(record[2 * k:2 * k + 2], "little")
            found = events.find(value & 0x7FFF)
            if value & 0x7FFF == 0x7FFF or found is None or not used(found[1], found[2]):
                continue
            lines.append(events.text(value & 0x7FFF) + (" (invertito)" if value & 0x8000 else ""))
    return result


class Names:
    """Names of the panel's objects, for functions and events (ids 1-based)."""

    def __init__(self, tables: dict[str, dict[int, str]], terminals: int, functions=FUNCTIONS) -> None:
        self.tables = tables
        self.terminals = terminals
        self.functions = functions

    def of(self, kind: str, index: int, default: str) -> str:
        name = (self.tables.get(kind) or {}).get(index, "").strip()
        return default if not name or (kind == "program" and _DEFAULT_NAME.fullmatch(name)) else name

    def output(self, index: int) -> str:
        return self.of("output", index, f"Uscita {index}")

    def scenario(self, index: int) -> str:
        return self.of("scenario", index, f"Scenario {index}")

    def function(self, kind: int, parameter: int) -> str:
        """What a key does: function (1-based) and its scenario or output (0-based)."""
        if kind in NO_FUNCTION or kind > len(self.functions):
            return "—"
        text = self.functions[kind - 1]
        if kind == 1:
            text += f": {self.scenario(parameter + 1)}"
        elif kind in (5, 6):
            text += f": {self.output(parameter + 1)}"
        return text

    def object(self, kind: str, index: int) -> str:
        """The object `index` (0-based) of an event of that kind."""
        n = index + 1
        if kind == "terminal":
            kind = "zone"
        if kind == "emergency":
            return EMERGENCY[index] if index < len(EMERGENCY) else str(n)
        if kind in ("panic", "periodic"):
            return str(n)
        titles = {"zone": "Zona", "area": "Area", "code": "Codice", "key": "Chiave", "keypad": "Tastiera",
                  "reader": "Lettore", "phone": "Numero", "timer": "Timer", "scenario": "Scenario", "program": ""}
        return self.of(kind, n, f"{titles[kind]} {n}".strip())


_NOT_FOR_SIRENS = ("Disinserimento di area", "Panico", "Eventi Periodici")
_LAST_FOR_SIRENS = "Malfunzionamento uscita"


class Events:
    """Numbering of the event table: every type in the family's order, one
    record per object of that type."""

    def __init__(self, layout: dict[str, Any], family: str, names: Names, sirens: bool = False) -> None:
        """sirens=True: the numbering of the sirens' events (SmartLeague's
        CompilaDettaglioEventi): no disarming, panic and periodic events, and
        nothing after the output fault."""
        self.names = names
        sizes = {
            "zone": 2 * layout["terminals"], "terminal": layout["terminals"], "area": layout["areas"],
            "code": layout["codes"], "key": layout["keys"], "keypad": layout["keypads"],
            "reader": layout["readers"], "phone": layout["phones"], "timer": layout["timers"],
            "scenario": 30, "program": layout["programs"], "emergency": 3, "panic": 15, "periodic": 4,
        }
        self.groups = []
        first = 0
        for title, kind in EVENT_TYPES[family]:
            if sirens and title in _NOT_FOR_SIRENS:
                continue
            size = sizes[kind] if kind else 1
            self.groups.append((first, size, title, kind))
            first += size
            if sirens and title == _LAST_FOR_SIRENS:
                break
        self.count = first

    def find(self, number: int) -> tuple[str, str | None, int] | None:
        for first, size, title, kind in self.groups:
            if first <= number < first + size:
                return title, kind, number - first
        return None

    def text(self, number: int) -> str:
        found = self.find(number)
        if found is None:
            return f"Evento {number}"
        title, kind, index = found
        return f"{title} ({self.names.object(kind, index)})" if kind else title


def equation_text(rec: bytes, events: Events) -> str:
    """A programmable event's formula: 3-byte tokens in postfix order (value of
    13 bits, type in the top 3: 0 operator, 1 counter, 2 event, 3 timer, 4
    number, 7 end), as transfer.dll's eeprom_to_equazione reads them."""
    if not any(rec):
        return ""
    stack: list[str] = []
    for at in range(0, len(rec) - 2, 3):
        low, high, extra = rec[at:at + 3]
        kind, value = high >> 5, low | (high & 0x1F) << 8
        if kind == 7:
            break
        if kind == 0:
            operator = OPERATORS.get(extra)
            if operator == "NOT" and stack:
                stack.append(f"NOT {stack.pop()}")
            elif operator and operator != "NOT" and len(stack) >= 2:
                right, left = stack.pop(), stack.pop()
                stack.append(f"({left} {operator} {right})")
            else:
                return ""
        elif kind == 1:
            stack.append(f"[Contatore {value + 1}]")
        elif kind == 2:
            if events.find(value) is None:
                return ""
            stack.append(f"[{events.text(value)}]")
        elif kind == 3:
            stack.append(f"[Temporizzatore {value + 1}]")
        elif kind == 4:
            stack.append(str(extra))
        else:
            return ""
    if len(stack) != 1:
        return ""
    return stack[0][1:-1] if stack[0].startswith("(") else stack[0]


def parse_event_effects(
    raw: bytes, size: int, events: Events, added: bytes, outputs, used,
) -> tuple[dict[int, list[dict[str, str]]], dict[int, list[tuple[str, str]]]]:
    """({output: [{"event", "when"}]}, {phone: [(event, when)]}) of the events
    of the objects this panel uses (`used(kind, index)`)."""
    by_output: dict[int, list[dict[str, str]]] = {}
    by_phone: dict[int, list[tuple[str, str]]] = {}
    long_record = size >= 19             # 4.0 on: an option word before the messages
    out_at, add_at = (10, 14) if long_record else (8, 12)
    for number in range(min(events.count, len(raw) // size)):
        rec = raw[number * size:(number + 1) * size]
        if rec == b"\xff" * size or not any(rec):
            continue
        found = events.find(number)
        if found is None or not used(found[1], found[2]):
            continue
        text = events.text(number)
        # up to 3.0 only 10 numbers: the bits above are something else
        phones = 15 if long_record else 10
        for when, on in (("attivazione", 0), ("ripristino", 1)):
            ids = [rec[out_at + on]]
            if len(added) >= 24 and size >= 16:
                if on == 0:
                    word = int.from_bytes(rec[add_at:add_at + 2], "little")
                    ids += [added[i] for i in range(16) if word >> i & 1]
                else:
                    ids += [added[16 + i] for i in range(8) if rec[add_at + 2] >> i & 1]
            for output in dict.fromkeys(ids):
                if output in outputs:
                    by_output.setdefault(output, []).append({"event": text, "when": when})
            word = int.from_bytes(rec[2 * on:2 * on + 2], "little")
            for phone in mask_ids(word, phones):
                by_phone.setdefault(phone, []).append((text, when))
    return by_output, by_phone


def group_events(events: list[tuple[str, str]]) -> list[str]:
    """Events by kind: "Allarme zona: A, B"; "Al ripristino - ..." the others."""
    groups: dict[tuple[str, str], list[str]] = {}
    for text, when in events:
        title, _, name = text.partition(" (")
        groups.setdefault((when, title), []).append(name[:-1] if name.endswith(")") else "")
    lines = []
    for (when, title), names in groups.items():
        names = [n for n in names if n]
        line = f"{title}: {', '.join(names)}" if names else title
        lines.append(line if when == "attivazione" else f"Al ripristino - {line}")
    return lines


def layout_of(model: str, family: str | None) -> dict[str, Any] | None:
    return PROGRAMMING.get((model, family or ""))


def is_default_name(name: str) -> bool:
    return not name or bool(_DEFAULT_NAME.fullmatch(name))
