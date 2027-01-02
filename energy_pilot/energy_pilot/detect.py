"""Finding what a home has, without being told: sun, battery, grid, house, car charger, prices, forecasts.

In this order, the first that gives an answer wins for each part:
1. Home Assistant's Energy dashboard (many have already picked solar, battery and grid there) - from its energy
   sensors to the power sensors on the same device.
2. Known integrations: price (Strømligning, Nord Pool, Energi Data Service, Tibber, …), solar forecast (Solcast,
   Forecast.Solar, …), chargers (KEBA, Easee, Zaptec, go-e, Wallbox, OCPP, …) and inverters (Growatt, Huawei,
   SolarEdge, Victron, GivEnergy, …).
3. Names and kinds: a power sensor called "…pv_power" is the sun, "…battery…state_of_charge" the battery level.

Every answer says where it came from, so the guide can show it ("found in your Energy dashboard").
"""

from __future__ import annotations

import logging
import re
from typing import Any

_LOGGER = logging.getLogger(__name__)

PRICE = ("stromligning", "nordpool", "energidataservice", "tibber", "octopus_energy", "octopus_germany", "entsoe", "easyenergy", "frank_energie",
         "awattar", "zonneplan_one", "amber", "amberelectric", "elering", "ecosmart", "warden")
SOLAR_FORECAST = ("solcast_solar", "forecast_solar", "open_meteo_solar_forecast", "solarman_forecast")
CHARGERS = ("keba", "easee", "zaptec", "goecharger", "goecharger_api2", "goecharger_mqtt", "go_e", "goe_charger", "wallbox", "ocpp", "ohme", "myenergi", "hypervolt_charger",
            "tesla_wall_connector", "evse_wifi", "openevse", "peblar", "alfen_wallbox", "v2c",
            "defa_power", "evnex", "tuya_ev_charger", "chargeamps", "nexblue")
INVERTERS = ("growatt_server", "huawei_solar", "solaredge", "solaredge_modbus_multi", "victron", "victron_ble", "givenergy",
             "givenergy_local", "sungrow", "solax", "solax_modbus", "foxess", "foxess_modbus", "sofar", "fronius",
             "enphase_envoy", "goodwe", "sma", "deye", "solarman", "sunsynk", "growatt_local", "huawei_solar_modbus", "anker_solix", "ha_ecoflow_official", "solplanet")
# Platforms whose "battery" is a phone's or a sensor's, never a home battery.
NOT_HOME_BATTERY = ("mobile_app", "zha", "matter", "mqtt_room", "ble_monitor", "bthome", "switchbot", "homekit_controller",
                    "eufy_security", "roborock", "ecovacs", "xiaomi_ble", "tado", "netatmo", "nest", "ring", "hue",
                    # Cars: their battery level is not the house battery (an ID. Buzz was taken for one)
                    "volkswagen_we_connect_id", "volkswagencarnet", "tesla", "tesla_fleet", "teslemetry", "tessie",
                    "bmw_connected_drive", "renault", "kia_uvo", "hyundai_kia_connect", "mercedes_me", "mbapi2020",
                    "polestar_api", "myskoda", "skodaconnect", "audiconnect", "nissan_leaf", "fordpass", "toyota",
                    "volvo", "volvooncall", "stellantis_vehicles", "smartcar", "seatconnect", "cupra_we_connect",
                    "jlrincontrol", "porscheconnect", "zoe", "leaf", "evcc_intg", "gwm_ora", "mg_saic", "vag_connect", "byd",
                    # Tibber's own integration: a car's level through Tibber, not a house battery (the shared setups showed it)
                    "tibber",
                    # Octopus Intelligent: the car's level and charge target (a Tesla was taken for the house battery)
                    "octopus_energy",
                    # Found in the shared setups: Hive's thermostats and sensors, a car through the EU Data Act (EUDA)
                    "hive", "get_euda_data")

# The car's own battery level ("ev_soc"): only from a car's integration (or a device a car maker made), never by name
# alone - a phone, a watch, a Zigbee sensor, the house battery or the car's 12 V battery are all "battery %".
CAR_PLATFORMS = ("tesla", "tesla_custom", "tesla_fleet", "teslemetry", "tessie", "volkswagen_we_connect_id", "volkswagencarnet",
                 "myskoda", "skodaconnect", "audiconnect", "seatconnect", "cupra_we_connect", "porscheconnect",
                 "bmw_connected_drive", "mercedes_me", "mbapi2020", "kia_uvo", "hyundai_kia_connect", "renault", "zoe",
                 "nissan_leaf", "leaf", "polestar_api", "polestar", "volvo", "volvooncall", "volvo_cars", "fordpass",
                 "toyota", "stellantis_vehicles", "smartcar", "jlrincontrol", "mg_saic", "saic_ismart", "byd", "smart_hashtag",
                 "rivian", "lucid", "zeekr", "subaru", "mazda", "honda", "evcc_intg", "ocpp", "tronity", "carconnectivity", "get_euda_data")
CAR_BRANDS = re.compile(r"\b(tesla|volkswagen|vw|audi|skoda|škoda|seat|cupra|porsche|bmw|mercedes|kia|hyundai|renault|dacia|"
                        r"nissan|polestar|volvo|ford|toyota|lexus|peugeot|citro[eë]n|opel|vauxhall|ds automobiles|fiat|jeep|saic motor|"
                        r"byd|zeekr|xpeng|rivian|lucid|jaguar|land rover|honda|mazda|subaru|genesis|lynk)\b", re.I)
# Another appliance's power is not the car charger's (a user's "aircon power" was taken for it).
# Small things with a battery of their own - never the house battery (found in users' setups: a door lock, a tablet).
GADGET_NAMES = re.compile(r"lock|door|d(?:ø|oe|o)r_|tablet|ipad|kindle|fire_\d|phone|iphone|pixel|galaxy|watch|remote|"
                          r"button|motion|smoke|thermostat|trv|doorbell|camera|keypad|vacuum|mower|toothbrush|scale|tracker|"
                          r"airtag|earbud|headphone|mouse|keyboard|sensor_battery|energy_meter|soil|garden|leak|flood|"
                          r"humidity|window|blind|curtain|key_?fob", re.I)
# A car's chassis number (VIN) in the name: 17 letters and digits, no I, O or Q ("buiten_vsszzzaazld501076").
VIN = re.compile(r"(^|[._])(?=[a-hj-npr-z0-9]{0,16}\d)(?=[a-hj-npr-z0-9]{0,16}[a-hj-npr-z])[a-hj-npr-z0-9]{17}([._]|$)", re.I)
POWER_UNITS = ("W", "kW", "MW")
POWER_ROLES = ("battery_power", "pv_power", "grid_power", "house_power", "ev_power")
ENERGY_OR_POWER = ("W", "kW", "MW", "Wh", "kWh", "MWh")


def fits_role(role: str, entity_id: str, a: dict, platform: str | None) -> bool:
    """Can this entity be this role at all? A power role needs a power unit, a price can't be a power or an energy,
    the house battery is no gadget's battery and the car's power no solar sensor."""
    unit = str(a.get("unit_of_measurement") or "")
    text = f"{entity_id} {a.get('friendly_name') or ''}"
    if role in POWER_ROLES and unit and unit not in POWER_UNITS:
        return False  # "opladningsenergi" in kWh is an energy, not the charger's power
    if role in POWER_ROLES and (a.get("device_class") == "power_factor" or POWER_FACTOR.search(text)):
        return False  # a meter's power factor was picked as the grid power (#323)
    if role in POWER_ROLES and NOT_MEASURE.search(text):
        return False  # a limit or a reference, not a measurement (Fronius "Referenz für Batterieleistungsbegrenzung", #322)
    if role in ("price", "sell_price") and unit in ENERGY_OR_POWER:
        return False  # "grid_power_export" in W is no feed-in price
    if role in ("battery_soc", "battery_power") and (platform in NOT_HOME_BATTERY or GADGET_NAMES.search(text) or VIN.search(entity_id)):
        return False
    if role in ("battery_soc", "ev_soc") and SOH.search(entity_id):
        return False  # Solis' "battery state of health" was saved as the level
    if role == "ev_soc" and EV_SOC_THRESHOLD.search(entity_id):
        return False  # a threshold or a target is not the car's level (#168)
    if role == "ev_plug" and CHARGER_NOT_PLUG.search(entity_id):
        return False  # myenergi's "lock when plugged in" is a setting
    if role == "ev_power" and platform not in CHARGERS and re.search(r"solar|photovolt|inverter|(^|_)pv(_|$|\d)|_scb_", text, re.I) \
            and not re.search(r"[ad]c_charger", entity_id):  # (Sigenergy's chargers sit on its inverter: "…_inverter_dc_charger_output_power")
        return False  # Kostal's solar power ("scb") was taken for the car charger's
    if role == "house_power" and NOT_HOUSE.search(entity_id):
        return False  # Fox ESS's "grid consumption power" is what comes from the grid, not what the house uses
    if role in ("pv_power", "grid_power") and PV_INVERTER_GRID.search(entity_id):
        return role == "pv_power"  # a solar-only inverter's "grid power" is what it sends out: the sun (Danfoss TLX, #134)
    if role == "pv_power" and NOT_PV.search(entity_id):
        return False  # libbi's "power grid", Luxpower's "energy flow"
    if role == "battery_power" and NOT_BATTERY_POWER.search(entity_id):
        return False  # Luxpower's generator, a Fox ESS's first solar string
    if role == "grid_power" and NOT_GRID.search(entity_id):
        return False  # GoodWe's "homekit load", a battery charged from the grid
    return True


# What an integration's own sensor keys mean (the same in every language): Fronius' power flow and its battery.
# "power_load_consumed" is the house as a positive number (Fronius' own "power_load" counts it negative).
BY_KEY = {"fronius|power_grid": "grid_power", "fronius|power_load_consumed": "house_power", "fronius|power_battery": "battery_power",
          "fronius|power_photovoltaics": "pv_power", "fronius|state_of_charge": "battery_soc"}
# A battery power of one direction only: Fronius' own charge/discharge parts, or a name that says only one (#325)
ONE_WAY_KEYS = {"fronius|power_battery_discharge", "fronius|power_battery_charge"}
_ONE_WAY = re.compile(r"(^|[._ ])(entladeleistung|ladeleistung|discharg(e|ing)[_ ]power|charg(e|ing)[_ ]power|afladningseffekt|opladningseffekt)$", re.I)
_BOTH = re.compile(r"charge[_ ]?(and[_ ]?)?discharge|lade[_ ]?(und[_ ]?)?entlade|lade_entlade", re.I)


def one_way(entity: str, reg: dict, name: str | None = None) -> bool:
    """The sensor shows only charging or only discharging - never a battery's power both ways."""
    if f"{reg.get('platform')}|{reg.get('translation_key')}" in ONE_WAY_KEYS:
        return True
    for t in (entity, name or ""):
        if t and _ONE_WAY.search(t.strip()) and not _BOTH.search(t):
            return True
    return False


# A power factor (cos φ) is a number from -1 to 1, never watts
POWER_FACTOR = re.compile(r"power_?factor|leistungsfaktor|cos_?phi|effektfaktor|facteur_de_puissance|arbeidsfactor|fattore_di_potenza|wspolczynnik_mocy", re.I)
# Settings, not measurements: a limit, a reference, a rating (any language the integrations use)
NOT_MEASURE = re.compile(r"referen|grenzwert|begrenzung|(^|[._ ])limit|setpoint|sollwert|nennleistung|rated_power|nominal", re.I)
# One part's meter taken for another's (all found in the shared setups).
NOT_HOUSE = re.compile(r"grid|import|export|feed_?in|(^|[._])net([._]|$)|solar_to|pv_to|(^|[._])batter|generator|"
                       r"(^|[._])psu([._]|$)|home_assistant_(psu|green|yellow)|(^|\.)home_assistant_", re.I)  # HA's own box (#431)
# A solar-only inverter's own "grid power" is its output to the grid - the sun, not the home's grid meter (#134).
PV_INVERTER_GRID = re.compile(r"danfoss_tlx.*grid_power", re.I)
# The battery's health, never its level: Solis' "state of health", a Marstek's Dutch "batterijconditie" (#152)
SOH = re.compile(r"state_of_health|(^|[._])soh([._]|$)|health|conditie|condition|gezondheid", re.I)
NOT_PV = re.compile(r"grid|(^|[._])p1([._]|$)|(^|[._])batter|(^|[._])load|house|home_(load|consumption|power)|energy_flow|generator|consumption", re.I)
NOT_BATTERY_POWER = re.compile(r"generator|(^|[._])pv\d|energy_flow|(^|[._])load_power|consumption|(^|[._])input_\d+_(wattage|power)", re.I)  # (Sonnen's "consumption")
NOT_GRID = re.compile(r"(^|[._])(homekit_)?load(_|$)|(^|[._])batter|generator|(^|[._])pv\d", re.I)


def plain_score(role: str, entity_id: str) -> int:
    """How plainly an inverter's sensor is named for a role: "load_power" beats "grid_consumption_power" for the house."""
    score = 0
    if re.search({"pv_power": r"pv_power", "battery_power": r"battery_power", "grid_power": r"grid_power",
                  "house_power": r"load_power|house_power", "battery_soc": r"state_of_charge"}[role], entity_id):
        score += 2
    if role in ("battery_power", "grid_power") and re.search(r"net_til|_til_|_to_|from_grid|grid_to|to_battery", entity_id):
        score -= 3
    return score


# Small things charged at home - an e-bike, a scooter, a mower - are no car (found in the shared setups:
# "garage e-bike charger", a mower's plug, "tuin fiets lader" - a garden bike charger in Dutch).
SMALL_CHARGED = r"(e_?)?bike|bicycle|cykel|fiets|fahrrad|velo(_|$)|scooter|mower|maaier|klipper|rasenm|automower|robot|drill|power_?bank"
# On a charger's own device, these aren't the car: myenergi's "Lock when plugged in" is a setting, not the plug; its grid
# CTs (ct1-ct6, "power ct grid") and an Eddi's "internal load" measure the house or the water heater, not the car.
# (Peblar's "limit source" is an enum that names "charging_cable" among what limits the current - no plug, #423)
CHARGER_NOT_PLUG = re.compile(r"lock_when|when_locked|lock_when_plugged|limit_source|_source$", re.I)
CHARGER_NOT_POWER = re.compile(r"_ct_?\d|power_ct|_grid(_|$)|internal_load|eddi|active_export|_offered|reactive|"
                               r"power_(export|import|generation|battery)|home_consumption", re.I)  # OCPP: export/offered are not what the car takes (#235)
ZAPPI_POWER = re.compile(r"zappi.*internal_load", re.I)  # a Zappi's own "internal load" is what it gives the car (#461)


def not_car_power(entity_id: str) -> bool:
    return bool(CHARGER_NOT_POWER.search(entity_id)) and not ZAPPI_POWER.search(entity_id)


NOT_EV_POWER = re.compile(r"air_?con|klima|heat_?pump|varmepumpe|warmtepomp|w(?:ä|ae)rmepumpe|dryer|t(?:ø|oe)rretumbler|washer|"
                          r"washing|vaskemaskine|dishwasher|opvask|\boven\b|fridge|freezer|fryser|k(?:ø|oe)leskab|boiler|pool|sauna|"
                          r"dehumid|affugter|" + SMALL_CHARGED, re.I)
EV_SOC_WORDS = re.compile(r"state_of_charge|battery_level|\bsoc\b|_soc$|charge_level|battery_percent|ev_battery|hv_battery|"
                          r"battery_charge|ladestand|ladezustand|niveau_de_charge|batteriniveau|laddniva", re.I)
EV_SOC_NOT = re.compile(r"12v|12_v|car_battery|aux|auxiliary|lv_battery|low_voltage|starter|key|fob|phone|watch|tyre|tire|fuel|range|"
                        r"target|limit|min|max|setpoint|health|soh|temperature|temp|signal|rssi|wifi|sentry|charge_rate|"
                        r"remote|tag|tracker|predicted|forecast|estimate|at_departure|departure|"
                        # a threshold, not the level - Renault's "seuil du SoC pour le CVC" (the climate's limit, #168)
                        r"seuil|threshold|schwelle|drempel|soglia|umbral|graense|grænse|grense|tröskel|troskel|"
                        r"(^|_)cvc(_|$)|hvac|climat|klima", re.I)
# (for a sensor already chosen only these - the list above also has short words a car's name can hold: "mini")
EV_SOC_THRESHOLD = re.compile(r"seuil|threshold|schwelle|drempel|soglia|umbral|graense|grænse|grense|tröskel|troskel|"
                              r"(^|_)cvc(_|$)|hvac|climat|klima", re.I)


def car_socs(entities: list[dict[str, Any]], devices: list[dict[str, Any]], states: dict[str, Any]) -> list[dict[str, Any]]:
    """The cars' battery levels found: [{"entity_id", "device", "score"}], best first. A sensor in %, 0-100, from a car
    integration or a device made by a car maker, named like a battery level - and none of the look-alikes."""
    makers = {d["id"]: f"{d.get('manufacturer') or ''} {d.get('model') or ''}" for d in devices}
    out = []
    for e in entities:
        eid, platform, dev = e["entity_id"], e.get("platform"), e.get("device_id")
        if not eid.startswith("sensor.") or e.get("disabled_by"):
            continue
        s = states.get(eid) or {}
        a = s.get("attributes") or {}
        if a.get("unit_of_measurement") != "%":
            continue
        car = platform in CAR_PLATFORMS or bool(dev and CAR_BRANDS.search(makers.get(dev, "")))
        if not car or platform in GADGETS:  # a phone or a sensor on a device a car maker's name matches is still that
            continue
        text = f"{eid} {a.get('friendly_name', '')}"
        # Always named like the driving battery: a plain "battery" with device class battery is often the 12 V one (Ford).
        if EV_SOC_NOT.search(text):
            continue
        weak = not EV_SOC_WORDS.search(text)  # a % on the car named otherwise: offered to choose, never picked by itself
        if weak and re.search(r"_battery$|^sensor\.battery$", eid):
            continue  # a plain "battery" on a car is often the 12 V one (Ford) - not even offered
        try:
            v = float(s.get("state"))
            if not 0 <= v <= 100:
                continue
        except (TypeError, ValueError):
            if s.get("state") not in ("unavailable", "unknown"):
                continue  # a car asleep may be unknown for a while - that's fine
        score = 2 * (a.get("device_class") == "battery") + 2 * bool(re.search(r"state_of_charge|battery_level|\bsoc\b|_soc$", eid)) \
            + (platform in CAR_PLATFORMS) - (platform == "ocpp")  # the car's own app knows best; a charger only while it charges
        if weak:
            score = -5
        out.append({"entity_id": eid, "device": dev or eid, "score": score})
    return sorted(out, key=lambda r: -r["score"])


GADGETS = ("mobile_app", "zha", "zwave_js", "matter", "mqtt_room", "ble_monitor", "bthome", "switchbot", "homekit_controller",
           "xiaomi_ble", "hue", "deconz", "tuya", "shelly", "esphome_ble", "bluetooth", "ibeacon", "private_ble_device")

WORDS = {
    "pv_power": [r"\bpv\b|pv_power|pv_effekt|solar_power|solar_production|sol_produktion|input_power|photovoltaic"],
    "battery_power": [r"battery.*(power|effekt)|batteri.*(effekt|power)|charge_discharge_power"],
    "battery_soc": [r"state_of_charge|\bsoc\b|battery_level|batteri_niveau|battery_percentage"],
    "grid_power": [r"grid.*(power|effekt)|net.*(effekt|power)|meter_power|import_export|active_power_grid"],
    "house_power": [r"house|hus|home_(load|power|consumption)|load_power|forbrug|consumption_power"],
}
EXCLUDE = re.compile(r"forecast|prognose|today|daily|total|max|min|limit|setpoint|target|estimate|_rate$|cost|price")


async def detect(ha: Any, shared: dict[str, Any] | None = None) -> dict[str, dict[str, str]]:
    """{role: {"entity_id": …, "source": "energy" | "integration:<platform>" | "name" | "shared:<platform>"}}

    shared: the sensor finder other installations taught (training/sensors.py) - used only for what the rules here
    didn't find, so a home that works today is never changed by it."""
    found: dict[str, dict[str, str]] = {}
    try:
        entities = await ha.command({"type": "config/entity_registry/list"})
        devices = await ha.command({"type": "config/device_registry/list"})
    except Exception:  # noqa: BLE001 - not allowed or old HA: names only
        entities, devices = [], []
    by_id = {e["entity_id"]: e for e in entities}
    on_device: dict[str, list[dict[str, Any]]] = {}
    for e in entities:
        if e.get("device_id") and not e.get("disabled_by"):
            on_device.setdefault(e["device_id"], []).append(e)
    dev_names = {d["id"]: (d.get("name_by_user") or d.get("name") or "") for d in devices}
    makers = {d["id"]: f"{d.get('manufacturer') or ''} {d.get('model') or ''}" for d in devices}
    states = ha.states
    from .chargers import state_plug, text_plug  # (chargers imports this module: here, not at the top)

    def on_car(entity_id: str) -> bool:
        """On a device a car maker made - a car through MQTT (TeslaMate) or a data service, not only a car integration.
        Tesla's Powerwall and BYD's Battery-Box are house batteries."""
        maker = makers.get((by_id.get(entity_id) or {}).get("device_id"), "")
        return bool(CAR_BRANDS.search(maker)) and not re.search(r"powerwall|energy|gateway|battery.?box|\bhv[sm]\b|\blv[sl]\b", maker, re.I)

    def attrs(entity_id: str) -> dict[str, Any]:
        return (states.get(entity_id) or {}).get("attributes") or {}

    def alive(entity_id: str) -> bool:
        return (states.get(entity_id) or {}).get("state") not in (None, "unavailable", "unknown")

    def sibling(entity_id: str, device_class: str, words: str | None = None) -> str | None:
        """A sensor of this device class on the same device as entity_id."""
        dev = (by_id.get(entity_id) or {}).get("device_id")
        best = None
        for e in on_device.get(dev, []):
            eid = e["entity_id"]
            if eid.startswith("sensor.") and attrs(eid).get("device_class") == device_class and alive(eid):
                if words is None or re.search(words, eid):
                    return eid
                best = best or eid
        return best

    def put(role: str, entity_id: str | None, source: str) -> None:
        if role in ("battery_soc", "battery_power") and entity_id and on_car(entity_id):
            return  # a car's battery is not the house battery
        if entity_id and not fits_role(role, entity_id, attrs(entity_id), (by_id.get(entity_id) or {}).get("platform")):
            return  # a door lock's battery, a solar sensor for the car, a power sensor as the price ...
        if role == "ev_power" and entity_id and (by_id.get(entity_id) or {}).get("platform") not in CHARGERS and \
                NOT_EV_POWER.search(f"{entity_id} {attrs(entity_id).get('friendly_name', '')}"):
            return
        if entity_id and role not in found and entity_id in states:
            found[role] = {"entity_id": entity_id, "source": source}

    # 1. The Energy dashboard.
    try:
        prefs = await ha.command({"type": "energy/get_prefs"})
    except Exception:  # noqa: BLE001
        prefs = {}
    for src in prefs.get("energy_sources") or []:
        kind = src.get("type")
        if kind == "solar":
            put("pv_power", src.get("stat_rate") or sibling(src.get("stat_energy_from", ""), "power", r"pv|solar|sol"), "energy")
        elif kind == "battery":
            put("battery_power", src.get("stat_rate") or sibling(src.get("stat_energy_from", ""), "power", r"batt"), "energy")
            put("battery_soc", sibling(src.get("stat_energy_from", ""), "battery"), "energy")
        elif kind == "grid":
            put("grid_power", src.get("stat_rate") or sibling(((src.get("flow_from") or [{}])[0]).get("stat_energy_from", ""), "power"), "energy")
            price = ((src.get("flow_from") or [{}])[0]).get("entity_energy_price")
            put("price", price, "energy")
    for dev in prefs.get("device_consumption") or []:
        stat = dev.get("stat_consumption", "")
        platform = (by_id.get(stat) or {}).get("platform")
        if platform in CHARGERS or re.search(r"charg|lader|wallbox|ev_|elbil", stat):
            put("ev_power", dev.get("stat_rate") or sibling(stat, "power"), "energy")

    # 2a. Integrations whose own keys say what a sensor is, in any language (Fronius' power flow, #323): taken first
    for e in entities:
        role = BY_KEY.get(f"{e.get('platform')}|{e.get('translation_key')}")
        if role and not e.get("disabled_by") and alive(e["entity_id"]):
            put(role, e["entity_id"], f"key:{e.get('platform')}")

    # 2. Known integrations.
    prices: list[tuple[int, str, str]] = []
    inverter_cands: list[tuple[int, str, str, str]] = []  # the best named per role wins, not the first in the registry
    for e in entities:
        eid, platform = e["entity_id"], e.get("platform")
        if e.get("disabled_by") or not alive(eid):
            continue
        a = attrs(eid)
        if platform in PRICE and eid.startswith("sensor.") and str(a.get("unit_of_measurement", "")).lower().endswith("/kwh"):
            # The one with the coming prices, preferably the price you pay (with tax).
            if any(isinstance(a.get(k), list) for k in ("prices", "raw_today", "forecast", "today")):
                score = 3 if re.search(r"current|aktuel", eid) else 2 if re.search(r"total", eid) else 1
                prices.append((score, -len(eid), eid, platform))
            elif platform in ("tibber", "nordpool", "energyzero", "easyenergy") and not re.search(r"(^|_)(min|max|avg|average|mean|lowest|highest)(_|$)", eid):
                # Prices only through the integration's action (refresh_service_prices) - nothing on the sensor itself.
                # By the unit, not the name: Tibber's sensor is named in the home's language ("elektriciteitsprijs", #145)
                prices.append((2, -len(eid), eid, platform))
            elif platform in ("octopus_energy", "octopus_germany") and re.search(r"electricity_.*_current_rate$", eid) \
                    and "export" not in eid:
                # Octopus keeps the coming rates on its "current day / next day rates" events beside this sensor
                # (pricefeed reads them as its companions): the import rate is the price (9 picked the event by hand)
                prices.append((3, -len(eid), eid, platform))
        elif platform in SOLAR_FORECAST and eid.startswith("sensor."):
            if "peak" in eid or "remaining" in eid:
                continue
            if re.search(r"forecast_today$|energy_production_today$|production_today$", eid):
                put("solar_today", eid, f"integration:{platform}")
            elif re.search(r"forecast_tomorrow$|energy_production_tomorrow$|production_tomorrow$", eid):
                put("solar_tomorrow", eid, f"integration:{platform}")
        elif platform in CHARGERS:
            if eid.startswith("sensor.") and a.get("device_class") == "power" and not EXCLUDE.search(eid) and not not_car_power(eid):
                put("ev_power", eid, f"integration:{platform}")
            elif eid.startswith("binary_sensor.") and (a.get("device_class") == "plug" or re.search(r"plug|cable|stik", eid)) \
                    and not CHARGER_NOT_PLUG.search(eid):
                put("ev_plug", eid, f"integration:{platform}")
            elif eid.startswith("sensor.") and state_plug(a) and not CHARGER_NOT_PLUG.search(eid):
                put("ev_plug", eid, f"integration:{platform}")  # its status list: Peblar's "State" (no_ev_connected …, #423)
            elif "plug_status" in eid and text_plug(eid, states.get(eid)):
                put("ev_plug", eid, f"integration:{platform}")  # a Zappi's "EV Connected", "Charging" … as text (#461)
            elif eid.startswith("sensor.") and re.search(r"session_energy|session|energy_charged|added_energy", eid) \
                    and str(a.get("unit_of_measurement") or "").lower() in ("kwh", "wh"):  # (OCPP's "time session" is minutes)
                put("ev_session", eid, f"integration:{platform}")
        elif platform in INVERTERS and eid.startswith("sensor."):
            for role, patterns in WORDS.items():
                cls = "battery" if role == "battery_soc" else "power"
                if a.get("device_class") == cls and re.search(patterns[0], eid) and not EXCLUDE.search(eid):
                    inverter_cands.append((plain_score(role, eid), role, eid, platform))

    for _score, role, eid, platform in sorted(inverter_cands, key=lambda c: -c[0]):
        put(role, eid, f"integration:{platform}")
    if prices:
        _score, _len, eid, platform = max(prices)
        put("price", eid, f"integration:{platform}")

    # The car's battery level: picked by itself only when there is one car - with two, the user says which charges here.
    options = car_socs(entities, devices, states)
    cars = [c for c in options if c["score"] > -5]  # only ones named like a battery level are ever picked by themselves
    if options:
        found["_ev_soc_options"] = {"entity_id": " ".join(c["entity_id"] for c in options), "source": "options"}
    if cars:
        own = [c for c in cars if c["device"] == cars[0]["device"]]
        if len({c["device"] for c in cars if c["score"] >= 2}) <= 1:
            platform = (by_id.get(own[0]["entity_id"]) or {}).get("platform")
            put("ev_soc", own[0]["entity_id"], f"integration:{platform}")

    # 3. Names and kinds (inverters through MQTT, Modbus, templates …).
    for role, patterns in WORDS.items():
        if role in found:
            continue
        cls = "battery" if role == "battery_soc" else "power"
        best: tuple[int, str] | None = None
        for eid, s in states.items():
            if not eid.startswith("sensor.") or not alive(eid):
                continue
            a = s.get("attributes") or {}
            if a.get("device_class") != cls or EXCLUDE.search(eid):
                continue
            platform = (by_id.get(eid) or {}).get("platform")
            if role == "battery_soc" and (platform in NOT_HOME_BATTERY or a.get("unit_of_measurement") != "%"):
                continue
            text = f"{eid} {a.get('friendly_name', '')} {dev_names.get((by_id.get(eid) or {}).get('device_id'), '')}".lower()
            if not re.search(patterns[0], text):
                continue
            # Inverter words make it likelier; car/phone words make it unlikely.
            score = 1 + bool(re.search(r"growatt|huawei|solaredge|victron|inverter|sph|sungrow|goodwe|fronius|deye|foxess|solax", text))
            score -= 2 * bool(re.search(r"car|bil|tesla|phone|telefon|ipad|watch|laptop|ups", text))
            if role == "house_power" and re.search(r"uden_bil|without_ev|excl", text):
                score += 1
            # The plain names inverters use win over look-alikes ("grid to battery" is neither).
            score += plain_score(role, eid)
            if not fits_role(role, eid, a, platform):
                continue
            # "battery level" alone is every gadget's (a garden sensor was taken): only with a home battery's power
            # found, on a device with a power sensor, or named for an inverter.
            if role == "battery_soc" and not re.search(r"state_of_charge|(^|_)soc(_|$)", eid) and score < 2 \
                    and "battery_power" not in found and not sibling(eid, "power"):
                continue
            if best is None or score > best[0] or (role == "battery_soc" and score == best[0] and len(eid) < len(best[1])):
                best = (score, eid)  # a level as good as another: the plainer name ("battery_level", not a garden's)
        if best and best[0] > 0:
            put(role, best[1], "name")

    # 4. What other installations with the same integration use (the sensor finder) - for what is still missing.
    if shared:
        keys, names = shared.get("keys") or {}, shared.get("names") or {}
        hits: list[tuple[int, int, str, str, str]] = []
        for e in entities:
            eid, platform = e["entity_id"], e.get("platform")
            if e.get("disabled_by") or not platform or not alive(eid):
                continue
            k = keys.get(f"{platform}|{e.get('translation_key')}") if e.get("translation_key") else None
            if k:
                hits.append((2, int(k.get("n") or 0), str(k.get("role")), eid, platform))
                continue
            dom, obj = eid.split(".", 1)
            for cut in range(len(obj)):
                if cut == 0 or obj[cut - 1] == "_":
                    n = names.get(f"{platform}|{dom}|{obj[cut:]}")
                    if n:
                        hits.append((1, int(n.get("n") or 0), str(n.get("role")), eid, platform))
                        break
        for _how, _n, role, eid, platform in sorted(hits, reverse=True):
            if role in ROLES_FOUND_BY_FINDER and plausible(role, states.get(eid) or {}):
                put(role, eid, f"shared:{platform}")
    # One sensor can't be both the sun and the grid (a P1 meter taken for the sun as well - #146): the grid keeps it.
    if (found.get("pv_power") or {}).get("entity_id") and found["pv_power"]["entity_id"] == (found.get("grid_power") or {}).get("entity_id"):
        found.pop("pv_power")
    return found


# A charger's own integration, and what each of its sensors is (evcc: the loadpoint's "Connected" and "Charge energy").
CHARGER_INTEGRATIONS = (*CHARGERS, "evcc_intg")
CHARGER_PLUG = re.compile(r"plug|cable|stik|connected|car_connected", re.I)
CHARGER_SESSION = re.compile(r"session_energy|session|energy_charged|charged_energy|added_energy|charge_energy", re.I)
CHARGER_SOC = re.compile(r"vehicle_soc|vehicle_charge|car_soc|ev_soc|state_of_charge", re.I)
# When the car must be ready: evcc's "Effective Plan: Departure time" (its own plan, or the car's repeating plan).
CHARGER_READY = re.compile(r"effective_plan_time|plan_time|departure|ready_time", re.I)


def charger_devices(entities: list[dict[str, Any]], devices: dict[str, Any], states: dict[str, Any]) -> list[dict[str, Any]]:
    """The chargers Home Assistant has, each with the sensors Energy Pilot needs from it (power, plug, charged energy,
    the car's level and when it must be ready) - so a charger is picked once
    (Settings > Car) instead of sensor by sensor. Only what sits on the charger's own device: a plug sensor from the
    car's integration would hide the charger's controls. A device without both power and plug is no charger (evcc's
    site with the house's power)."""
    from .chargers import state_plug, text_plug

    by_dev: dict[str, list[dict[str, Any]]] = {}
    for e in entities:
        if e.get("platform") in CHARGER_INTEGRATIONS and e.get("device_id") and not e.get("disabled_by"):
            by_dev.setdefault(e["device_id"], []).append(e)
    # Any other integration's device with a charger's status list (TOPAC EVE01 via Shelly, #195): a charger too
    status_devs = {e["device_id"] for e in entities if e.get("device_id") and not e.get("disabled_by")
                   and str(e.get("entity_id") or "").startswith("sensor.") and e.get("platform") not in CHARGER_INTEGRATIONS
                   and state_plug((states.get(e["entity_id"]) or {}).get("attributes") or {})}
    for e in entities:
        if e.get("device_id") in status_devs and not e.get("disabled_by"):
            by_dev.setdefault(e["device_id"], []).append(e)
    out = []
    for dev_id, ents in by_dev.items():
        ids = sorted(e["entity_id"] for e in ents if e["entity_id"] in states)
        a = lambda x: (states.get(x) or {}).get("attributes") or {}  # noqa: E731
        unit = lambda x: str(a(x).get("unit_of_measurement") or "").lower()  # noqa: E731
        powers = [x for x in ids if x.startswith("sensor.") and (a(x).get("device_class") == "power" or unit(x) in ("w", "kw"))
                  and not EXCLUDE.search(x) and not not_car_power(x)]
        power = next((x for x in powers if re.search(r"charg", x)), powers[0] if powers else None)
        plug = next((x for x in ids if x.startswith("binary_sensor.") and (a(x).get("device_class") == "plug" or CHARGER_PLUG.search(x))
                     and not CHARGER_NOT_PLUG.search(x)), None)
        if plug is None:
            lists = [x for x in ids if x.startswith("sensor.") and state_plug(a(x)) and not CHARGER_NOT_PLUG.search(x)]
            plug = next((x for x in lists if re.search(r"status|state", x)), lists[0] if lists else None)
        if plug is None:  # OCPP's status as text (#256): the connector's own first - the box's stays "Available"
            texts = [x for x in ids if text_plug(x, states.get(x))]
            plug = next((x for x in texts if "connector" in x), texts[0] if texts else None)
        if not power or not plug:
            continue
        session = next((x for x in ids if x.startswith("sensor.") and unit(x) in ("kwh", "wh") and CHARGER_SESSION.search(x)
                        and not re.search(r"total|lifetime|remaining", x)), None)
        soc = next((x for x in ids if x.startswith("sensor.") and unit(x) == "%" and CHARGER_SOC.search(x)), None)
        readys = [x for x in ids if x.startswith("sensor.") and a(x).get("device_class") == "timestamp" and CHARGER_READY.search(x)]
        ready = next((x for x in readys if "effective" in x), readys[0] if readys else None)
        d = devices.get(dev_id) or {}
        roles = {"ev_power": power, "ev_plug": plug, **({"ev_session": session} if session else {}), **({"ev_soc": soc} if soc else {}),
                 **({"ev_ready": ready} if ready else {})}
        out.append({"device_id": dev_id, "name": d.get("name_by_user") or d.get("name") or power, "platform": ents[0].get("platform"),
                    "roles": roles})
    return sorted(out, key=lambda c: str(c["name"]).lower())


def plausible(role: str, st: dict[str, Any]) -> bool:
    """A sensor the finder points at is only used when it looks like what the role needs (unit and value) - a wrong
    rule sent out by mistake can't hand a home a sensor that makes no sense."""
    a = st.get("attributes") or {}
    unit = str(a.get("unit_of_measurement") or "")
    try:
        val = float(st.get("state"))
    except (TypeError, ValueError):
        val = None
    if role in ("battery_soc", "ev_soc"):
        return unit == "%" and val is not None and 0 <= val <= 100
    if role in ("battery_power", "pv_power", "grid_power", "house_power", "ev_power"):
        lim = {"W": 100_000, "kW": 100}.get(unit)
        return lim is not None and val is not None and abs(val) <= lim and (role not in ("pv_power", "ev_power", "house_power") or val >= -lim * 0.01)
    if role == "solar_today":
        return unit in ("kWh", "Wh") and val is not None and val >= 0
    if role == "ev_plug":
        return st.get("state") in ("on", "off")
    return False


ROLES_FOUND_BY_FINDER = {"battery_power", "battery_soc", "pv_power", "grid_power", "house_power", "solar_today",
                         "ev_power", "ev_plug", "ev_soc"}
