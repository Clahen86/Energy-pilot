"""Telling an inverter and a charger what to do - the same few intents for every brand.

Battery intents:
- "normal": the house first; the battery covers the house and stores solar surplus (self-use)
- "hold": keep what is in the battery (no discharging); solar may still fill it
- "charge": charge from the grid now, at a power, up to a target level

Charger intents: "charge" at a current (A), or "stop".

Each brand is a profile: for each intent, which control to set to what. Controls are found on the inverter's own
entities by pattern (select.*work_mode_priority …), so one profile fits every installation of that integration.
A brand that isn't built in gets a profile the user makes in the panel: pick the control and value for each intent.

Values may use {min_soc}, {soc}, {target}, {rate} (% of max power), {power_w}, {charge_a} (the charge power in amps at the battery's voltage), {current}, {out_w} (the house plus the sale, SolPlanet) and {house_w} (the house's
use now - for a micro-inverter that is told how many watts to give, like EcoFlow PowerStream).

Models: one integration can cover inverter models that are controlled differently (Growatt SPH/SPA work with
"battery first" time slots, MIN/MOD TL-XH with a priority mode). A profile can name the models it is for ("models",
matched on the device's model in Home Assistant), and the profile for the model found is chosen.

Safety: every control a profile names is required, unless it is listed under "optional". If one is missing for an
intent, the engine won't control at all and says what is missing - never half a command.
"""

from __future__ import annotations

import functools
import re
from typing import Any

# step: (pattern on the entity id, service, value). Service: "select" | "number" | "on" | "off" | "press" | "<domain>.<service>"

# Growatt's "Allow Grid Charge" through SolaX Modbus: its entity id is "charger_switch" on newer versions (#282)
_GW_GRID = r"select\..*(allow_grid_charge|charger_switch)$"

# Off-grid inverters through ESPHome (Growatt SPF, SRNE HF, Voltronic/MPP via esphome-pipsolar, Effekta): every config
# names its priority selects its own way ("Output Prority" spelled so, "_0xe204" register suffixes) - tested on 7.
_SFX = r"(_0x[0-9a-f]+)?(_\d)?$"
_OUT = r"select\..*(output_(source_)?pri?ority|inverter_priority|source_priority_output)" + _SFX
_CHG = r"select\..*(charger?_(source_)?pri?ority|source_priority_charge|charge_source)" + _SFX
_CUR = r"number\..*(mains|ac|utility|grid|line)_charg\w*_current(_limit)?" + _SFX

# Fronius (Home Assistant's own integration, Modbus control): by the entity's id in English, or its translation key
_FR_CH = r"number\..*(battery_charge_power_limit|tk_battery_charge_power_limit)$"
_FR_DIS = r"number\..*(battery_discharge_power_limit|tk_battery_discharge_power_limit)$"
_FR_CH_ON = r"switch\..*(battery_charge_power_limiting|tk_battery_charge_power_limit_enabled)$"
_FR_DIS_ON = r"switch\..*(battery_discharge_power_limiting|tk_battery_discharge_power_limit_enabled)$"
_FR_GRID = r"switch\..*(battery_grid_charging|tk_battery_grid_charging)$"
# WChaMax, what both battery limits are a percentage of (HA 2026.12 "Battery power limit reference", #450) - not the
# battery size the owner typed: 51 % of 9 kW sent to a 40960 W reference let the battery charge at its full ~8 kW
_FR_REF = r"sensor\..*(battery_power_limit_reference|tk_battery_power_limit_reference)$"

# Sigenergy local Modbus: the Remote EMS switch itself ("Remote EMS (controlled by Home Assistant)") - not its "power
# limit global enable" beside it - and the ESS limits under their old and new names
_SOLIS_OVR = r"select\..*battery_control_override(_switch)?$"
_SIG_EMS = r"switch\..*remote_ems(_enable|_controlled_by_home_assistant)?$"
# (with or without "ess_": newer versions of the integration name them "Plant Max Charging Limit", #239)
_SIG_CH = r"number\..*(plant_|ess_)(max_charging_limit|maximum_charging_power_limit)$"
_SIG_DIS = r"number\..*(plant_|ess_)(max_discharging_limit|maximum_discharging_power_limit)$"
# Growatt MIN/TLX through growatt_server: Energy Pilot's own time segment (9 - the owner's 1-8 are left alone, #429).
# Off: "Load first" with a valid time pair, never enabled.
GROWATT_SEG = "growatt_server.update_time_segment"
GROWATT_SEG_ON = {"device_id": "{device_id}", "segment_id": 9, "start_time": "{lease_from}", "end_time": "{lease_to}", "enabled": True}
GROWATT_SEG_OFF = {"device_id": "{device_id}", "segment_id": 9, "batt_mode": "load_first", "start_time": "00:00", "end_time": "00:01",
                   "enabled": False}

# Deye via ESPHome: the global "Grid Charge" switch - not a time point's own (Lewa-Reka: "time_of_use_1_grid_charge")
PEAK_SHAVING = r"switch\..*grid_peak_shaving$"  # Deye's "Grid Peak Shaving": off while selling, put back after (#156)
_DEYE_GRID = r"switch\..*(?<![0-9]_)(grid_charge|battery_grid_charging)$"
# "Time Of Use" - "Time Of Use Enable" in other ESPHome configs for Deye, where each time point's "Charge Enable" is its
# grid charging and there is no switch for all of them (#175)
_DEYE_TOU = r"switch\..*time_of_use(_enable)?$"


def _sofar_passive(lo: str, hi: str) -> tuple:
    """Sofar's passive mode in one write: grid power 0, the battery between lo and hi W (positive = charging)."""
    return (r"number\..*passive_minimum_battery_power$", "s32_block",
            {"addr": 4487, "values": ["0", lo, hi],
             "entities": [r"number\..*passive_grid_power$", r"number\..*passive_minimum_battery_power$",
                          r"number\..*passive_maximum_battery_power$"]})

PROFILES: dict[str, dict[str, Any]] = {
    "growatt": {
        "name": "Growatt (SPH/SPA)",
        "match": r"growatt",
        "models": r"SPH|SPA",
        "tested": True,
        # SolarAssistant's own integration names them "inverters_1_…", without "growatt": its controls tell
        "platform": "solar_assistant",
        # "Load first" lets the battery follow the house. The free-mode rates decide how hard it may discharge and how
        # much of the sun it may take: discharge 100 % when it should cover the house, 0 % when it holds; the sun may
        # always fill it to 100 %. Slot 1 (battery first) is let go, or a stuck slot keeps the battery from discharging.
        "normal": [(r"select\..*work_mode_priority$", "select", "Load first"), (r"number\..*load_first_stop_discharge$", "number", "{min_soc}"),
                   (r"select\..*battery_first_grid_charge$", "select", "Disabled"),
                   (r"number\..*free_mode_discharge_rate$", "number", "100"), (r"number\..*free_mode_charge_rate$", "number", "100"),
                   (r"number\..*load_first_stop_charge$", "number", "100"), (r"switch\..*battery_first_slot_1_enabled$", "off", None),
                   (r"switch\..*grid_first_slot_1_enabled$", "off", None)],  # selling's all-day time slot off again
        "hold": [(r"select\..*work_mode_priority$", "select", "Load first"), (r"number\..*load_first_stop_discharge$", "number", "{soc}"),
                 (r"select\..*battery_first_grid_charge$", "select", "Disabled"),
                 (r"number\..*free_mode_discharge_rate$", "number", "0"), (r"number\..*free_mode_charge_rate$", "number", "100"),
                 (r"number\..*load_first_stop_charge$", "number", "100"), (r"switch\..*battery_first_slot_1_enabled$", "off", None),
                   (r"switch\..*grid_first_slot_1_enabled$", "off", None)],  # selling's all-day time slot off again
        "optional": [r"number\..*free_mode_discharge_rate$", r"number\..*free_mode_charge_rate$", r"number\..*load_first_stop_charge$",
                     r"switch\..*grid_first_slot_1_enabled$"],
        # The mode first and the time slot last: SolarAssistant writes "Battery first" as an all-day slot (00:00-23:59),
        # which then put over the slot just written (21 November).
        "charge": [(r"select\..*work_mode_priority$", "select", "Battery first"),
                   (r"number\..*battery_first_charge_rate$", "number", "{rate}"),
                   (r"number\..*battery_first_stop_charge$", "number", "{target}"), (r"select\..*battery_first_grid_charge$", "select", "Enabled"),
                   (r"switch\..*battery_first_slot_1_enabled$", "on", None), (r"select\..*battery_first_slot_1_start$", "select", "{lease_from}"),
                   (r"select\..*battery_first_slot_1_end$", "select", "{lease_to}")],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"select\..*work_mode_priority$", "select", "Grid first"),
                   (r"number\..*grid_first_discharge_rate$", "number", "{rate}"),
                   (r"number\..*grid_first_stop_discharge$", "number", "{target}"),
                   (r"switch\..*grid_first_slot_1_enabled$", "on", None),
                   (r"select\..*grid_first_slot_1_start$", "select", "{lease_from}"),
                   (r"select\..*grid_first_slot_1_end$", "select", "{lease_to}")],
    },
    "growatt_tlxh": {
        "name": "Growatt (MIN/MOD TL-XH)",
        "match": r"growatt",
        "models": r"TL-?XH|\bMIN\b|\bMOD\b|\bMID\b",
        "normal": [(r"select\..*(work_mode_priority|priority_mode|inverter_priority)$", "select", "Load first"),
                   (r"number\..*(load_first_stop_discharge|discharge_stop_soc)$", "number", "{min_soc}"),
                   (r"(select|switch)\..*(ac_charge|grid_charge).*$", "off", None),
                   (r"number\..*(grid_first_discharge_rate|discharge_power_rate)$", "number", "100"),
                   (r"number\..*(battery_first_charge_rate|charge_power_rate)$", "number", "100")],
        "hold": [(r"select\..*(work_mode_priority|priority_mode|inverter_priority)$", "select", "Load first"),
                 (r"number\..*(load_first_stop_discharge|discharge_stop_soc)$", "number", "{soc}"),
                 (r"(select|switch)\..*(ac_charge|grid_charge).*$", "off", None),
                 (r"number\..*(battery_first_charge_rate|charge_power_rate)$", "number", "100")],
        "charge": [(r"number\..*(battery_first_stop_charge|charge_stop_soc)$", "number", "{target}"),
                   (r"number\..*(battery_first_charge_rate|charge_power_rate)$", "number", "{rate}"),
                   (r"(select|switch)\..*(ac_charge|grid_charge).*$", "on", None),
                   (r"select\..*(work_mode_priority|priority_mode|inverter_priority)$", "select", "Battery first")],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"number\..*(grid_first_stop_discharge|discharge_stop_soc)$", "number", "{target}"),
                   (r"number\..*(grid_first_discharge_rate|discharge_power_rate)$", "number", "{rate}"),
                   (r"select\..*(work_mode_priority|priority_mode|inverter_priority)$", "select", "Grid first")],
        "optional": [r"number\..*(battery_first_charge_rate|charge_power_rate)$", r"number\..*(grid_first_discharge_rate|discharge_power_rate)$"],
    },
    # Deye hybrid (also Sunsynk-built) via the Solarman integration (davidrapan/ha-solarman). Deye works with six
    # "Time of Use" programmes; each has a battery level it won't go below and whether it may charge from the grid.
    # All six are set alike, so whichever programme is running does what the plan wants - no clock times are touched.
    "solarman": {
        "name": "Deye (Solarman)",
        "match": r"deye|solarman",
        "models": r"deye|SUN-\d+K-SG|sg0\dlp|sg0\dhp",
        "normal": [(r"select\..*time_of_use$", "select", "Week"), (r"switch\..*battery_grid_charging$", "grid", None)]
        + [(rf"number\..*program_{n}_soc$", "number", "{min_soc}") for n in range(1, 7)]
        + [(rf"select\..*program_{n}_charging$", "select", "Disabled") for n in range(1, 7)],
        "hold": [(r"select\..*time_of_use$", "select", "Week"), (r"switch\..*battery_grid_charging$", "grid", None)]
        # 1 % above the level now: a single-phase Deye (SG0*LP1) keeps discharging until it is *below* the programme's
        # SOC, so the level itself didn't hold it (#53) - the 3-phase ones hold at either
        + [(rf"number\..*program_{n}_soc$", "number", "{hold_soc}") for n in range(1, 7)]
        + [(rf"select\..*program_{n}_charging$", "select", "Disabled") for n in range(1, 7)],
        "charge": [(r"select\..*time_of_use$", "select", "Week"), (r"switch\..*battery_grid_charging$", "grid", None)]
        + [(rf"number\..*program_{n}_soc$", "number", "{target}") for n in range(1, 7)]
        + [(rf"select\..*program_{n}_charging$", "select", "Grid") for n in range(1, 7)]
        + [(r"number\..*battery_grid_charging_current$", "number", "{charge_a}")],
        # Selling from the battery (davidrapan/ha-solarman deye_hybrid): Work Mode "Export First", every programme
        # down to the target. The battery's selling power is each programme's own "Power" (its discharge limit), and
        # "Export Surplus Power" - the whole export, sun included - is opened to the export limit: a low battery
        # setpoint there capped the sun's surplus as well (#190).
        "export": [(r"select\..*time_of_use$", "select", "Week"), (r"switch\..*battery_grid_charging$", "grid", None)]
        + [(rf"number\..*program_{n}_soc$", "number", "{target}") for n in range(1, 7)]
        + [(rf"select\..*program_{n}_charging$", "select", "Disabled") for n in range(1, 7)]
        + [(rf"number\..*program_{n}_power$", "number", "{power_w}") for n in range(1, 7)]
        + [(r"number\..*export_surplus_power$", "number", "{sell_cap_w}"),
           (r"select\..*(?<!energy_pattern_)work_mode$", "select", "Export First"),
           (PEAK_SHAVING, "off", None)],  # peak shaving on stops the selling (#156)
        # The owner's own work mode (Zero Export To CT …), export power and peak shaving are put back after selling.
        "restore": [r"select\..*(?<!energy_pattern_)work_mode$", r"number\..*export_surplus_power$", PEAK_SHAVING]
        + [rf"number\..*program_{n}_power$" for n in range(1, 7)],
        # The grid charge current is limited to the planned power while charging; the owner's own is put back after.
        "restore_charge": [r"number\..*battery_grid_charging_current$"],
        "optional": [r"number\..*battery_grid_charging_current$", PEAK_SHAVING],
    },
    # Deye / Sunsynk through the Sunsynk add-on (kellerza/sunsynk, MQTT): the same six programmes as Solarman, named
    # "Prog1 capacity" / "Prog1 charge" (most set the prefix "ss_") - or, as Predbat's template names them,
    # "Prog1 charge option" / "Set SoC timezone1". "Use timer" on, every programme alike; charging
    # is the programme's "Allow Grid". No clock times are touched.
    "sunsynk": {
        "name": "Deye / Sunsynk (Sunsynk add-on)",
        "match": r"prog\d_(capacity|charge)(_option)?$|set_soc_timezone\d$",
        "normal": [(r"switch\..*(use_timer|prog_time_of_use_enabled)$", "on", None), (r"switch\..*grid_charge_enabled$", "grid", None)]
        + [(rf"number\..*(prog{n}_capacity|set_soc_timezone{n})$", "number", "{min_soc}") for n in range(1, 7)]
        + [(rf"select\..*prog{n}_charge(_option)?$", "select", "re:^allow gen$||^no grid$||^no grid") for n in range(1, 7)],
        # 1 % above the level now, as Solarman: a single-phase Deye discharges until it is below the programme's level
        "hold": [(r"switch\..*(use_timer|prog_time_of_use_enabled)$", "on", None), (r"switch\..*grid_charge_enabled$", "grid", None)]
        + [(rf"number\..*(prog{n}_capacity|set_soc_timezone{n})$", "number", "{hold_soc}") for n in range(1, 7)]
        + [(rf"select\..*prog{n}_charge(_option)?$", "select", "re:^allow gen$||^no grid$||^no grid") for n in range(1, 7)],
        "charge": [(r"switch\..*(use_timer|prog_time_of_use_enabled)$", "on", None), (r"switch\..*grid_charge_enabled$", "grid", None)]
        + [(rf"number\..*(prog{n}_capacity|set_soc_timezone{n})$", "number", "{target}") for n in range(1, 7)]
        + [(rf"select\..*prog{n}_charge(_option)?$", "select", "re:^allow grid") for n in range(1, 7)],
    },
    # Deye via ESPHome and local Modbus (klatremis/esphome-for-deye): the six "Time point" programmes, set alike.
    "deye_esphome": {
        "name": "Deye (ESPHome, local Modbus)",
        "match": r"deye|time_point_\d|time_of_use_\d_(soc|grid_charge)",
        "models": r"esphome|SG04LP3",
        "normal": [(_DEYE_TOU, "on", None), (_DEYE_GRID, "grid", None)]
        + [(rf"number\..*(time_point_{n}_capacity|time_of_use_{n}_soc)$", "number", "{min_soc}") for n in range(1, 7)]
        + [(rf"switch\..*(time_point_{n}_charge_enable|time_of_use_{n}_grid_charge)$", "off", None) for n in range(1, 7)],
        "hold": [(_DEYE_TOU, "on", None), (_DEYE_GRID, "grid", None)]
        + [(rf"number\..*(time_point_{n}_capacity|time_of_use_{n}_soc)$", "number", "{hold_soc}") for n in range(1, 7)]
        + [(rf"switch\..*(time_point_{n}_charge_enable|time_of_use_{n}_grid_charge)$", "off", None) for n in range(1, 7)],
        "charge": [(_DEYE_TOU, "on", None), (_DEYE_GRID, "grid", None)]
        + [(rf"number\..*(time_point_{n}_capacity|time_of_use_{n}_soc)$", "number", "{target}") for n in range(1, 7)]
        + [(rf"switch\..*(time_point_{n}_charge_enable|time_of_use_{n}_grid_charge)$", "on", None) for n in range(1, 7)]
        + [(r"number\..*maximum_battery_grid_charge_current$", "number", "{charge_a}")],
        # Selling (klatremis/esphome-for-deye): "Limit control mode" = "Selling first" with "Max Solar Sell Power",
        # every time point down to the target. The owner's own limit mode and sell power are put back after.
        "export": [(_DEYE_TOU, "on", None), (_DEYE_GRID, "grid", None)]
        + [(rf"number\..*(time_point_{n}_capacity|time_of_use_{n}_soc)$", "number", "{target}") for n in range(1, 7)]
        + [(rf"switch\..*(time_point_{n}_charge_enable|time_of_use_{n}_grid_charge)$", "off", None) for n in range(1, 7)]
        + [(r"switch\..*solar_sell$", "on", None),
           (r"number\..*max_(solar_)?sell_power$", "number", "{power_w}"),
           (r"select\..*(limit_control_mode|system_work_mode)$", "select", "re:^selling first$"),
           (PEAK_SHAVING, "off", None)],  # "Grid Peak Shaving" on stops the selling (#156)
        "restore": [r"select\..*(limit_control_mode|system_work_mode)$", r"number\..*max_(solar_)?sell_power$", r"switch\..*solar_sell$", PEAK_SHAVING],
        "restore_charge": [r"number\..*maximum_battery_grid_charge_current$"],
        "optional": [_DEYE_GRID, r"switch\..*solar_sell$", r"number\..*maximum_battery_grid_charge_current$", PEAK_SHAVING],
    },
    # EcoFlow STREAM through EcoFlow's own local Modbus integration (ha_ecoflow_official): a "control point" picks what
    # its target power steers - "none" hands back to EcoFlow's own EMS, "battery_point" makes the battery's target
    # power apply (+ charges, - discharges; 0 keeps it still, sun included). Holding is the EMS with discharging
    # limited to 0, so the sun may still fill it. Checked in the integration's source and EcoFlow's local API catalog.
    "ecoflow_official": {
        "name": "EcoFlow STREAM (EcoFlow's local integration)",
        "match": r"s3_control_point$|s3_battery_target_power$",
        "source": "integration",
        "platform": "ha_ecoflow_official",
        "normal": [(r"number\..*s3_battery_discharge_power_limit$", "number", "{max_power_w}"),
                   (r"select\..*s3_control_point$", "select", "re:^none$")],
        "hold": [(r"number\..*s3_battery_discharge_power_limit$", "number", "0"),
                 (r"select\..*s3_control_point$", "select", "re:^none$")],
        "charge": [(r"number\..*s3_battery_discharge_power_limit$", "number", "{max_power_w}"),
                   (r"number\..*s3_battery_target_power$", "number", "{power_w}"),
                   (r"select\..*s3_control_point$", "select", "re:^battery_point$")],
        "export": [(r"number\..*s3_battery_discharge_power_limit$", "number", "{max_power_w}"),
                   (r"number\..*s3_battery_target_power$", "number", "-{power_w}"),
                   (r"select\..*s3_control_point$", "select", "re:^battery_point$")],
    },
    # Sofar hybrid (HYD, ESI …) via Solarman (sofar_g3hyd definition). Normal is "Self Use"; hold and charge use
    # "Passive", where the battery's power is kept between a minimum and a maximum (positive = charging):
    # hold = 0 … max (no discharging, the sun may still fill it), charge = exactly the planned power.
    "sofar": {
        "name": "Sofar (Solarman)",
        "match": r"sofar|storage_control_mode",
        "models": r"sofar|\bHYD\b|\bESI\b",
        "normal": [(r"select\..*storage_control_mode$", "select", "Self Use")],
        # Passive first, then the powers: an ESI takes them only once it is in Passive (davidrapan/ha-solarman
        # #1229), and a G3 in Self Use refuses the passive block outright ("Function code is not an allowable action",
        # #298 - the test passed only because it already was in Passive). The mode is given a moment to settle
        # (control.SETTLE_S). The grid power and the battery's min and max are one block (4487-4492): a G3 refuses
        # them written one by one ("Illegal data address") - so they go in one write, as Solarman's own example does.
        "hold": [(r"select\..*storage_control_mode$", "select", "Passive"),
                 _sofar_passive("0", "{max_charge_w}")],
        "charge": [(r"select\..*storage_control_mode$", "select", "Passive"),
                   _sofar_passive("{power_w}", "{power_w}")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"select\..*storage_control_mode$", "select", "Passive"),
                   _sofar_passive("-{power_w}", "-{power_w}")],
    },


    # Sofar HYD-ES / ME 3000-SP (= ZCS Azzurro 3000SP) through davidrapan/ha-solarman's sofar_hybrid: no passive power
    # controls, only "Work Mode" (register 0x1200: Auto / Time of Use / Timed / Passive / Peak Shaving) and one timed
    # charge and discharge window with its power (max 3000 W). A grid charge is a timed charge window over the plan's
    # block (it ends by itself); hold is Timed with both windows parked at 0 W. Not yet tested on a real inverter - the
    # self-test shows whether Timed with parked windows really stands still on this firmware. Should the inverter
    # refuse the seven registers in one write, they are written one by one, the mode last (control._split).
    "sofar_me": {
        "name": "Sofar ME 3000-SP / HYD-ES / ZCS 3000SP (Solarman)",
        "match": r"timed_charge_power|timed_discharge_power",
        "models": r"sofar|zcs|azzurro|\bME ?3000|HYD.*ES",
        # Normal is the inverter's own Auto: the timed windows Energy Pilot left are ignored there.
        "normal": [(r"select\..*(?<!energy_pattern_)work_mode$", "select", "Auto")],
        # A window not in use is parked: a minute far from now at 0 W. Start = end (00:00-00:00) is refused by the
        # ME 3000-SP ("not an allowable value", #79) - and with it the whole write.
        "hold": [(r"number\..*timed_charge_power$", "number", "0"),
                 (r"number\..*timed_discharge_power$", "number", "0"),
                 (r"time\..*timed_charge_start$", "time", "{park1_from}"), (r"time\..*timed_charge_end$", "time", "{park1_to}"),
                 (r"time\..*timed_discharge_start$", "time", "{park2_from}"), (r"time\..*timed_discharge_end$", "time", "{park2_to}"),
                 (r"select\..*(?<!energy_pattern_)work_mode$", "select", "Timed")],
        # The windows first, then the powers, the mode last: an inverter already in Timed never charges at a new
        # power in an old window, and no discharge window or power is left over from before.
        "charge": [(r"number\..*timed_discharge_power$", "number", "0"),
                   (r"time\..*timed_discharge_start$", "time", "{park2_from}"), (r"time\..*timed_discharge_end$", "time", "{park2_to}"),
                   # the lease: within today, around now, and it runs out by itself
                   (r"time\..*timed_charge_start$", "time", "{lease_from}"), (r"time\..*timed_charge_end$", "time", "{lease_to}"),
                   (r"number\..*timed_charge_power$", "number", "{power_w}"),
                   (r"select\..*(?<!energy_pattern_)work_mode$", "select", "Timed")],
        # Holding while the sun is sold: Passive mode (register 4608 = 3). Without commands the inverter stands by:
        # the battery neither charges nor discharges, the sun covers the house and the rest goes to the grid (tested
        # by an owner, #85) - in Timed at 0 W the sun still charged the battery.
        "hold_sun": [(r"select\..*(?<!energy_pattern_)work_mode$", "select", "Passive")],
    },
    # Sigenergy through sigenergy2mqtt (seud0nym): its limits only take a value once the mode is a Command mode (it
    # refuses them before), so the mode goes first; limits in kW. Holding: its PV-first discharge at 0 kW - the sun
    # covers the house and the rest goes out, the battery stays as it is.
    "sigen_mqtt": {
        "name": "Sigenergy (sigenergy2mqtt)",
        "match": r"sigen|plant_remote_ems",
        "source": "integration",
        # the limits back to full: hold left discharging at 0, and normal kept it (seen in evcc's comparison)
        "normal": [(r"switch\..*_plant_remote_ems$", "on", None),
                   (r"number\..*_plant_max_discharging_limit$", "number", "{max_power_kw}"),
                   (r"number\..*_plant_max_charging_limit$", "number", "{max_charge_kw}"),
                   (r"select\..*_plant_remote_ems_control_mode$", "select", "Maximum Self-consumption (Default)")],
        # Hold: its own self-consumption with discharging limited to 0 - the sun may still charge it. "Command
        # Discharging (PV first)" sent the battery to the grid at full power: the discharge limit didn't hold in that
        # mode (#372, 5 kW exported). The mode first, then its limits (as in 1.0.2): self-consumption never sends
        # the battery to the grid, so the moment before the limit is safe.
        "hold": [(r"switch\..*_plant_remote_ems$", "on", None),
                 (r"select\..*_plant_remote_ems_control_mode$", "select", "Maximum Self-consumption (Default)"),
                 (r"number\..*_plant_max_discharging_limit$", "number", "0"),
                 (r"number\..*_plant_max_charging_limit$", "number", "{max_charge_kw}")],
        "charge": [(r"switch\..*_plant_remote_ems$", "on", None),
                   (r"select\..*_plant_remote_ems_control_mode$", "select", "Command Charging (Consume power from the grid first)"),
                   (r"number\..*_plant_max_charging_limit$", "number", "{power_kw}")],
        "export": [(r"switch\..*_plant_remote_ems$", "on", None),
                   (r"select\..*_plant_remote_ems_control_mode$", "select", "Command Discharging (Output power from the battery first)"),
                   (r"number\..*_plant_max_discharging_limit$", "number", "{power_kw}")],
    },
    # Sigenergy (TypQxQ/Sigenergy-Local-Modbus): Remote EMS on, then its control mode; limits in kW. Newer installs
    # name the limits "ess_maximum_…_power_limit" (the same controls; the integration's own keys match them too).
    "sigen": {
        "name": "Sigenergy (local Modbus)",
        # Its battery power counts charging as minus: found by itself in three homes (#290) - the start value until
        # the home's own learning or the user's choice says otherwise
        "battery_sign": -1,
        # The discharge limit is what holds (it is off by default in the integration: then the app says to turn it on)
        "optional": [_SIG_CH],
        "match": r"sigen",
        "source": "integration",
        "normal": [(_SIG_EMS, "on", None), (_SIG_DIS, "number", "{max_power_kw}"), (_SIG_CH, "number", "{max_charge_kw}"),
                   (r"select\..*remote_ems_control_mode$", "select", "Maximum Self Consumption")],
        # Hold: its own self-consumption with discharging limited to 0 - the sun may still charge it. "Command
        # Charging (PV First)" is a grid charge (Predbat's Charging maps to it), and a discharge cut-off above the level
        # makes it import from the grid to reach it (a Sigenergy firmware bug Predbat documents).
        "hold": [(_SIG_EMS, "on", None), (r"select\..*remote_ems_control_mode$", "select", "Maximum Self Consumption"),
                 (_SIG_DIS, "number", "0"), (_SIG_CH, "number", "{max_charge_kw}")],
        "charge": [(_SIG_EMS, "on", None), (r"select\..*remote_ems_control_mode$", "select", "Command Charging (Grid First)"),
                   (_SIG_CH, "number", "{power_kw}")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(_SIG_EMS, "on", None), (r"select\..*remote_ems_control_mode$", "select", "Command Discharging (ESS First)"),
                   (_SIG_DIS, "number", "{power_kw}")],
    },
    # Sofar via SolaX Modbus (wills106): "Energy Storage Mode" and its passive mode battery power min/max.
    "sofar_solax": {
        "name": "Sofar (SolaX Modbus)",
        "match": r"sofar|energy_storage_mode",
        "source": "integration",
        "normal": [(r"select\..*energy_storage_mode$", "select", "Self Use")],
        "hold": [(r"number\..*passive_(mode_battery_power_min|minimum_battery_power)$", "number", "0"),
                 (r"number\..*passive_(mode_battery_power_max|maximum_battery_power)$", "number", "{max_charge_w}"),
                 (r"number\..*passive_(mode|desired)_grid_power$", "number", "0"),
                 (r"select\..*energy_storage_mode$", "select", "Passive Mode"), (r"button\..*passive_(mode_battery_charge_discharge|update_battery_charge_?discharge)$", "press", None)],
        "charge": [(r"number\..*passive_(mode_battery_power_max|maximum_battery_power)$", "number", "{power_w}"),
                   (r"number\..*passive_(mode_battery_power_min|minimum_battery_power)$", "number", "{power_w}"),
                   (r"number\..*passive_(mode|desired)_grid_power$", "number", "0"),
                 (r"select\..*energy_storage_mode$", "select", "Passive Mode"), (r"button\..*passive_(mode_battery_charge_discharge|update_battery_charge_?discharge)$", "press", None)],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"number\..*passive_(mode_battery_power_min|minimum_battery_power)$", "number", "-{power_w}"),
                   (r"number\..*passive_(mode_battery_power_max|maximum_battery_power)$", "number", "-{power_w}"),
                   (r"number\..*passive_(mode|desired)_grid_power$", "number", "0"),
                 (r"select\..*energy_storage_mode$", "select", "Passive Mode"), (r"button\..*passive_(mode_battery_charge_discharge|update_battery_charge_?discharge)$", "press", None)],
        # The numbers are kept in SolaX Modbus until "Passive: Update Battery Charge/Discharge" sends them to 0x1187
        "optional": [r"number\..*passive_(mode|desired)_grid_power$"],
    },
    # Tesla Powerwall (Teslemetry / Tesla Fleet): charging is done by raising the backup reserve with grid charging
    # allowed; hold keeps the reserve at today's level.
    "tesla": {
        "name": "Tesla Powerwall (Teslemetry / Fleet)",
        "match": r"powerwall|backup_reserve",
        "steered_by": ("teslemetry", "tesla_fleet", "tessie"),  # read through the local Powerwall integration, steered here (#149)
        "source": "integration",
        "normal": [(r"switch\..*(allow_charging_from_grid|grid_charging)$", "off", None), (r"number\..*backup_reserve(_percent)?$", "number", "{min_soc}"),
                   (r"select\..*(operation_mode|default_real_mode)$", "select", "self_consumption")],
        # Hold: the reserve at the level rounded down, and grid charging off - a Powerwall charges from the grid up to a
        # reserve above its level (Predbat, "How Predbat holds a Powerwall").
        # (Firmware 25.18.4 on takes a reserve of 0-80 % or 100 % only - held at most at 80, never 100: a reserve
        # above the level is filled from the grid. A charge target above 80 is 100, the plan stops it at its level.)
        "hold": [(r"switch\..*(allow_charging_from_grid|grid_charging)$", "off", None), (r"number\..*backup_reserve(_percent)?$", "number", "{pw_hold}"),
                 (r"select\..*(operation_mode|default_real_mode)$", "select", "self_consumption")],
        "charge": [(r"switch\..*(allow_charging_from_grid|grid_charging)$", "on", None), (r"number\..*backup_reserve(_percent)?$", "number", "{pw_target}"),
                   (r"select\..*(operation_mode|default_real_mode)$", "select", "self_consumption")],
        "optional": [r"select\..*(operation_mode|default_real_mode)$"],
        # A Powerwall keeps its reserve and grid charging until told otherwise: the integration in Home Assistant puts
        # it back to normal should Energy Pilot stop (control.fallback)
        "guard": True,
    },
    # Enphase IQ Battery (Envoy, built-in integration): storage mode, reserve level and "Charge from grid".
    "enphase_envoy": {
        "name": "Enphase IQ Battery (Envoy)",
        "match": r"enpower|enphase|envoy",
        "source": "integration",
        "normal": [(r"switch\..*charge_from_grid$", "off", None), (r"number\..*reserve.*(level|soc)$", "number", "{min_soc}"),
                   (r"select\..*storage_mode$", "select", "self_consumption")],
        "hold": [(r"switch\..*charge_from_grid$", "off", None), (r"number\..*reserve.*(level|soc)$", "number", "{soc_floor}"),
                 (r"select\..*storage_mode$", "select", "self_consumption")],
        "charge": [(r"switch\..*charge_from_grid$", "on", None), (r"number\..*reserve.*(level|soc)$", "number", "{target}"),
                   (r"select\..*storage_mode$", "select", "self_consumption")],
        "optional": [r"select\..*storage_mode$"],
        "guard": True,  # (keeps "Charge from grid" and its reserve until told otherwise - as the Powerwall)
    },
    # Victron ESS (GX via Modbus). The grid setpoint is left alone, so the owner's own setting stays.
    "victron": {
        "name": "Victron (ESS)",
        "match": r"victron|\bess_",
        # Victron's ESS settings go back to their defaults after about 10 minutes when set from Home Assistant
        # (a user saw it), so they are sent again every 4 minutes.
        "reassert_s": 240,
        "resets_itself": True,
        # The ESS controls often sit on another device than the battery level (Victron MQTT's "ESS" device, the level
        # from the GX device) - their names are distinctive, so they're looked for everywhere.
        "anywhere": True,
        "models": r"victron|multiplus|quattro|cerbo|venus|gx device|\bgx\b",
        "normal": [(r"switch\..*ess_force_charge$", "off", None),
                   (r"number\..*ess_maximum_discharge_power$", "number", "{max_power_w}"),
                   (r"number\..*ess_maximum_charge_power$", "number", "{max_charge_w}"),
                   (r"switch\..*ess_disable_charge$", "off", None)],
        "hold": [(r"switch\..*ess_force_charge$", "off", None),
                 (r"number\..*ess_maximum_discharge_power$", "number", "0"),
                 (r"number\..*ess_maximum_charge_power$", "number", "{max_charge_w}"),
                 (r"switch\..*ess_disable_charge$", "off", None)],
        "optional": [r"number\..*ess_maximum_charge_power$", r"switch\..*ess_disable_charge$"],
        "charge": [(r"number\..*ess_maximum_charge_power$", "number", "{power_w}"),
                   (r"switch\..*ess_force_charge$", "on", None)],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"switch\..*ess_force_charge$", "off", None),
                   (r"number\..*ess_maximum_discharge_power$", "number", "{max_power_w}"),
                   (r"number\..*(grid_set_?point|acpowersetpoint)$", "number", "-{export_w}")],
        # The owner's own grid setpoint is remembered before selling and put back after.
        "restore": [r"number\..*(grid_set_?point|acpowersetpoint)$"],
    },
    # Victron through Home Assistant's own Victron GX integration (victron_gx: gx_device_* names) - checked against
    # Predbat's Victron route B and a user's own working setup (self-test passed): ESS mode "Optimised without
    # BatteryLife" (with BatteryLife the Cerbo keeps a moving SoC limit of its own), hold by the inverter power limit 0,
    # charge by "Keep batteries charged" at the charge power limit, sell by a negative grid setpoint.
    # Dynamic ESS must be off, or two optimisers fight over the same settings.
    "victron_ha": {
        "name": "Victron (Home Assistant's Victron GX)",
        "match": r"gx_device_ess|system_ess_batterylife_state",
        "models": r"victron|multiplus|quattro|cerbo|venus|gx device|\bgx\b",
        "anywhere": True,
        "reassert_s": 240,
        "normal": [(r"select\..*(gx_device_ess_mode|system_ess_batterylife_state)$", "select", "optimized_no_battery_life"),
                   (r"number\..*(gx_device_ess_max_inverter_power_limit|system_ess_max_inverter_power_limit)$", "number", "{max_power_w}"),
                   (r"number\..*(gx_device_ess_max_charge_power_limit|system_ess_max_charge_power)$", "number", "{max_charge_w}")],
        "hold": [(r"select\..*(gx_device_ess_mode|system_ess_batterylife_state)$", "select", "optimized_no_battery_life"),
                 (r"number\..*(gx_device_ess_max_inverter_power_limit|system_ess_max_inverter_power_limit)$", "number", "0"),
                 (r"number\..*(gx_device_ess_max_charge_power_limit|system_ess_max_charge_power)$", "number", "{max_charge_w}")],
        "charge": [(r"number\..*(gx_device_ess_max_charge_power_limit|system_ess_max_charge_power)$", "number", "{power_w}"),
                   (r"select\..*(gx_device_ess_mode|system_ess_batterylife_state)$", "select", "keep_batteries_charged")],
        # Selling from the battery (only when the user turns it on): the grid setpoint below zero.
        "export": [(r"select\..*(gx_device_ess_mode|system_ess_batterylife_state)$", "select", "optimized_no_battery_life"),
                   (r"number\..*(gx_device_ess_max_inverter_power_limit|system_ess_max_inverter_power_limit)$", "number", "{max_power_w}"),
                   (r"number\..*(gx_device_ac_power_setpoint|system_ac_power_set_point)$", "number", "-{export_w}")],
        "restore": [r"number\..*(gx_device_ac_power_setpoint|system_ac_power_set_point)$"],
    },
    # Megarevo (R-series hybrid) through SolarAssistant's MQTT: the inverter's own "Work mode" - Self Consumption,
    # Peak Shift or Battery Priority (Megarevo's manual). SolarAssistant shows only the discharge slots of Peak Shift,
    # not when to charge, so it can't be told to buy from the grid: the plan never does. The option names are matched
    # loosely ("Self consume" / "Self Consumption").
    "megarevo": {
        "name": "Megarevo (SolarAssistant)",
        "match": r"megarevo",
        "models": r"megarevo",
        "grid_charge": False,
        "normal": [(r"select\..*work_mode$", "select", "re:self.?consum")],
        "hold": [(r"select\..*work_mode$", "select", "re:batt?e?r?y?.?prior")],
        "charge": [(r"select\..*work_mode$", "select", "re:self.?consum")],
    },
    # EcoFlow PowerStream (EcoFlow Cloud integration): a micro-inverter that gives the house the watts it is told
    # ("custom load"), from a Delta/River power station. It can't charge from the grid - that's the station's own AC
    # charging - so the plan never buys for the battery with this profile.
    "ecoflow": {
        "name": "EcoFlow PowerStream",
        "match": r"powerstream|ecoflow",
        "platform": "ecoflow_cloud",  # a PowerStream named "Balkon" has neither word in its entities
        "models": r"powerstream|ecoflow",
        "grid_charge": False,
        "normal": [(r"number\..*custom_load_power.*$", "number", "{house_w}"),
                   (r"number\..*min_discharge_level$", "number", "{min_soc}"), (r"number\..*max_charge_level$", "number", "100")],
        "hold": [(r"number\..*custom_load_power.*$", "number", "0"),
                 (r"number\..*min_discharge_level$", "number", "{soc}"), (r"number\..*max_charge_level$", "number", "100")],
        "optional": [r"number\..*max_charge_level$"],
        "charge": [(r"number\..*custom_load_power.*$", "number", "0"),
                   (r"number\..*max_charge_level$", "number", "{target}")],
        # Selling: a custom load above what the house uses - the rest goes out on the grid (at most 800 W, and only
        # where feed-in is allowed). Normal sets it back to the house.
        "export": [(r"number\..*custom_load_power.*$", "number", "{power_w}")],
    },
    # Huawei (wlcrs/huawei_solar): "Working Mode" (newer versions: "maximise_self_consumption", older: the label
    # "Maximise self consumption" - the control's own option is picked), maximum discharging power, and the
    # forcible_charge_soc service (needs the battery's device_id); "Stop forcible charge" ends a charge.
    "huawei_solar": {
        "name": "Huawei SUN2000 / LUNA2000",
        "match": r"huawei|sun2000|luna|batteries_",
        "source": "integration",
        # A forcible charge is ended by the integration's service, as Predbat does - the "Stop forcible charge" button
        # can be missing or disabled, and then a charge from the grid ran on into the dear hours.
        "normal": [("huawei_solar.stop_forcible_charge", "service", {"device_id": "{device_id}"}),
                   (r"select\..*(?<!emma_)working_mode(_settings)?$", "select", "re:maximi[sz]e.?self.?consum"),
                   (r"number\..*maximum_discharging_power$", "number", "{max_power_w}"),
                   (r"number\..*maximum_charging_power$", "number", "{max_charge_w}")],
        "hold": [("huawei_solar.stop_forcible_charge", "service", {"device_id": "{device_id}"}),
                 (r"select\..*(?<!emma_)working_mode(_settings)?$", "select", "re:maximi[sz]e.?self.?consum"),
                 (r"number\..*maximum_discharging_power$", "number", "0"),
                 (r"number\..*maximum_charging_power$", "number", "{max_charge_w}")],
        # A forcible charge only takes power from the grid when "Charge from grid" is on (its wiki; services.py writes
        # only the charge itself) - with little sun it got nothing (self-test). The grid charge cut-off and power can
        # block it too. All three are the owner's: remembered before, put back after (restore_charge).
        "charge": [(r"switch\..*(charge_from_grid|storage_charge_from_grid_function)$", "on", None),
                   (r"number\..*(grid_charge_cutoff_soc|storage_grid_charge_cutoff_state_of_charge)$", "number", "100"),
                   (r"number\..*(grid_charge_maximum_power|storage_power_of_charge_from_grid)$", "number", "{power_w}"),
                   (r"number\..*maximum_discharging_power$", "number", "{max_power_w}"),
                   ("huawei_solar.forcible_charge_soc", "service", {"device_id": "{device_id}", "target_soc": "{target}", "power": "{power_w}"})],
        "restore_charge": [r"switch\..*(charge_from_grid|storage_charge_from_grid_function)$", r"number\..*(grid_charge_cutoff_soc|storage_grid_charge_cutoff_state_of_charge)$", r"number\..*(grid_charge_maximum_power|storage_power_of_charge_from_grid)$"],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"number\..*maximum_discharging_power$", "number", "{max_power_w}"),
                   ("huawei_solar.forcible_discharge_soc", "service", {"device_id": "{device_id}", "target_soc": "{target}", "power": "{power_w}"})],
        "optional": [r"number\..*maximum_charging_power$", r"select\..*(?<!emma_)working_mode(_settings)?$",
                     r"switch\..*(charge_from_grid|storage_charge_from_grid_function)$", r"number\..*(grid_charge_cutoff_soc|storage_grid_charge_cutoff_state_of_charge)$", r"number\..*(grid_charge_maximum_power|storage_power_of_charge_from_grid)$"],
        # Behind an EMMA the EMMA runs the battery: the integration lets through only "charge to a level" and "stop"
        # (wlcrs/huawei_solar #1513, tested in "maximum self-consumption"). Writing the inverter's own working mode,
        # limits or grid-charge settings beside it left the inverter stuck in a forcible charge until it was restarted
        # (#269, #271, #273) - so nothing else, and no hold or selling: hold is the EMMA's own self-consumption.
        "behind_emma": {"detect": r"^select\..*emma_ess_control_mode$", "mode_ok": r"max\w*.?self.?consum",
                        # By the EMMA's own TOU plan, as the Huawei integration says to behind an EMMA (#278): it keeps
                        # the owner's limits (the grid-charge cap, the 95 % cut-off) and lets the sun charge on top. One
                        # charge period for the plan's charging block, today only - written once, and it ends by
                        # itself. Hold: TOU with no period now - the battery keeps its power, only the sun charges it
                        # (a 1-minute period at midnight, as TOU needs one). Normal: maximum self-consumption.
                        "charge": [("huawei_solar.set_tou_periods", "service", {"device_id": "{emma_device}", "periods": "{tou_charge}"}),
                                   (r"^select\..*emma_ess_control_mode$", "select", "re:time.?of.?use")],
                        "hold": [("huawei_solar.set_tou_periods", "service", {"device_id": "{emma_device}", "periods": "{tou_hold}"}),
                                 (r"^select\..*emma_ess_control_mode$", "select", "re:time.?of.?use")],
                        # Normal: Energy Pilot's charge period cleared first (only the minute at midnight left), then
                        # maximum self-consumption - a period left in the plan charged from the grid at full power each
                        # week once the EMMA was put back on TOU, through restarts too (#278)
                        "normal": [("huawei_solar.set_tou_periods", "service", {"device_id": "{emma_device}", "periods": "{tou_hold}"}),
                                   (r"^select\..*emma_ess_control_mode$", "select", r"re:max\w*.?self.?consum")],
                        # The TOU refused (an older integration without it for the EMMA): a timed charge instead, 20
                        # minutes at a time and renewed - the inverter's own timer ends it ("stop" isn't obeyed, #278)
                        "force": {"reassert_s": 600,
                                  "charge": [("huawei_solar.forcible_charge", "service", {"device_id": "{device_id}", "duration": "{emma_min}", "power": "{power_w}"})],
                                  "hold": [("huawei_solar.stop_forcible_charge", "service", {"device_id": "{device_id}"})],
                                  "normal": [("huawei_solar.stop_forcible_charge", "service", {"device_id": "{device_id}"}),
                                             (r"^select\..*emma_ess_control_mode$", "select", r"re:max\w*.?self.?consum")]}},
    },
    # SolPlanet / AISWEI (zbigniewmotyka/home-assistant-solplanet, local API): by the battery's own entities only - the
    # schedule services aren't in every version (#277: "solplanet.set_schedule_slot" missing, and the self-test went
    # to the inverter's device looking for it). Charge: "Reserve power mode" holds the battery at its "SOC min" and
    # charges it there from the grid - SOC min at the target, SOC max above it (it must stay higher), as the owner's
    # own working script did. Hold: self-consumption with SOC min at its level now. Normal: SOC min back to the minimum.
    "solplanet": {
        "name": "SolPlanet / AISWEI (local API)",
        "match": r"schedule_input_power|schedule_output_power|ai_hb",
        "tested": True,  # hold, charge, export and normal passed on a real Ai-HB G2 (#339, 22 December)
        "platform": "solplanet",
        "source": "integration",
        "reassert_s": 1800,
        "normal": [(r"number\..*soc_min$", "number", "{min_soc}"), (r"number\..*soc_max$", "number", "100"),
                   (r"select\..*work_mode$", "select", "re:self.?consumption")],
        # Hold: its lowest level at the battery's level - but under 100: soc_min 100 with soc_max 100 is refused ("must be
        # lower"), the hold failed and the full battery charged the car in self-consumption (#391)
        "hold": [(r"number\..*soc_max$", "number", "100"), (r"number\..*soc_min$", "number", "{soc_floor_below_full}"),
                 (r"select\..*work_mode$", "select", "re:self.?consumption")],
        "charge": [(r"number\..*soc_max$", "number", "100"), (r"number\..*soc_min$", "number", "{target_below_full}"),
                   (r"select\..*work_mode$", "select", "re:reserve")],
        # Selling (calvinbui/home-assistant-solplanet, its wiki's "Export up to X watts" - confirmed at 1.4 kW out, #277):
        # today's schedule replaced by one discharge slot from now (2 hours, it ends by itself) at the planned power,
        # in "Custom mode" - not "Time of use mode", which never sent anything out. Only with that integration.
        # Sent to its schedule sensor (binary_sensor.*_schedule_configured), the target the service is made for. In the
        # owner's own working order (#277): the old schedule cleared, "Schedule Output Power" set, the discharge slot,
        # and "Custom mode" last - one discharge slot with "pout" alone sold nothing in the self-test.
        # Its lowest level first: a hold or a charge before leaves it at the battery's level, and then nothing may go
        # out at all (#293: 0 W at 75 % with soc_min 76 % after the self-test's charge)
        "export": [(r"number\..*soc_max$", "number", "100"), (r"number\..*soc_min$", "number", "{target}"),
                   ("solplanet.clear_schedule", "service", {"entity_id": "{sp_sensor}", "day": "all"}),
                   (r"number\..*schedule_output_power$", "number", "{out_w}"),
                   ("solplanet.set_schedule_slots", "service", {"entity_id": "{sp_sensor}", "day": "{sp_day}", "start_hour": "{sp_h}",
                                                               "start_minute": "{sp_m}", "duration": "{sp_dur}", "mode": "discharge"}),
                   (r"select\..*work_mode$", "select", "re:custom")],
        # Charging at the planned power (test, setting sp_charge_limited, #369): "Reserve power mode" charges at the
        # inverter's full power (9 kW against an owner's 5 kW limit) - the same way as selling instead: today's schedule
        # replaced by one charge slot from now (it ends by itself) at "Schedule Input Power", in "Custom mode".
        "charge_limited": [(r"number\..*soc_max$", "number", "{target_below_full}"), (r"number\..*soc_min$", "number", "{min_soc}"),
                           ("solplanet.clear_schedule", "service", {"entity_id": "{sp_sensor}", "day": "all"}),
                           (r"number\..*schedule_input_power$", "number", "{power_w}"),
                           ("solplanet.set_schedule_slots", "service", {"entity_id": "{sp_sensor}", "day": "{sp_day}", "start_hour": "{sp_h}",
                                                                       "start_minute": "{sp_m}", "duration": "{sp_dur}", "mode": "charge"}),
                           (r"select\..*work_mode$", "select", "re:custom")],
        "optional": ["solplanet.clear_schedule", "solplanet.set_schedule_slots"],
        "no_alternatives": ["export"],  # the self-test tries no other mode for selling (#289)
    },
    # Hanchu ESS through the hanchuess integration (#286): changes are staged and only reach the battery after its
    # "Confirm write" button - pressed last. Normal and hold in Self-consumption (hold: its lowest level raised to
    # now); charging and selling in User-defined with slot 1 from now (a lease: it runs out by itself), the other
    # slots parked, so nothing another app left in them runs on.
    "hanchu": {
        "name": "Hanchu ESS (hanchuess)",
        "match": r"confirm_write|grid_to_battery_charge_maximum",
        "platform": "hanchuess",
        "normal": [(r"number\..*minimum_discharge_soc$", "number", "{min_soc}"), (r"number\..*maximum_charge_soc$", "number", "100"),
                   (r"select\..*work_mode$", "select", "re:self.?consumption"), (r"button\..*confirm_write$", "press", None)],
        "hold": [(r"number\..*minimum_discharge_soc$", "number", "{soc_floor}"), (r"number\..*maximum_charge_soc$", "number", "100"),
                 (r"select\..*work_mode$", "select", "re:self.?consumption"), (r"button\..*confirm_write$", "press", None)],
        "charge": [*[(rf"time\..*discharge_slot_{n}_start$", "time", "{park2_from}") for n in (1, 2, 3)],
                   *[(rf"time\..*discharge_slot_{n}_end$", "time", "{park2_to}") for n in (1, 2, 3)],
                   *[(rf"time\..*(?<!dis)charge_slot_{n}_start$", "time", "{park1_from}") for n in (2, 3)],
                   *[(rf"time\..*(?<!dis)charge_slot_{n}_end$", "time", "{park1_to}") for n in (2, 3)],
                   (r"time\..*(?<!dis)charge_slot_1_start$", "time", "{lease_from}"), (r"time\..*(?<!dis)charge_slot_1_end$", "time", "{lease_to}"),
                   (r"number\..*grid_to_battery_charge_maximum$", "number", "{target}"), (r"number\..*maximum_charge_soc$", "number", "100"),
                   (r"number\..*(?<!dis)charge_power_limit$", "number", "{power_w}"),
                   (r"select\..*work_mode$", "select", "re:user.?defined"), (r"button\..*confirm_write$", "press", None)],
        "export": [*[(rf"time\..*(?<!dis)charge_slot_{n}_start$", "time", "{park1_from}") for n in (1, 2, 3)],
                   *[(rf"time\..*(?<!dis)charge_slot_{n}_end$", "time", "{park1_to}") for n in (1, 2, 3)],
                   *[(rf"time\..*discharge_slot_{n}_start$", "time", "{park2_from}") for n in (2, 3)],
                   *[(rf"time\..*discharge_slot_{n}_end$", "time", "{park2_to}") for n in (2, 3)],
                   (r"time\..*discharge_slot_1_start$", "time", "{lease_from}"), (r"time\..*discharge_slot_1_end$", "time", "{lease_to}"),
                   (r"number\..*minimum_discharge_soc$", "number", "{target}"),
                   (r"number\..*discharge_power_limit$", "number", "{power_w}"),
                   (r"select\..*work_mode$", "select", "re:user.?defined"), (r"button\..*confirm_write$", "press", None)],
    },
    # SolaX Gen4+ by remote control (SolaX Modbus "Mode 1", as Predbat does): the planned power is used, and hold
    # ("Enabled No Discharge") lets the sun charge. Its remotecontrol_* entities are off by default in the integration
    # (enable them first). Picked by hand: the Manual Mode profile below passes the self-test in real use.
    "solax_modbus_rc": {
        "name": "SolaX Gen4+ (Modbus, remote control)",
        "match": r"remotecontrol_power_control",
        "source": "integration",
        "manual_only": True,
        "reassert_s": 1800,
        "keepalive": True,
        "normal": [(r"select\..*remotecontrol_power_control(_mode_[\d_]+)?$", "select", "Disabled"), (r"button\..*remotecontrol_trigger(_mode_[\d_]+)?$", "press", None)],
        "hold": [(r"number\..*remotecontrol_active_power(_mode_[\d_]+)?$", "number", "0"), (r"number\..*remotecontrol_duration(_mode_[\d_]+)?$", "number", "60"),
                 (r"number\..*remotecontrol_autorepeat_duration(_mode_[\d_]+)?$", "number", "3600"),
                 (r"select\..*remotecontrol_power_control(_mode_[\d_]+)?$", "select", "Enabled No Discharge"), (r"button\..*remotecontrol_trigger(_mode_[\d_]+)?$", "press", None)],
        "charge": [(r"number\..*remotecontrol_active_power(_mode_[\d_]+)?$", "number", "{power_w}"), (r"number\..*remotecontrol_duration(_mode_[\d_]+)?$", "number", "60"),
                   (r"number\..*remotecontrol_autorepeat_duration(_mode_[\d_]+)?$", "number", "3600"),
                   (r"select\..*remotecontrol_power_control(_mode_[\d_]+)?$", "select", "Enabled Battery Control"), (r"button\..*remotecontrol_trigger(_mode_[\d_]+)?$", "press", None)],
        "export": [(r"number\..*remotecontrol_active_power(_mode_[\d_]+)?$", "number", "-{power_w}"), (r"number\..*remotecontrol_duration(_mode_[\d_]+)?$", "number", "60"),
                   (r"number\..*remotecontrol_autorepeat_duration(_mode_[\d_]+)?$", "number", "3600"),
                   (r"select\..*remotecontrol_power_control(_mode_[\d_]+)?$", "select", "Enabled Battery Control"), (r"button\..*remotecontrol_trigger(_mode_[\d_]+)?$", "press", None)],
    },
    "solax_modbus": {
        "name": "SolaX (Modbus)",
        "match": r"solax",
        # Holding is Self Use with its discharge floor raised to the level now: the battery doesn't discharge, but the
        # sun still fills it. Manual Mode's "Stop Charge and Discharge" stopped the sun too - with no selling, the
        # surplus went to the grid for nothing (#56). The owner's own floor is put back when Energy Pilot lets go.
        "normal": [(r"select\..*charger_use_mode$", "select", "Self Use Mode"),
                   (r"number\..*selfuse_discharge_min_soc$", "number", "{min_soc}")],
        "hold": [(r"select\..*charger_use_mode$", "select", "Self Use Mode"),
                 (r"number\..*selfuse_discharge_min_soc$", "number", "{soc_hold}")],  # 2 under the level now (at or above it could charge from the grid, #347)
        # An older integration without that number: the hold it had before (no discharge, and no charge either)
        "hold_without": (r"number\..*selfuse_discharge_min_soc$",
                         [(r"select\..*charger_use_mode$", "select", "Manual Mode"), (r"select\..*manual_mode_select(_\d+)?$", "select", "Stop Charge and Discharge")]),
        "optional": [r"number\..*selfuse_discharge_min_soc$"],
        "eeprom_floor": True,  # that floor is kept in EEPROM (SolaX protocol ★): rewritten in steps of 3 % only
        "charge": [(r"select\..*charger_use_mode$", "select", "Manual Mode"), (r"select\..*manual_mode_select(_\d+)?$", "select", "Force Charge")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"select\..*charger_use_mode$", "select", "Manual Mode"),
                   (r"select\..*manual_mode_select(_\d+)?$", "select", "Force Discharge")],
    },
    "sungrow": {
        "name": "Sungrow (Modbus)",
        # mkaiser's YAML package: template selects/numbers without a device - picked up by name (control.discover).
        "match": r"sungrow|sh\d+rt|ems_mode",
        # mkaiser's battery power (register 5213) is plus while discharging - and so is its "discharging power signed";
        # only "charging power signed" counts charging as plus. A home started the other way round until its own level
        # had voted, and the self-test read a discharge as charging (#177).
        "battery_sign_names": [(r"(?<!dis)charging_power_signed$", 1),
                               (r"(^sensor\.battery_power|discharging_power_signed)$", -1)],
        # The battery level is scaled between the inverter's own min and max: at 0 % it is at its floor, and an SH-RT
        # in its low-SoC standby takes no forced charge (mkaiser's "forced startup under low SoC standby" register is
        # switched off in the package, its #643) - the self-test can't tell then (#177)
        "standby_soc": 1,
        # The forced command back to Stop too (as mkaiser's own self-consumption scene): left on "Forced charge" it
        # kept charging from the grid after a charge (issue #42).
        # The forced power to 0 first: an SH-RT left at the last forced power kept discharging at it in self-consumption
        # and sold the battery while the sun covered the house (#173)
        "normal": [(r"number\..*forced_charge_discharge_power.*$", "number", "0"),
                   (r"select\..*battery_forced_charge_discharge.*$", "select", "Stop (default)"),
                   (r"select\..*ems_mode.*$", "select", "Self-consumption mode (default)"),
                   (r"number\..*battery_max_discharge_power$", "number", "{max_power_w}"),
                   (r"number\..*battery_max_charge_power$", "number", "{max_charge_w}")],
        # Hold as mkaiser's own "Self-Consumption Mode (no battery discharge)" scene: self-consumption with the discharge
        # limit at its least (10 W) - the battery still takes the sun's surplus, as the plan counts on (#230). Forced
        # mode + Stop froze it, so the surplus was sold: that is the hold for selling the sun, and the hold when the
        # discharge limit isn't there ("hold_without").
        "hold": [(r"number\..*battery_max_discharge_power$", "number", "10"),
                 (r"number\..*forced_charge_discharge_power.*$", "number", "0"),
                 (r"select\..*battery_forced_charge_discharge.*$", "select", "Stop (default)"),
                 (r"select\..*ems_mode.*$", "select", "Self-consumption mode (default)"),
                 (r"number\..*battery_max_charge_power$", "number", "{max_charge_w}")],
        "hold_without": (r"number\..*battery_max_discharge_power$",
                         [(r"select\..*ems_mode.*$", "select", "Forced mode"), (r"number\..*forced_charge_discharge_power.*$", "number", "0"),
                          (r"select\..*battery_forced_charge_discharge.*$", "select", "Stop (default)")]),
        "hold_dark": True,  # no sun (night): hold_sun's Forced + Stop - the 10 W limit still let it slide (#434)
        "hold_sun": [(r"select\..*ems_mode.*$", "select", "Forced mode"), (r"number\..*forced_charge_discharge_power.*$", "number", "0"),
                     (r"select\..*battery_forced_charge_discharge.*$", "select", "Stop (default)")],
        "charge": [(r"select\..*ems_mode.*$", "select", "Forced mode"), (r"number\..*forced_charge_discharge_power.*$", "number", "{power_w}"),
                   (r"select\..*battery_forced_charge_discharge.*$", "select", "Forced charge")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"number\..*battery_max_discharge_power$", "number", "{max_power_w}"),  # not left at a hold's 10 W
                   (r"select\..*ems_mode.*$", "select", "Forced mode"),
                   (r"number\..*forced_charge_discharge_power.*$", "number", "{power_w}"),
                   (r"select\..*battery_forced_charge_discharge.*$", "select", "Forced discharge")],
        "optional": [r"number\..*battery_max_discharge_power$", r"number\..*battery_max_charge_power$"],
    },
    # Alpha ESS through senalse/ha-alphaess-modbus (an integration, domain alphaess_modbus) - checked in its source
    # (const.py, switch.py): Force Charging / Force Discharging with power (kW), stop SoC and duration (max 480 min).
    # Its "... Hold" switches keep a dispatch from stopping itself when the battery power is near 0 - needed to hold
    # (0 kW) and when the charge tapers. Off writes its dispatch stop: back to the inverter's own mode. Written again
    # every half hour, so its duration never runs out under a long hold.
    # (anchored: the hillview package's input_number helpers have the same names)
    "alphaess_senalse": {
        "name": "Alpha ESS (Modbus, ha-alphaess-modbus)",
        "platform": "alphaess_modbus",
        "match": r"^switch\..*force_charging$|^number\..*force_charging_cutoff_soc$",
        "reassert_s": 1800,
        "keepalive": True,
        "normal": [(r"^switch\..*force_charging$", "off", None), (r"^switch\..*force_discharging$", "off", None)],
        "hold": [(r"^switch\..*force_charging_hold$", "on", None),
                 (r"^number\..*force_charging_power$", "number", "0"),
                 (r"^number\..*force_charging_cutoff_soc$", "number", "100"),
                 (r"^number\..*force_charging_duration$", "number", "480"),
                 (r"^switch\..*force_charging$", "on", None)],
        "charge": [(r"^switch\..*force_charging_hold$", "on", None),
                   (r"^number\..*force_charging_power$", "number", "{power_kw}"),
                   (r"^number\..*force_charging_cutoff_soc$", "number", "{target}"),
                   (r"^number\..*force_charging_duration$", "number", "480"),
                   (r"^switch\..*force_charging$", "on", None)],
        "export": [(r"^switch\..*force_discharging_hold$", "on", None),
                   (r"^number\..*force_discharging_power$", "number", "{power_kw}"),
                   (r"^number\..*force_discharging_cutoff_soc$", "number", "{min_soc}"),
                   (r"^number\..*force_discharging_duration$", "number", "480"),
                   (r"^switch\..*force_discharging$", "on", None)],
    },
    # Alpha ESS through Modbus TCP - Axel Koegler's package (projects.hillviewlodge.ie/alphaess, #164): its helpers
    # start a dispatch (its own automations write the registers). Force charging is SoC control to a cut-off level -
    # at 0 W it holds; force discharging sells down to the floor. The duration is long: Energy Pilot ends it itself
    # (turning the helper off runs the package's dispatch reset - so does a restart or a lost connection).
    "alphaess_modbus": {
        "name": "Alpha ESS (Modbus TCP, hillviewlodge package)",
        "match": r"alphaess_helper_force_charging",
        "normal": [(r"input_boolean\.alphaess_helper_force_charging$", "off", None),
                   (r"input_boolean\.alphaess_helper_force_discharging$", "off", None)],
        "hold": [(r"input_number\.alphaess_helper_force_charging_power$", "number", "0"),
                 (r"input_number\.alphaess_helper_force_charging_cutoff_soc$", "number", "100"),
                 (r"input_number\.alphaess_helper_force_charging_duration$", "number", "720"),
                 (r"input_boolean\.alphaess_helper_force_charging$", "on", None)],
        "charge": [(r"input_number\.alphaess_helper_force_charging_power$", "number", "{power_kw}"),
                   (r"input_number\.alphaess_helper_force_charging_cutoff_soc$", "number", "{target}"),
                   (r"input_number\.alphaess_helper_force_charging_duration$", "number", "720"),
                   (r"input_boolean\.alphaess_helper_force_charging$", "on", None)],
        "export": [(r"input_number\.alphaess_helper_force_discharging_power$", "number", "{power_kw}"),
                   (r"input_number\.alphaess_helper_force_discharging_cutoff_soc$", "number", "{min_soc}"),
                   (r"input_number\.alphaess_helper_force_discharging_duration$", "number", "720"),
                   (r"input_boolean\.alphaess_helper_force_discharging$", "on", None)],
        "optional": [r"input_number\.alphaess_helper_force_charging_duration$", r"input_number\.alphaess_helper_force_discharging_duration$"],
    },
    # KRoperUK/sungrow-hass (domain "sungrow", iSolarCloud or local): the battery mode select only shows once the
    # integration has seen a battery. Its "Stop" is self-consumption - no real hold, so hold is a forced charge at 0 W.
    "sungrow_hass": {
        "name": "Sungrow (sungrow-hass)",
        "match": r"battery_mode|forced_dispatch_duration",
        "normal": [(r"select\..*battery_mode$", "select", "re:self.?consumption")],
        "hold": [(r"number\..*charge_discharge_power$", "number", "0"), (r"number\..*forced_dispatch_duration$", "number", "30"),
                 (r"select\..*battery_mode$", "select", "re:^stop$||force.?charge")],  # newer: Stop is standby
        "charge": [(r"number\..*charge_discharge_power$", "number", "{power_w}"), (r"number\..*forced_dispatch_duration$", "number", "30"),
                   (r"select\..*battery_mode$", "select", "re:force.?charge")],
        "export": [(r"number\..*charge_discharge_power$", "number", "{power_w}"), (r"number\..*forced_dispatch_duration$", "number", "30"),
                   (r"select\..*battery_mode$", "select", "re:force.?discharge")],
        "optional": [r"number\..*forced_dispatch_duration$"],
    },
    # myenergi libbi (CJNE/ha-myenergi): Normal / Stopped / Export; grid charging by the app's switch up to a target.
    "myenergi_libbi": {
        "name": "myenergi libbi",
        "match": r"libbi",
        "normal": [(r"switch\..*libbi.*charge_from_grid$", "off", None), (r"select\..*libbi.*operating_mode$", "select", "Normal")],
        "hold": [(r"switch\..*libbi.*charge_from_grid$", "off", None), (r"select\..*libbi.*operating_mode$", "select", "Stopped")],
        "charge": [(r"number\..*libbi.*charge_target$", "number", "{target}"), (r"switch\..*libbi.*charge_from_grid$", "on", None),
                   (r"select\..*libbi.*operating_mode$", "select", "Normal")],
        "export": [(r"switch\..*libbi.*charge_from_grid$", "off", None), (r"select\..*libbi.*operating_mode$", "select", "Export")],
        "optional": [r"number\..*libbi.*charge_target$"],
    },
    # Marstek Venus (ffunes/Marstek-Venus-Energy-Manager): its own loop off (manual mode), RS485 control on, then the
    # force mode ("None"/"stop", "Charge"/"charge" by version) with a power. Normal gives the battery back to it.
    # Zendure SolarFlow (2400 AC, 4000 Mix Pro …) through a local integration with the same controls as a Marstek
    # Venus - force mode, manual mode and set charge/discharge power - but no RS485 switch (#146: a 4000 Mix Pro took
    # the Marstek profile and missed it; a 2400 AC took Zendure-HA's, whose controls it doesn't have)
    "zendure_local": {
        "name": "Zendure SolarFlow (local: force mode)",
        "models": r"solar ?flow|zendure",
        "match": r"zendure|solarflow",
        "normal": [(r"select\..*force_mode$", "select", "re:^(none|stop|standby)$"), (r"switch\..*manual_mode$", "off", None)],
        "hold": [(r"switch\..*manual_mode$", "on", None), (r"number\..*set_discharge_power$", "number", "0"),
                 (r"select\..*force_mode$", "select", "re:^(none|stop|standby)$")],
        "charge": [(r"switch\..*manual_mode$", "on", None), (r"number\..*set_charge_power$", "number", "{power_w}"),
                   (r"select\..*force_mode$", "select", "re:^charge$")],
        "export": [(r"switch\..*manual_mode$", "on", None), (r"number\..*set_discharge_power$", "number", "{power_w}"),
                   (r"select\..*force_mode$", "select", "re:^discharge$")],
        "optional": [r"switch\..*manual_mode$"],
        "follow_start": [(r"switch\..*manual_mode$", "on", None), (r"number\..*set_discharge_power$", "number", "0"),
                         (r"select\..*force_mode$", "select", "re:^discharge$")],
        "follow_power": r"number\..*set_discharge_power$",
    },
    "marstek_venus": {
        "name": "Marstek Venus",
        # Its battery power counts charging as minus: found by itself in three homes (#140 on GitHub) - the start
        # value until the home's own learning or the user's choice says otherwise
        "battery_sign": -1,
        "match": r"marstek|rs485_control_mode|force_mode",
        # Its stop is "none", "stop" or "standby" by version (#153: only "standby" there - the stop was dropped and the
        # battery went on discharging at the power follow mode had left it at)
        "normal": [(r"select\..*force_mode$", "select", "re:^(none|stop|standby)$"), (r"switch\..*rs485_control_mode$", "off", None),
                   (r"switch\..*manual_mode$", "off", None)],
        "hold": [(r"switch\..*manual_mode$", "on", None), (r"switch\..*rs485_control_mode$", "on", None),
                 (r"number\..*set_discharge_power$", "number", "0"),
                 (r"select\..*force_mode$", "select", "re:^(none|stop|standby)$")],
        "charge": [(r"switch\..*manual_mode$", "on", None), (r"switch\..*rs485_control_mode$", "on", None),
                   (r"number\..*set_charge_power$", "number", "{power_w}"), (r"select\..*force_mode$", "select", "re:^charge$")],
        "export": [(r"switch\..*manual_mode$", "on", None), (r"switch\..*rs485_control_mode$", "on", None),
                   (r"number\..*set_discharge_power$", "number", "{power_w}"), (r"select\..*force_mode$", "select", "re:^discharge$")],
        "optional": [r"switch\..*manual_mode$"],
        # Without its own meter (CT/P1) the Marstek's own self-consumption idles: with "Energy Pilot covers the house"
        # on, normal is a forced discharge at 0 W, and the power then follows the house (follow.py) - the mode is set
        # once, only the power is written after that
        "follow_start": [(r"switch\..*manual_mode$", "on", None), (r"switch\..*rs485_control_mode$", "on", None),
                         (r"number\..*set_discharge_power$", "number", "0"), (r"select\..*force_mode$", "select", "re:^discharge$")],
        "follow_power": r"number\..*set_discharge_power$",
    },
    # Luxpower (ant0nkr/luxpower-ha-integration, lxp_modbus): AC charging to an end level; hold = the on-grid cut-off at
    # the level now; selling = forced discharge. Its time windows are the user's (set them to the whole day).
    # Luxpower through LuxPython (guybw/LuxPython_DEV, lux_* names) - as Predbat's luxpower.yaml: AC charge slot 1
    # with its charge level, forced discharge slot 1 with its level, and the on-grid cut-off as the floor. Setup
    # (Predbat): the other AC charge and forced discharge slots at 00:00, and the minimum at least 1 % above "Start
    # AC Charge SOC" - the inverter refuses a charge level at or below it.
    # Solis (firmware FB00 and later, 6 time slots) through SolaX Modbus - as Predbat's ginlong_solis_fb00.yaml: the
    # Energy Storage Control Switch on "Backup/Reserve" (self-use with the reserve as a real floor), hold by the
    # reserve at the level now, charge and sell by slot 1 with its own enable switch, then the update button.
    # Setup (Predbat): integration type "Solis FB00"; enable sensor.solis_rtc and sensor.solis_battery_power.
    "solis_solax_fb00": {
        "name": "Solis FB00+ (SolaX Modbus)",
        "match": r"timed_charge_slot_1_enable",
        "source": "integration",
        "normal": [(r"select\..*energy_storage_control_switch$", "select", "re:backup"),
                   (r"switch\..*timed_charge_slot_1_enable$", "off", None), (r"switch\..*timed_discharge_slot_1_enable$", "off", None),
                   (r"number\..*backup_mode_soc$", "number", "{min_soc}"),
                   (r"button\..*update_charge_times$", "press", None), (r"button\..*update_discharge_times$", "press", None)],
        # "Backup/Reserve - No Grid Charging": the plain Backup/Reserve raises a reserve the grid fills (Predbat's docs)
        "hold": [(r"select\..*energy_storage_control_switch$", "select", "re:backup.*no grid||backup"),
                 (r"switch\..*timed_charge_slot_1_enable$", "off", None), (r"switch\..*timed_discharge_slot_1_enable$", "off", None),
                 (r"number\..*backup_mode_soc$", "number", "{soc_hold}"),
                 (r"button\..*update_charge_times$", "press", None), (r"button\..*update_discharge_times$", "press", None)],
        # "Backup/Reserve" itself: "Backup/Reserve - No Grid Charging" comes first in the list and would block the charge
        "charge": [(r"select\..*energy_storage_control_switch$", "select", "re:^backup/reserve$||backup(?!.*no grid)"), (r"switch\..*timed_discharge_slot_1_enable$", "off", None),
                   (r"number\..*timed_charge_start_hours$", "number", "{lease_from_h}"), (r"number\..*timed_charge_start_minutes$", "number", "{lease_from_m}"),
                   (r"number\..*timed_charge_end_hours$", "number", "{lease_to_h}"), (r"number\..*timed_charge_end_minutes$", "number", "{lease_to_m}"),
                   (r"number\..*timed_charge_soc$", "number", "{target}"), (r"number\..*timed_charge_current$", "number", "{charge_a}"),
                   (r"switch\..*timed_charge_slot_1_enable$", "on", None), (r"button\..*update_charge_times$", "press", None)],
        "export": [(r"select\..*energy_storage_control_switch$", "select", "re:backup"), (r"switch\..*timed_charge_slot_1_enable$", "off", None),
                   (r"number\..*backup_mode_soc$", "number", "{min_soc}"),
                   (r"number\..*timed_discharge_start_hours$", "number", "{lease_from_h}"), (r"number\..*timed_discharge_start_minutes$", "number", "{lease_from_m}"),
                   (r"number\..*timed_discharge_end_hours$", "number", "{lease_to_h}"), (r"number\..*timed_discharge_end_minutes$", "number", "{lease_to_m}"),
                   (r"number\..*timed_discharge_current$", "number", "{charge_a}"),
                   (r"switch\..*timed_discharge_slot_1_enable$", "on", None), (r"button\..*update_discharge_times$", "press", None)],
        # The times are only sent to the inverter by their "Update … Times" button: never optional
        "optional": [r"number\..*timed_charge_current$",
                     r"number\..*timed_discharge_current$"],
    },
    # Solis before FB00 through SolaX Modbus (one "Update Charge/Discharge Times" button, #113): its battery override
    # (registers 43135/43136/43129, power in W) charges and discharges at the planned power; the integration repeats it
    # while it is on. Hold by the reserve at the level now, as on FB00.
    "solis_solax": {
        "name": "Solis before FB00 (SolaX Modbus)",
        "match": r"update_charge_discharge_times$",
        "source": "integration",
        "reassert_s": 240,
        "normal": [(_SOLIS_OVR, "select", "Off"),
                   (r"select\..*energy_storage_control_switch$", "select", "Self-Use - No Grid Charging")],
        "hold": [(_SOLIS_OVR, "select", "Off"), (r"number\..*backup_mode_soc$", "number", "{soc_hold}"),
                 (r"select\..*energy_storage_control_switch$", "select", "Backup/Reserve - No Grid Charging")],
        "charge": [(r"select\..*energy_storage_control_switch$", "select", "Self-Use - No Timed Charge/Discharge"),
                   (r"number\..*battery_control_override_charge_power$", "number", "{power_w}"), (_SOLIS_OVR, "select", "Force charge")],
        "export": [(r"select\..*energy_storage_control_switch$", "select", "Self-Use - No Grid Charging"),
                   (r"number\..*battery_control_override_discharge_power$", "number", "{power_w}"), (_SOLIS_OVR, "select", "Force discharge")],
    },
    # Canadian Solar EP Cube (SkiLtY/ha-ep-cube, the vendor's cloud - no local control): its own force_charge /
    # force_export services with a duration, ended by their _stop services; hold by the self-consumption reserve at the
    # level now. Written again every 30 minutes, with an hour's duration, so a lost connection ends it by itself.
    "ep_cube": {
        "name": "Canadian Solar EP Cube (cloud)",
        "match": r"ep_cube",
        "source": "integration",
        "reassert_s": 1800,
        "normal": [("ep_cube.force_charge_stop", "service", {}), ("ep_cube.force_export_stop", "service", {}),
                   (r"number\..*self_consumption_reserve$", "number", "{min_soc}")],
        "hold": [("ep_cube.force_charge_stop", "service", {}), ("ep_cube.force_export_stop", "service", {}),
                 (r"number\..*self_consumption_reserve$", "number", "{soc}")],
        "charge": [("ep_cube.force_export_stop", "service", {}),
                   ("ep_cube.force_charge", "service", {"duration_minutes": 60, "target_pct": "{target}"})],
        "export": [("ep_cube.force_charge_stop", "service", {}),
                   ("ep_cube.force_export", "service", {"duration_minutes": 60, "reserve_pct": "{target}"})],
    },
    "luxpython": {
        "hold_max": 90,  # its on-grid cut-off goes to 90 % (#172)
        "name": "Luxpower (LuxPython)",
        "match": r"lux_(?:\w+_)?(ac_charge_enable|force_discharge_enable)",
        "source": "integration",
        "floor_from": {r"number\..*on_grid_discharge_cut_off_soc$": r"number\..*off_grid_discharge_cut_off_soc$"},  # (#166)
        "normal": [(r"switch\..*lux_(?:\w+_)?ac_charge_enable$", "off", None), (r"switch\..*lux_(?:\w+_)?force_discharge_enable$", "off", None),
                   (r"number\..*lux_(?:\w+_)?on_grid_discharge_cut_off_soc$", "number", "{min_soc}")],
        "hold": [(r"switch\..*lux_(?:\w+_)?ac_charge_enable$", "off", None), (r"switch\..*lux_(?:\w+_)?force_discharge_enable$", "off", None),
                 (r"number\..*lux_(?:\w+_)?on_grid_discharge_cut_off_soc$", "number", "{hold_soc_90}")],
        "charge": [(r"switch\..*lux_(?:\w+_)?force_discharge_enable$", "off", None),
                   (r"time\..*lux_(?:\w+_)?ac_charge_start1$", "time", "{lease_from}"), (r"time\..*lux_(?:\w+_)?ac_charge_end1$", "time", "{lease_to}"),
                   (r"number\..*lux_(?:\w+_)?ac_battery_charge_level$", "number", "{target}"), (r"switch\..*lux_(?:\w+_)?ac_charge_enable$", "on", None)],
        # Selling from the battery (only when the user turns it on): forced discharge slot 1 down to the target.
        "export": [(r"switch\..*lux_(?:\w+_)?ac_charge_enable$", "off", None),
                   (r"time\..*lux_(?:\w+_)?force_discharge_start1$", "time", "{lease_from}"), (r"time\..*lux_(?:\w+_)?force_discharge_end1$", "time", "{lease_to}"),
                   (r"number\..*lux_(?:\w+_)?forced_discharge_battery_level$", "number", "{target}"),
                   (r"number\..*lux_(?:\w+_)?on_grid_discharge_cut_off_soc$", "number", "{min_soc}"), (r"switch\..*lux_(?:\w+_)?force_discharge_enable$", "on", None)],
    },
    "luxpower": {
        "hold_max": 90,  # its on-grid cut-off goes to 90 % (#172)
        "name": "Luxpower (lxp_modbus)",
        "match": r"lxp|luxpower|ac_charge_end_soc|forced_discharge",
        "normal": [(r"switch\..*ac_charging$", "off", None), (r"switch\..*forced_discharge$", "off", None),
                   (r"number\..*on_grid_cut_off_soc$", "number", "{min_soc}")],
        # 1 % above the level: Luxpower stops only below the cut-off, at the level it went on (#159)
        "hold": [(r"switch\..*ac_charging$", "off", None), (r"switch\..*forced_discharge$", "off", None),
                 (r"number\..*on_grid_cut_off_soc$", "number", "{hold_soc_90}")],
        # Luxpower charges from the grid and discharges by force only inside its own time window: window 1 from now
        # to the plan's end, or the switch did nothing (#163)
        "charge": [(r"switch\..*forced_discharge$", "off", None), (r"number\..*ac_charge_power$", "number", "{rate}"),
                   (r"number\..*ac_charge_end_soc$", "number", "{target}"),
                   (r"time\..*_ac_charging_start_time$", "time", "{lease_from}"), (r"time\..*_ac_charging_end_time$", "time", "{lease_to}"),
                   (r"switch\..*ac_charging$", "on", None)],
        # the on-grid cut-off down first: hold left it at the level then, and it stopped the forced discharge (#157)
        "export": [(r"switch\..*ac_charging$", "off", None), (r"number\..*on_grid_cut_off_soc$", "number", "{min_soc}"),
                   (r"number\..*forced_discharge_power$", "number", "{rate}"),
                   (r"number\..*forced_discharge_soc_limit$", "number", "{min_soc}"),
                   (r"time\..*_forced_discharge_start_time$", "time", "{lease_from}"), (r"time\..*_forced_discharge_end_time$", "time", "{lease_to}"),
                   (r"switch\..*forced_discharge$", "on", None)],
        "optional": [r"time\..*_ac_charging_(start|end)_time$", r"time\..*_forced_discharge_(start|end)_time$"],
        # never under the off-grid (EPS) cut-off: Luxpower asks for the off-grid one to be the lower (#166)
        "floor_from": {r"number\..*on_grid_cut_off_soc$": r"number\..*off_grid_cut_off_soc$"},
    },
    # EG4 (Luxpower firmware) through joyfulhouse/eg4_web_monitor - checked in its source (number/switch/time.py):
    # the same registers as Luxpower under other names. Power in kW; AC charge and forced discharge only inside
    # window 1, set from now to the plan's end. The on-grid cut-off never below the off-grid one.
    "eg4_web_monitor": {
        "hold_max": 90,  # its on-grid cut-off goes to 90 % (#172)
        "name": "EG4 (EG4 Web Monitor)",
        "platform": "eg4_web_monitor",
        "match": r"switch\..*ac_charge_mode$|number\..*on_grid_soc_cut_off$",
        "normal": [(r"switch\..*ac_charge_mode$", "off", None), (r"switch\..*forced_discharge_mode$", "off", None),
                   (r"number\..*on_grid_soc_cut_off$", "number", "{min_soc}")],
        "hold": [(r"switch\..*ac_charge_mode$", "off", None), (r"switch\..*forced_discharge_mode$", "off", None),
                 (r"number\..*on_grid_soc_cut_off$", "number", "{hold_soc_90}")],
        "charge": [(r"switch\..*forced_discharge_mode$", "off", None), (r"number\..*ac_charge_power$", "number", "{power_kw}"),
                   (r"number\..*ac_charge_soc_limit$", "number", "{target}"),
                   (r"time\..*ac_charge_start_time_1$", "time", "{lease_from}"), (r"time\..*ac_charge_end_time_1$", "time", "{lease_to}"),
                   (r"switch\..*ac_charge_mode$", "on", None)],
        "export": [(r"switch\..*ac_charge_mode$", "off", None), (r"number\..*on_grid_soc_cut_off$", "number", "{min_soc}"),
                   (r"number\..*forced_discharge_power$", "number", "{power_kw}"),
                   (r"number\..*forced_discharge_soc_limit$", "number", "{min_soc}"),
                   (r"time\..*forced_discharge_start_time_1$", "time", "{lease_from}"), (r"time\..*forced_discharge_end_time_1$", "time", "{lease_to}"),
                   (r"switch\..*forced_discharge_mode$", "on", None)],
        "restore_charge": [r"number\..*ac_charge_power$", r"number\..*ac_charge_soc_limit$"],
        "restore": [r"number\..*forced_discharge_power$", r"number\..*forced_discharge_soc_limit$"],
        "optional": [r"time\..*ac_charge_(start|end)_time_1$", r"time\..*forced_discharge_(start|end)_time_1$"],
        "floor_from": {r"number\..*on_grid_soc_cut_off$": r"number\..*off_grid_soc_cut_off$"},
    },
    # E3DC (torbennehmer/hacs-e3dc): one action with the mode - 0 normal, 1 idle, 4 charge from the grid, 2 discharge.
    # The integration repeats it every 10 s until normal is set again.
    # Ferroamp EnergyHub (HACS ha-ferroamp, over Ferroamp's MQTT ExtAPI - their support turns it on) - checked in its
    # source: sensors only, steered by three actions: ferroamp.charge / ferroamp.discharge (power in W for the whole
    # system, no target or time - held until the next command) and ferroamp.autocharge (back to the system's own
    # self-consumption). One command at a time: a new one too soon is refused ("Other transaction in progress"),
    # so it is sent again later like any other. Hold = a charge of 0 W (no own hold; the sun isn't stored while held).
    "ferroamp": {
        "name": "Ferroamp EnergyHub",
        "match": r"ferroamp",
        "platform": "ferroamp",
        "source": "integration",
        "reassert_s": 1800,
        "normal": [("ferroamp.autocharge", "service", {})],
        "hold": [("ferroamp.charge", "service", {"power": 0})],
        "charge": [("ferroamp.charge", "service", {"power": "{power_w}"})],
        "export": [("ferroamp.discharge", "service", {"power": "{power_w}"})],
    },
    "e3dc_rscp": {
        "name": "E3DC (RSCP)",
        "match": r"e3dc",
        "normal": [("e3dc_rscp.set_power_mode", "service", {"device_id": "{device_id}", "power_mode": "txt:0"})],
        "hold": [("e3dc_rscp.set_power_mode", "service", {"device_id": "{device_id}", "power_mode": "txt:1"})],
        "charge": [("e3dc_rscp.set_power_mode", "service", {"device_id": "{device_id}", "power_mode": "txt:4", "power_value": "{power_w}"})],
        "export": [("e3dc_rscp.set_power_mode", "service", {"device_id": "{device_id}", "power_mode": "txt:2", "power_value": "{power_w}"})],
    },
    # Indevolt (HA core's indevolt, #176) - checked in its source: the "energy_mode" select (options are its own keys:
    # self_consumed_prioritized, real_time_control, charge_discharge_schedule), the "stop" button ("Enable standby
    # mode") and the indevolt.charge / indevolt.discharge actions (device_id, power W, target_soc %), which put it in
    # real-time control. Ids are in the user's language ("_energiemodus", "_standby_modus_aktivieren"): found by the
    # translation key as well (select.tk_energy_mode, button.tk_stop, switch.tk_grid_charging).
    "indevolt": {
        "name": "Indevolt",
        "match": r"indevolt",
        "platform": "indevolt",
        "source": "integration",
        "normal": [(r"select\..*(energy_?mode|energiemodus|energie_modus)$", "select", "self_consumed_prioritized")],
        # Standby pauses charging and discharging alike - the sun doesn't fill it while held either (accepted: hold
        # is for the cheap hours, and normal gives the sun back).
        "hold": [(r"button\.(tk_stop$|.*standby)", "press", None)],
        # "Allow grid charging" (Gen 2 only) - the owner's own setting, put back after (restore_charge)
        "charge": [(r"switch\..*(grid_charging|netopladen\w*|netzladen\w*)$", "on", None),
                   ("indevolt.charge", "service", {"device_id": "{device_id}", "power": "{power_w}", "target_soc": "{target}"})],
        "restore_charge": [r"switch\..*(grid_charging|netopladen\w*|netzladen\w*)$"],
        # Selling from the battery (only when the user turns it on). A target below the device's emergency SOC is refused.
        "export": [("indevolt.discharge", "service", {"device_id": "{device_id}", "power": "{power_w}", "target_soc": "{min_soc}"})],
        "optional": [r"switch\..*(grid_charging|netopladen\w*|netzladen\w*)$"],
    },
    "solaredge_modbus_multi": {
        "name": "SolarEdge (Modbus Multi)",
        "match": r"solaredge",
        # Remote control ends when its command timeout (1 hour) runs out - written again every 30 minutes.
        "reassert_s": 1800,
        "keepalive": True,
        "normal": [(r"select\..*storage_control_mode$", "select", "Maximize Self Consumption")],
        # Normal but not charging (control.py, two batteries): while the other battery empties into the house, this one
        # may still discharge but not fill up from it - plain self-consumption has no charge limit to set to 0 (#106).
        "normal_nocharge": [(r"switch\..*advanced_power_control$", "on", None), (r"select\..*storage_control_mode$", "select", "Remote Control"),
                            (r"select\..*storage_default_mode$", "select", "Maximize Self Consumption"),
                            (r"number\..*storage_command_timeout$", "number", "3600"), (r"number\..*storage_charge_limit$", "number", "0"),
                            (r"number\..*storage_discharge_limit$", "number", "{max_power_w}"),
                            (r"select\..*storage_command_mode$", "select", "Maximize Self Consumption")],
        "source": "integration",
        # Hold: its own self-consumption with discharging limited to 0 - the sun still covers the house first (with
        # "Charge from Solar Power" the battery took the sun while the house bought from the grid). The default mode
        # is self-consumption too, so it runs as normal if the command times out.
        "hold": [(r"switch\..*advanced_power_control$", "on", None), (r"select\..*storage_control_mode$", "select", "Remote Control"),
                 (r"select\..*storage_default_mode$", "select", "Maximize Self Consumption"),
                 (r"number\..*storage_command_timeout$", "number", "3600"), (r"number\..*storage_discharge_limit$", "number", "0"),
                 (r"number\..*storage_charge_limit$", "number", "{max_charge_w}"),  # (normal-no-charge left it at 0: the sun couldn't fill it)
                 (r"select\..*storage_command_mode$", "select", "Maximize Self Consumption")],
        "charge": [(r"switch\..*advanced_power_control$", "on", None), (r"select\..*ac_charge_policy$", "select", "Always Allowed"), (r"select\..*storage_control_mode$", "select", "Remote Control"),
                   (r"select\..*storage_default_mode$", "select", "Maximize Self Consumption"),
                   (r"number\..*storage_command_timeout$", "number", "3600"), (r"number\..*storage_charge_limit$", "number", "{power_w}"),
                   (r"select\..*storage_command_mode$", "select", "Charge from Solar Power and Grid")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"switch\..*advanced_power_control$", "on", None), (r"select\..*storage_control_mode$", "select", "Remote Control"),
                   (r"select\..*storage_default_mode$", "select", "Maximize Self Consumption"),
                   (r"number\..*storage_command_timeout$", "number", "3600"),
                   (r"number\..*storage_discharge_limit$", "number", "{power_w}"),
                   (r"select\..*storage_command_mode$", "select", "Discharge to Maximize Export")],
        "optional": [r"switch\..*advanced_power_control$", r"number\..*storage_command_timeout$", r"select\..*ac_charge_policy$", r"select\..*storage_default_mode$",
                     r"number\..*storage_discharge_limit$"],
        # Only these are written again every 30 minutes: the control mode, AC charge policy and default mode are saved
        # in the inverter's flash (the integration counts those writes) - 48 a day would wear it.
        "keepalive_only": [r"number\..*storage_command_timeout$", r"select\..*storage_command_mode$",
                           r"number\..*storage_(dis)?charge_limit$"],
    },
    "foxess_modbus": {
        "name": "Fox ESS (Modbus)",
        "match": r"foxess|fox_",
        # Hold: Self Use with the on-grid minimum at the battery's level now - "Back-up" may charge from the grid
        # (what the users' own profiles did instead). Normal puts the minimum back.
        # "Self Use" in foxess_modbus, "Self-Use" in other Fox integrations: either is picked.
        "normal": [(r"number\..*min_soc_on_grid$", "number", "{min_soc}"), (r"select\..*work_mode$", "select", "re:^self.?use$")],
        # (2 points under the level now: at the level itself, rounded up, the Fox charged from the grid at full power, #347)
        "hold": [(r"number\..*min_soc_on_grid$", "number", "{soc_hold}"), (r"select\..*work_mode$", "select", "re:^self.?use$")],
        # Force charge/discharge power is in kW in foxess_modbus (0-5 kW on an H1-5.0) - watts were refused.
        "charge": [(r"number\..*force_charge_power$", "number", "{power_kw}"), (r"number\..*force_charge_max_soc$", "number", "{target}"),
                   (r"select\..*work_mode$", "select", "Force Charge")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        # The on-grid minimum back to the user's own first - hold leaves it at the level now, and the Fox won't go below it.
        "export": [(r"number\..*min_soc_on_grid$", "number", "{min_soc}"), (r"number\..*force_discharge_power$", "number", "{power_kw}"),
                   (r"select\..*work_mode$", "select", "Force Discharge")],
        "optional": [r"number\..*force_charge_power$", r"number\..*force_charge_max_soc$"],
        "source": "integration",
    },
    # Fox ESS through its cloud (macxq/foxess-ha, domain foxess), checked in its source (0.61.1) - not foxess_modbus:
    # its work modes are "Self-Use", "Feed-in", "Backup", "Peak Shaving"; "ForceCharge"/"ForceDischarge" are only
    # reachable through the Mode Scheduler (service foxess.set_schedule, one group from the lease's start to its end),
    # and the work mode can't be changed while the scheduler is on - so it is turned off first. 1,440 cloud calls a day.
    # Three installs were taken for foxess_modbus by their names and "Force Charge" was refused.
    "foxess": {
        "name": "Fox ESS (cloud)",
        "match": r"foxess|fox_ess",
        "source": "integration",
        "normal": [(r"switch\..*_mode_scheduler$", "off", None), (r"number\..*_min_soc_on_grid$", "number", "{min_soc}"),
                   (r"select\..*_work_mode$", "select", "re:^self.?use$")],
        "hold": [(r"switch\..*_mode_scheduler$", "off", None), (r"number\..*_min_soc_on_grid$", "number", "{soc_hold}"),
                 (r"select\..*_work_mode$", "select", "re:^self.?use$")],
        "charge": [("foxess.set_schedule", "service", {"device_sn": "{serial}", "enable": True, "is_default": False, "groups": [
            {"enable": 1, "startHour": "{lease_from_h}", "startMinute": "{lease_from_m}", "endHour": "{lease_to_h}", "endMinute": "{lease_to_m}",
             "workMode": "ForceCharge", "extraParam": {"maxSoc": "{target}", "minSocOnGrid": "{min_soc}", "fdPwr": "{power_w}", "fdSoc": 100}}]})],
        # Selling from the battery (only when the user turns it on): down to the target at the power asked.
        "export": [("foxess.set_schedule", "service", {"device_sn": "{serial}", "enable": True, "is_default": False, "groups": [
            {"enable": 1, "startHour": "{lease_from_h}", "startMinute": "{lease_from_m}", "endHour": "{lease_to_h}", "endMinute": "{lease_to_m}",
             "workMode": "ForceDischarge", "extraParam": {"maxSoc": 100, "minSocOnGrid": "{min_soc}", "fdPwr": "{power_w}", "fdSoc": "{target}"}}]})],
        "optional": [r"switch\..*_mode_scheduler$"],
    },
    # Growatt via the cloud (built-in growatt_server, MIN/TLX): no work modes, but limits - how low it may discharge
    # on the grid, how full it may charge, how hard, and "Charge from grid". Entity names from a user's install.
    # A MIN/TLX only charges from the grid inside a "Battery first" time segment and only sells from the battery inside
    # a "Grid first" one (#429): Energy Pilot uses segment 9 alone (the owner's 1-8 are left as they are), through the
    # action growatt_server.update_time_segment (token login, V1 API). Written from the lease, so it runs out by itself;
    # normal and hold turn it off again. An install without the action (older Home Assistant, a password login, where
    # it raises) still steers by the limits: the action is left out once refused (may_refuse).
    "growatt_server": {
        "name": "Growatt (cloud, growatt_server)",
        "match": r"battery_discharge_soc_limit_on_grid|charge_from_grid",
        "normal": [(GROWATT_SEG, "service", GROWATT_SEG_OFF),
                   (r"number\..*battery_discharge_soc_limit_on_grid$", "number", "{min_soc}"),
                   (r"number\..*battery_charge_soc_limit$", "number", "100"), (r"switch\..*(charge_from_grid|ac_charge)$", "off", None),
                   (r"number\..*battery_discharge_power_limit$", "number", "100"), (r"number\..*battery_charge_power_limit$", "number", "100")],
        # Hold: the discharge power at 0 % - Growatt's cloud refused the on-grid discharge stop SOC on one (#129,
        # "Error during writing parameter on_grid_discharge_stop_soc"). Without that control: the SOC floor at the level now.
        "hold": [(GROWATT_SEG, "service", GROWATT_SEG_OFF), (r"number\..*battery_discharge_power_limit$", "number", "0"),
                 (r"number\..*battery_charge_soc_limit$", "number", "100"), (r"switch\..*(charge_from_grid|ac_charge)$", "off", None),
                 (r"number\..*battery_charge_power_limit$", "number", "100")],
        "hold_without": (r"number\..*battery_discharge_power_limit$",
                         [(GROWATT_SEG, "service", GROWATT_SEG_OFF), (r"number\..*battery_discharge_soc_limit_on_grid$", "number", "{soc}"),
                          (r"number\..*battery_charge_soc_limit$", "number", "100"), (r"switch\..*(charge_from_grid|ac_charge)$", "off", None),
                          (r"number\..*battery_charge_power_limit$", "number", "100")]),
        # The limits first, the time segment last: it switches the inverter only once they are in place.
        "charge": [(r"number\..*battery_charge_soc_limit$", "number", "{target}"),
                   (r"number\..*battery_charge_power_limit$", "number", "{rate}"), (r"switch\..*(charge_from_grid|ac_charge)$", "on", None),
                   (GROWATT_SEG, "service", {**GROWATT_SEG_ON, "batt_mode": "battery_first"})],
        # Selling from the battery (only when the user turns it on): "Grid first" down to the target at the power asked.
        "export": [(r"number\..*battery_discharge_soc_limit_on_grid$", "number", "{target}"),
                   (r"number\..*battery_discharge_power_limit$", "number", "{rate}"), (r"switch\..*(charge_from_grid|ac_charge)$", "off", None),
                   (GROWATT_SEG, "service", {**GROWATT_SEG_ON, "batt_mode": "grid_first"})],
        "optional": [r"number\..*battery_discharge_power_limit$", r"number\..*battery_charge_power_limit$"],
        "may_refuse": [GROWATT_SEG],
    },
    # Anker SOLIX Solarbank 2/3/4 and Max AC (thomluther/ha-anker-solix, the cloud), checked in its source (3.9.2).
    # The usage mode's options are its keys: "smartmeter", "smart", "manual", "backup" … Normal: self consumption with
    # the smart meter. Hold: "manual" with the home load preset at 0 W (the sun goes to the battery). Charge: "backup",
    # the AC models' charging from the grid at full power (an SB2 Pro/Plus has no such option and can't). Selling:
    # "manual" at a set power to the house. Through the cloud: a change shows after about 5 minutes.
    # SolaX Gen2/Gen3 through SolaX Modbus (wills106): no "Manual Mode" - Self Use with its minimum as the floor, and a
    # grid charge as Force Time Use in charge period 1 (from the lease, so it ends by itself). Picked before the Gen4
    # profile by "platform" + its own controls (allow_grid_charge, battery_minimum_capacity are Gen2/Gen3 only).
    "solax_modbus_gen3": {
        # Unlocked first: a locked Gen3 ignores every setting (#214) - the unlock isn't kept by the inverter, so it is
        # sent with each step (optional: not every model has it)
        "name": "SolaX Gen2/Gen3 (Modbus)", "platform": "solax_modbus",
        "match": r"forcetime_period_1_max_capacity|allow_grid_charge",
        "normal": [(r"select\..*lock_state$", "select", "Unlocked - Advanced"), (r"select\..*charger_use_mode$", "select", "Self Use Mode"),
                   (r"select\..*allow_grid_charge$", "select", "Both Forbidden"),
                   (r"number\..*battery_minimum_capacity$", "number", "{min_soc}"),
                   (r"select\..*export_duration$", "select", "Default")],
        "hold": [(r"select\..*lock_state$", "select", "Unlocked - Advanced"), (r"select\..*charger_use_mode$", "select", "Self Use Mode"),
                 (r"select\..*allow_grid_charge$", "select", "Both Forbidden"),
                 # 2 under the level: at the level it reached its minimum and went "Idle" - set back to 10 % at 06:00
                 # it only woke with the sun at 09:25, the house buying meanwhile (#384). Above it, it goes idle too (#214)
                 (r"number\..*battery_minimum_capacity$", "number", "{soc_hold}"),
                 (r"select\..*export_duration$", "select", "Default")],  # a sale's 60 minutes never run on
        "charge": [(r"select\..*lock_state$", "select", "Unlocked - Advanced"), (r"number\..*battery_minimum_capacity$", "number", "{min_soc}"),
                   (r"number\..*forcetime_period_1_max_capacity$", "number", "{target}"),
                   (r"time\..*charge_start_1$", "time", "{lease_from}"),
                   (r"time\..*charge_end_1$", "time", "{lease_to}"),
                   (r"select\..*allow_grid_charge$", "select", "Period 1 Allowed"),
                   (r"select\..*charger_use_mode$", "select", "Force Time Use"), (r"select\..*export_duration$", "select", "Default")],
        "export": [(r"select\..*lock_state$", "select", "Unlocked - Advanced"), (r"number\..*battery_minimum_capacity_grid_?tied$", "number", "{min_soc}"),
                   (r"select\..*export_duration$", "select", "60 Minutes"),
                   (r"number\..*grid_export_limit$", "number", "-{power_w}"),
                   (r"button\..*grid_export$", "press", None)],
        "optional": [r"select\..*lock_state$", r"select\..*export_duration$", r"number\..*forcetime_period_1_max_capacity$",
                     r"number\..*battery_minimum_capacity_grid_?tied$"],
        # A sale's order, not a setting: the inverter shows its own changing value there (-244, later -43). Put back as
        # the owner's it was never confirmed, and all of the owner's settings were written again for a day (#454)
        "not_owned": [r"number\..*grid_export_limit$"],
    },
    # Growatt through SolaX Modbus' Growatt plugin: VPP remote control (power in % of the rate, a timer in minutes that
    # runs out by itself). The non-persistent AC charge power (_2) spares the EEPROM.
    # Growatt MIN/MOD TL-XH through SolaX Modbus (no VPP): its time slot 1 is set for the whole day and written with
    # "Time 1 Update" - mode, active, begin and end are only kept in Home Assistant until the button sends them. Battery
    # First without grid charging holds (the sun still charges), with it charges to "Charge Stop SOC from Grid".
    # No selling: Grid First has no stop level here (#234/#236).
    "solax_modbus_growatt_tou": {
        "name": "Growatt TL-XH (SolaX Modbus)", "platform": "solax_modbus", "match": r"time_1_update",
        "normal": [(_GW_GRID, "select", "Disabled"),
                   (r"select\..*time_1_mode$", "select", "Load First"), (r"select\..*time_1_(active|enabled)$", "select", "Disabled"),
                   (r"button\..*time_1_update$", "press", None)],
        "hold": [(_GW_GRID, "select", "Disabled"),
                 (r"time\..*time_1_begin$", "time", "00:00"), (r"time\..*time_1_end$", "time", "23:59"),
                 (r"select\..*time_1_mode$", "select", "Battery First"), (r"select\..*time_1_(active|enabled)$", "select", "Enabled"),
                 (r"button\..*time_1_update$", "press", None)],
        "charge": [(r"number\..*charge_stop_soc_from_grid$", "number", "{target}"),
                   (r"number\..*max_charge_power_from_grid$", "number", "{power_kw}"),
                   (_GW_GRID, "select", "Enabled"),
                   (r"time\..*time_1_begin$", "time", "00:00"), (r"time\..*time_1_end$", "time", "23:59"),
                   (r"select\..*time_1_mode$", "select", "Battery First"), (r"select\..*time_1_(active|enabled)$", "select", "Enabled"),
                   (r"button\..*time_1_update$", "press", None)],
        "optional": [r"number\..*max_charge_power_from_grid$"],
        # Refused on some firmware (Modbus exception 0x01 on register 3312, #282): left out from then on - Energy
        # Pilot ends the charge at the target itself
        # and on some its max charge power from grid too (register 3311, #333)
        "may_refuse": [r"number\..*charge_stop_soc_from_grid$", r"number\..*max_charge_power_from_grid$"],
    },
    "solax_modbus_growatt": {
        "name": "Growatt (SolaX Modbus, VPP)", "platform": "solax_modbus", "match": r"vpp_remote_control",
        "reassert_s": 1500, "keepalive": True,
        "normal": [(r"select\..*vpp_remote_control$", "select", "Disabled"),
                   (r"select\..*vpp_allow_ac_charging$", "select", "Disabled"),
                   (r"number\..*vpp_power$", "number", "0")],
        "hold": [(r"select\..*vpp_allow_ac_charging$", "select", "Disabled"), (r"number\..*vpp_power$", "number", "0"),
                 (r"number\..*vpp_time$", "number", "60"), (r"select\..*vpp_remote_control$", "select", "Enabled")],
        "charge": [(r"number\..*vpp_ac_charge_max_power_2$", "number", "{power_kw}"),
                   (r"select\..*vpp_allow_ac_charging$", "select", "Enabled"), (r"number\..*vpp_power$", "number", "{rate}"),
                   (r"number\..*vpp_time$", "number", "60"), (r"select\..*vpp_remote_control$", "select", "Enabled")],
        "export": [(r"select\..*vpp_allow_ac_charging$", "select", "Disabled"), (r"number\..*vpp_power$", "number", "-{rate}"),
                   (r"number\..*vpp_time$", "number", "60"), (r"select\..*vpp_remote_control$", "select", "Enabled")],
        "optional": [r"number\..*vpp_ac_charge_max_power_2$", r"select\..*vpp_allow_ac_charging$"],
        # "VPP Status" (register 30100) is the inverter's VPP controller itself: off - or "unknown" after a restart -
        # every command above is taken and read back, and nothing happens (#455). Its own step, not one of the
        # commands: those are written again every 25 minutes, and 30100 is EEPROM on a WIT. Not on a WIT: there it puts
        # the inverter in VPP standby when remote control is off (the grid carries the house).
        "needs_on": {"control": r"select\..*vpp_status$", "option": "Enabled", "not_models": r"\bWIT\b"},
    },
    # Growatt WIT (its "Mode (VPP)" and cut-off SOC controls are WIT-only) through 0xAHA's Growatt Modbus (HACS, domain
    # growatt_modbus), checked in its source (2.0.11, #444). Charging and selling go through its own action growatt_modbus.set_battery_mode: it
    # writes VPP control authority (30100), the setpoint (30409, % of the inverter's rated power, + charge / - discharge,
    # which runs the inverter in Grid First) and remote control on (30407) in the right order. "release" clears 30407,
    # the VPP schedule count (30411) and 30100: the inverter's own mode again - authority left on alone puts a WIT in
    # VPP standby (the grid carries the house). The integration's own "hold" is a +1 % schedule for 2 hours, which
    # charges a little from the grid and runs out: Energy Pilot holds instead with the inverter's own on-grid discharge
    # floor (30405, also what ShinePhone sets) raised to the level, released - the sun still fills it. The floor and
    # the charge stop (30404) are EEPROM: written in steps only (eeprom_floor), and the integration skips a write of the
    # value it already holds. Not reasserted every 30 minutes: 30100/30411 are EEPROM too, and 30407 doesn't run out
    # unless its duration (30408, disabled by default) is set - set to 0 (no end) when the owner has turned it on.
    "growatt_modbus": {
        "name": "Growatt WIT (Growatt Modbus, VPP)", "platform": "growatt_modbus",
        "match": r"mode_vpp$|on_grid_discharge_cutoff_soc$",
        "reassert_s": 4 * 3600,
        "eeprom_floor": True,
        "normal": [("growatt_modbus.set_battery_mode", "service", {"device_id": "{device_id}", "mode": "release"}),
                   (r"number\..*on_grid_discharge_cutoff_soc$", "number", "{min_soc}"),
                   (r"number\..*(?<!dis)charge_cutoff_soc$", "number", "100")],
        "hold": [("growatt_modbus.set_battery_mode", "service", {"device_id": "{device_id}", "mode": "release"}),
                 (r"number\..*on_grid_discharge_cutoff_soc$", "number", "{soc_hold}"),
                 (r"number\..*(?<!dis)charge_cutoff_soc$", "number", "100")],
        "charge": [(r"number\..*(?<!dis)charge_cutoff_soc$", "number", "{target}"),
                   (r"number\..*remote_power_control_charging_time$", "number", "0"),
                   ("growatt_modbus.set_battery_mode", "service", {"device_id": "{device_id}", "mode": "charge", "power_percent": "{rate_pct}"})],
        # Selling from the battery (only when the user turns it on): down to the target at the power asked.
        "export": [(r"number\..*on_grid_discharge_cutoff_soc$", "number", "{target}"),
                   (r"number\..*remote_power_control_charging_time$", "number", "0"),
                   ("growatt_modbus.set_battery_mode", "service", {"device_id": "{device_id}", "mode": "discharge", "power_percent": "{rate_pct}"})],
        "optional": [r"number\..*remote_power_control_charging_time$"],
    },
    # Solinteg (MHT/MHS) through SolaX Modbus: "EMS BattCtrl" runs the battery at a set power in kW (minus = charging,
    # plus = giving), "EMS General" is its own self-use. Hold is BattCtrl at 0 kW - it keeps the sun out too, so sun the
    # plan didn't foresee is let in by Controller._sun_into_hold (#92, an owner's own write-up of the same).
    "solinteg_solax": {
        # The power target in 0.1 kW ("{power_kw1}"): the inverter rounds to 100 W (#207)
        "name": "Solinteg (SolaX Modbus)", "platform": "solax_modbus", "match": r"ems_battctrl_charge_discharge_power_target",
        "models": r"solinteg|\bMH[ST]",
        "sun_in_hold": True,  # its hold keeps the sun out: unforeseen sun is let in (Controller._sun_into_hold)
        # The mode first, then the power: switching the mode resets the power (an owner's experience, #92) - the
        # 1.5 s between writes is the pause the inverter needs.
        "normal": [(r"select\..*working_mode$", "select", "EMS General")],
        "hold": [(r"select\..*working_mode$", "select", "EMS BattCtrl"),
                 (r"number\..*ems_battctrl_charge_discharge_power_target$", "number", "0")],
        "hold_sun": [(r"select\..*working_mode$", "select", "EMS BattCtrl"),
                     (r"number\..*ems_battctrl_charge_discharge_power_target$", "number", "0")],  # (the same: it keeps the sun out - selling it works)
        "charge": [(r"select\..*working_mode$", "select", "EMS BattCtrl"),
                   (r"number\..*ems_battctrl_charge_discharge_power_target$", "number", "-{power_kw1}")],
        "export": [(r"select\..*working_mode$", "select", "EMS BattCtrl"),
                   (r"number\..*ems_battctrl_charge_discharge_power_target$", "number", "{power_kw1}")],
    },
    # Off-grid inverters through ESPHome: normal = SBU + charger solar only (else the grid fills it at night); hold =
    # output from the grid (UTI/SUB) - the battery rests, the sun may still fill it, and it is still the UPS; charge =
    # the grid charges too. They can't feed the grid: no export. No stop level of their own - EP ends a charge.
    "offgrid_esphome": {
        "name": "Off-grid inverter (Growatt SPF / SRNE / Voltronic, ESPHome)",
        "not_for": ("zendure_ha", "zendure_local", "solplanet"),  # their words half fit it, their controls don't (#200)
        "match": r"output_(source_)?pri?ority|inverter_priority|charge_source|charger?_(source_)?pri?ority|source_priority_(output|charge)|srne|spf|axpert|pipsolar|voltronic",
        "normal": [(_CHG, "select", "re:only"), (_OUT, "select", r"re:sbu|battery.?first|sol\w*\W+batt\w*\W+util")],
        "hold": [(_CHG, "select", "re:only"), (_OUT, "select", r"re:^(uti|line|utility|sub)|sol\w*\W+util\w*\W+batt")],
        "charge": [(_OUT, "select", r"re:^(uti|line|utility|sub)|sol\w*\W+util\w*\W+batt"), (_CUR, "number", "{charge_a}"),
                   (_CHG, "select", "re:util|hybrid|mains|snu")],
        "restore_charge": [_CUR], "optional": [_CUR],
    },
    # Luxpower / EG4 through MonitorMySolar (its v4 source): AC charge and forced discharge switches with their SOC
    # limits. Lux runs them only inside their time windows: window 1 set to 00:00-23:59 once (as the luxpower profile).
    "monitormysolar": {
        "name": "Luxpower / EG4 (MonitorMySolar)", "match": r"accharge|forceddischg|acchgsoclimit",
        "normal": [(r"switch\.(.*_)?accharge$", "off", None), (r"switch\.(.*_)?forceddischg$", "off", None),
                   (r"number\.(.*_)?eod$", "number", "{min_soc}"), (r"number\.(.*_)?dischgpowerpercentcmd$", "number", "100")],
        "hold": [(r"switch\.(.*_)?accharge$", "off", None), (r"switch\.(.*_)?forceddischg$", "off", None),
                 (r"number\.(.*_)?eod$", "number", "{soc}"), (r"number\.(.*_)?dischgpowerpercentcmd$", "number", "0")],
        "charge": [(r"switch\.(.*_)?forceddischg$", "off", None), (r"number\.(.*_)?acchgsoclimit$", "number", "{target}"),
                   (r"switch\.(.*_)?accharge$", "on", None)],
        "export": [(r"switch\.(.*_)?accharge$", "off", None), (r"number\.(.*_)?dischgpowerpercentcmd$", "number", "100"),
                   (r"switch\.(.*_)?feedingrid$", "on", None), (r"number\.(.*_)?forceddischgsoclimit$", "number", "{target}"),
                   (r"switch\.(.*_)?forceddischg$", "on", None)],
        "optional": [r"switch\.(.*_)?feedingrid$"],
        "restore": [r"switch\.(.*_)?feedingrid$"],  # the owner's own feed-in setting, back after selling
    },
    # Voltronic / Axpert through docker-voltronic-homeassistant (MQTT): no entities to set - raw commands on its topic
    # (its README). Can't be found by itself (no controls to see): chosen by hand.
    "voltronic_mqtt": {
        "name": "Voltronic/Axpert (docker-voltronic MQTT)", "match": r"voltronic|axpert",
        "normal": [("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "PCP03"}),
                   ("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "POP02"})],
        "hold": [("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "PCP03"}),
                 ("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "POP00"})],
        "charge": [("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "POP00"}),
                   ("mqtt.publish", "service", {"topic": "homeassistant/sensor/voltronic", "payload": "PCP02"})],
    },
    # Fronius GEN24/Tauro/Verto through Home Assistant's own Fronius integration, with "Inverter control via Modbus"
    # turned on at the inverter (#186). Battery charge and discharge limits in % of the most it can (-100 … 100; a
    # negative discharge limit forces a charge, a negative charge limit a discharge), each with its own switch, and a
    # switch for charging from the grid. Both limits on: their sum must not go below 0 - so the other one is set to 100
    # first. Normal is both at 100 with the switches on (off would hand over to the next in the inverter's own list).
    "fronius": {
        "name": "Fronius GEN24 (Modbus control)",
        "match": r"tk_battery_discharge_power_limit|battery_discharge_power_limit$",
        "source": "integration",
        "platform": "fronius",
        "rate_ref": _FR_REF,  # {rate} in % of this sensor's power when it is there (control: rate_ref_w)
        "normal": [(_FR_CH, "number", "100"), (_FR_DIS, "number", "100"), (_FR_CH_ON, "on", None), (_FR_DIS_ON, "on", None),
                   (_FR_GRID, "off", None)],
        # normal, but the battery gives no more than the house uses (a car charging that it mustn't feed, #462)
        "normal_house": [(_FR_CH, "number", "100"), (_FR_DIS, "number", "{house_rate}"), (_FR_CH_ON, "on", None), (_FR_DIS_ON, "on", None),
                         (_FR_GRID, "off", None)],
        "hold": [(_FR_CH, "number", "100"), (_FR_DIS, "number", "0"), (_FR_CH_ON, "on", None), (_FR_DIS_ON, "on", None),
                 (_FR_GRID, "off", None)],
        "charge": [(_FR_CH, "number", "100"), (_FR_DIS, "number", "-{rate}"), (_FR_CH_ON, "on", None), (_FR_DIS_ON, "on", None),
                   (_FR_GRID, "on", None)],
        "export": [(_FR_DIS, "number", "100"), (_FR_CH, "number", "-{rate}"), (_FR_DIS_ON, "on", None), (_FR_CH_ON, "on", None),
                   (_FR_GRID, "off", None)],
    },
    # Zendure SolarFlow / Hyper through Zendure's own integration (Zendure-HA): its "Zendure Manager" - Operation and a
    # signed manual power (+ discharges, - charges). Needs the P1 meter set in the integration.
    "zendure_ha": {
        "name": "Zendure SolarFlow/Hyper (Zendure-HA)",
        "match": r"zendure_manager|manual_power",
        "normal": [(r"select\..*_operation$", "select", "smart")],
        "hold": [(r"select\..*_operation$", "select", "store_solar")],
        "charge": [(r"number\..*manual_power$", "number", "-{power_w}"), (r"select\..*_operation$", "select", "manual")],
        "export": [(r"number\..*manual_power$", "number", "{power_w}"), (r"select\..*_operation$", "select", "manual")],
    },
    # Zendure SolarFlow/Hyper through Zendure RestAPI (windsurf/hassio-zendure-restapi, #312): its Operation mode
    # select, and in manual mode its Manual power (+ charges, - discharges; a setting of its own controller, not the
    # device's). A battery in a cluster is steered through the cluster's select (control._zendure_cluster).
    "zendure_restapi": {
        "name": "Zendure SolarFlow/Hyper (Zendure RestAPI)",
        "platform": "zendure_restapi",
        "match": r"_manual_power$",  # never a water heater's operation mode alone
        "normal": [(r"select\..*_operation_mode$", "select", "smart_matching")],
        "hold": [(r"select\..*_operation_mode$", "select", "standby")],
        "charge": [(r"number\..*_manual_power$", "number", "{power_w}"), (r"select\..*_operation_mode$", "select", "manual")],
        "export": [(r"number\..*_manual_power$", "number", "-{power_w}"), (r"select\..*_operation_mode$", "select", "manual")],
    },
    # EcoFlow PowerOcean through ecoflow-energy-ha's local Modbus entry: the switch hands control over, the mode and a
    # setpoint (+ charges). Off again = its own Automatic. The switch starts off after a restart: written again.
    "ecoflow_energy": {
        "name": "EcoFlow PowerOcean (local Modbus)",
        "match": r"modbus_control|battery_power_setpoint",
        "reassert_s": 120,
        "normal": [(r"switch\..*modbus_control$", "off", None)],
        "hold": [(r"switch\..*modbus_control$", "on", None), (r"select\..*battery_mode$", "select", "hold")],
        "charge": [(r"switch\..*modbus_control$", "on", None),
                   (r"number\..*(battery_power_setpoint|local_battery_setpoint_w)$", "number", "{power_w}"),
                   (r"select\..*battery_mode$", "select", "charge")],
        "export": [(r"switch\..*modbus_control$", "on", None),
                   (r"number\..*(battery_power_setpoint|local_battery_setpoint_w)$", "number", "-{power_w}"),
                   (r"select\..*battery_mode$", "select", "discharge")],
    },
    # EcoFlow PowerOcean through ef_powerocean_tcpmodbus (local Modbus TCP): a battery mode select with its own words,
    # and the charge and discharge power. Taken from a user's own working setup (#123 in the reports).
    "ef_powerocean": {
        "name": "EcoFlow PowerOcean (ef_powerocean_tcpmodbus)",
        "match": r"powerocean_battery_mode$",
        "source": "integration",
        "platform": "ef_powerocean_tcpmodbus",
        "normal": [(r"select\..*battery_mode$", "select", "re:^automatic$")],
        "hold": [(r"select\..*battery_mode$", "select", "re:^hold_battery$")],
        "charge": [(r"number\..*battery_charge_power$", "number", "{power_w}"),
                   (r"select\..*battery_mode$", "select", "re:^charge_battery$")],
        "export": [(r"number\..*battery_discharge_power$", "number", "{power_w}"),
                   (r"select\..*battery_mode$", "select", "re:^export_to_grid$")],
    },
    # Marstek Venus E through its local API (taurgis/has-marstek-local-api, domain marstek): the select takes only
    # auto/ai/ups - passive mode is a service with a duration, so it falls back to auto by itself within 15 minutes.
    "marstek": {
        "name": "Marstek Venus (local API)",
        "match": r"marstek",
        "reassert_s": 300,
        "keepalive": True,
        "normal": [(r"select\..*operating_mode$", "select", "auto")],
        "hold": [("marstek.set_passive_mode", "service", {"device_id": "{device_id}", "power": 0, "duration": 900})],
        "charge": [("marstek.set_passive_mode", "service", {"device_id": "{device_id}", "power": "-{power_w}", "duration": 900})],
        "export": [("marstek.set_passive_mode", "service", {"device_id": "{device_id}", "power": "{power_w}", "duration": 900})],
    },
    # Marstek Venus through jaapp's local API integration (jaapp/ha-marstek-local-api, domain marstek_local_api, #119):
    # the same passive mode as a service of its own (power in W, negative = charging; a duration), checked in its
    # source - and its "Auto mode" button for normal.
    "marstek_local_api": {
        "name": "Marstek Venus (local API, jaapp)",
        "platform": "marstek_local_api",
        "match": r"marstek",
        "source": "integration",
        "reassert_s": 300,
        "keepalive": True,
        "normal": [(r"button\..*_auto_mode$", "press", None)],
        "hold": [("marstek_local_api.set_passive_mode", "service", {"device_id": "{device_id}", "power": 0, "duration": 900})],
        "charge": [("marstek_local_api.set_passive_mode", "service", {"device_id": "{device_id}", "power": "-{power_w}", "duration": 900})],
        "export": [("marstek_local_api.set_passive_mode", "service", {"device_id": "{device_id}", "power": "{power_w}", "duration": 900})],
        # Without a Marstek meter (P1/CT) its Auto mode idles at 0 W (#119): with "Energy Pilot covers the house" on,
        # normal is passive mode, its power following the house (follow.py) - re-sent before the 15 minutes run out
        "follow_start": [("marstek_local_api.set_passive_mode", "service", {"device_id": "{device_id}", "power": 0, "duration": 900})],
        "follow_call": [("marstek_local_api.set_passive_mode", "service", {"device_id": "{device_id}", "power": "{power_w}", "duration": 900})],
    },
    # HomeWizard Plug-In Battery through HA's own homewizard integration (P1 meter): one select on the meter steers
    # the battery group - "zero" (net zero, its own), "to_full" (charge from the grid now), "standby", and on newer
    # firmware "zero_charge_only" (sun may fill it, never discharges). Checked in HA core's homewizard/select.py and
    # python-homewizard-energy's Batteries.Mode. Its name is translated ("Battery group charging strategy").
    "homewizard": {
        "name": "HomeWizard Plug-In Battery",
        "platform": "homewizard",
        "match": r"select\..*(strateg|battery_group|batterijgroep|batteriegruppe)",
        "source": "integration",
        "normal": [(r"select\..*(strateg|battery_group|batterijgroep|batteriegruppe)", "select", "re:^zero$")],
        "hold": [(r"select\..*(strateg|battery_group|batterijgroep|batteriegruppe)", "select", "re:^zero_charge_only$||^standby$")],
        "charge": [(r"select\..*(strateg|battery_group|batterijgroep|batteriegruppe)", "select", "re:^to_full$")],
    },
    # Anker SOLIX Solarbank 4 E5000 Pro / Max / Max AC (anker-charging/ha-anker-solix-official, Anker's own, local
    # Modbus TCP) - checked in its source (1.5.1). "third_party_control" + Grid Flow + Power Control; the option values
    # are its translation keys. Power Control isn't read back, so it is written again every 5 minutes.
    "anker_solix_official": {
        "name": "Anker SOLIX (official, Modbus)",
        "match": r"anker_solix_official|third_party_controlled",
        "source": "integration",
        "reassert_s": 300,
        "keepalive": True,
        "normal": [(r"select\..*operating_mode", "select", "self_consumption")],
        "hold": [(r"select\..*operating_mode", "select", "third_party_control"),
                 (r"select\..*(_grid_flow|battery_power_direction)$", "select", "charge"),
                 (r"number\..*(_power_control|battery_power_setpoint)$", "number", "0")],
        "charge": [(r"select\..*operating_mode", "select", "third_party_control"),
                   (r"select\..*(_grid_flow|battery_power_direction)$", "select", "charge"),
                   (r"number\..*(_power_control|battery_power_setpoint)$", "number", "{power_w}")],
        "export": [(r"select\..*operating_mode", "select", "third_party_control"),
                   (r"select\..*(_grid_flow|battery_power_direction)$", "select", "discharge"),
                   (r"number\..*(_power_control|battery_power_setpoint)$", "number", "{power_w}")],
    },
    "anker_solix": {
        "name": "Anker SOLIX (Solarbank)",
        "match": r"solarbank|anker_solix",
        "source": "integration",
        "normal": [(r"select\..*_(preset_)?usage_mode$", "select", "re:^smart(meter)?$")],
        "hold": [(r"select\..*_(preset_)?usage_mode$", "select", "manual"), (r"number\..*_(system_load_preset|preset_system_output_power)$", "number", "0")],
        "charge": [(r"select\..*_(preset_)?usage_mode$", "select", "backup")],
        "export": [(r"select\..*_(preset_)?usage_mode$", "select", "manual"), (r"number\..*_(system_load_preset|preset_system_output_power)$", "number", "{power_w}")],
    },
    # GivEnergy through GivTCP (britkat1980/giv_tcp, MQTT: select.givtcp_<serial>_mode …), checked in its source (3.6.14).
    # Not its "Force Charge"/"Force Export": those put the old settings back by themselves afterwards and would undo
    # Energy Pilot's. Instead: the mode, charge/discharge slot 1 and the rates (W; GivTCP rounds them to whole % of the
    # battery, at most 50 %). Hold: discharge rate 0 - the sun may still charge. "Eco" sets the reserve to 4 %:
    # Energy Pilot keeps its own minimum. The inverter stops at the lower of the targets: slot 1's is set too (#576).
    # The target only counts with "Enable charge target" on (Predbat's charge_limit_enable) - turned on to charge.
    "givtcp": {
        "name": "GivEnergy (GivTCP)",
        "match": r"givtcp",
        "source": "integration",
        "normal": [(r"select\..*givtcp\d?_[a-z0-9]+_mode$", "select", "Eco"), (r"switch\..*enable_charge_schedule$", "off", None),
                   (r"switch\..*enable_discharge_schedule$", "off", None),
                   (r"number\..*battery_charge_rate$", "number", "{max_charge_w}"), (r"number\..*battery_discharge_rate$", "number", "{max_power_w}")],
        "hold": [(r"select\..*givtcp\d?_[a-z0-9]+_mode$", "select", "Eco"), (r"switch\..*enable_charge_schedule$", "off", None),
                 (r"switch\..*enable_discharge_schedule$", "off", None),
                 (r"number\..*battery_charge_rate$", "number", "{max_charge_w}"), (r"number\..*battery_discharge_rate$", "number", "0")],
        "charge": [(r"select\..*givtcp\d?_[a-z0-9]+_mode$", "select", "Eco"), (r"number\..*givtcp\d?_[a-z0-9]+_target_soc$", "number", "{target}"),
                   (r"number\..*charge_target_soc_1$", "number", "{target}"),
                   (r"select\..*charge_start_time_slot_1$", "select", "{lease_from}:00"), (r"select\..*charge_end_time_slot_1$", "select", "{lease_to}:00"),
                   (r"number\..*battery_charge_rate$", "number", "{power_w}"), (r"switch\..*enable_charge_target$", "on", None),
                   (r"switch\..*enable_charge_schedule$", "on", None)],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"select\..*discharge_start_time_slot_1$", "select", "{lease_from}:00"),
                   (r"select\..*discharge_end_time_slot_1$", "select", "{lease_to}:00"),
                   (r"number\..*battery_discharge_rate$", "number", "{power_w}"), (r"switch\..*enable_discharge_schedule$", "on", None),
                   (r"select\..*givtcp\d?_[a-z0-9]+_mode$", "select", "Timed Export")],
        "optional": [r"switch\..*enable_charge_target$", r"number\..*charge_target_soc_1$", r"switch\..*enable_discharge_schedule$"],
    },
    # GivEnergy (cdpuk/givenergy-local): charging is a "timed charge" (service, needs the inverter's device_id) with
    # a charge target; hold pauses discharging.
    "givenergy_local": {
        "name": "GivEnergy (GivEnergy Local)",
        "match": r"givenergy",
        "source": "integration",
        "normal": [("givenergy_local.activate_mode_eco", "service", {"device_id": "{device_id}"}), ("givenergy_local.disable_timed_charge", "service", {"device_id": "{device_id}"}),
                   (r"select\..*battery_pause_mode$", "select", "Not Paused"), (r"number\..*battery_charge_power_limit$", "number", "{max_charge_w}"),
                   (r"number\..*battery_discharge_power_limit$", "number", "{max_power_w}")],
        "hold": [("givenergy_local.activate_mode_eco", "service", {"device_id": "{device_id}"}), ("givenergy_local.disable_timed_charge", "service", {"device_id": "{device_id}"}),
                 (r"select\..*battery_pause_mode$", "select", "Pause Discharge"), (r"number\..*battery_charge_power_limit$", "number", "{max_charge_w}"),
                 (r"number\..*battery_discharge_power_limit$", "number", "0")],  # no pause mode on older firmware: the limit at 0 holds
        "charge": [(r"select\..*battery_pause_mode$", "select", "Not Paused"),
                   (r"number\..*battery_charge_power_limit$", "number", "{power_w}"),
                   ("givenergy_local.enable_timed_charge", "service",
                    {"device_id": "{device_id}", "start_time": "{lease_from}", "end_time": "{lease_to}", "charge_target": "{target}"})],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"select\..*battery_pause_mode$", "select", "Not Paused"), (r"number\..*battery_discharge_power_limit$", "number", "{power_w}"),
                   ("givenergy_local.activate_mode_timed_export", "service", {"device_id": "{device_id}", "start_time": "{lease_from}", "end_time": "{lease_to}"})],
        # The pause mode only comes with firmware that has it (#92); the power limits always come
        "optional": [r"number\..*battery_charge_power_limit$", r"select\..*battery_pause_mode$"],
    },
    # Solis (Pho3niX90/solis_modbus): remote-control force charge with its power and timeout (1-30 min, so it is
    # re-sent every 10 minutes); hold is a force charge at 0 W, which stops discharging.
    "solis_modbus": {
        "name": "Solis (Solis Modbus)",
        "match": r"solis",
        "source": "integration",
        # Written again every 4 minutes: its remote control was seen dropping back to None after about 5 (#352)
        "reassert_s": 240,
        "keepalive": True,  # the timer only starts again when written - so written even if HA shows the value
        "normal": [(r"select\..*rc_force_charge_discharge$", "select", "None")],
        "hold": [(r"select\..*rc_force_charge_discharge$", "select", "Solis RC Force Battery Charge"),
                 (r"number\..*rc_force_battery_charge_power$", "number", "0"), (r"number\..*rc_timeout$", "number", "30")],
        "charge": [(r"select\..*rc_force_charge_discharge$", "select", "Solis RC Force Battery Charge"),
                   (r"number\..*rc_force_battery_charge_power$", "number", "{power_w}"), (r"number\..*rc_timeout$", "number", "30")],
        # Selling from the battery (only when the user turns it on): checked in the integration's source.
        "export": [(r"select\..*rc_force_charge_discharge$", "select", "Solis RC Force Battery Discharge"),
                   (r"number\..*rc_force_battery_discharge_power$", "number", "{power_w}"),
                   (r"number\..*rc_timeout$", "number", "30")],
    },
    # Solis through SolisCloud (the "solis" integration with its control entities, #240): no remote control, only
    # the Energy Storage Control Switch, the backup reserve and three timed charge and discharge slots (time + current)
    # that its "Update timed charge/discharge" button sends. A grid charge is slot 1 over the plan's block (it ends by
    # itself), selling is discharge slot 1; hold is Backup/Reserve at the level now. Through the cloud: slow, and not
    # written again (nothing times out). Not yet tested on a real inverter - the self-test shows each step.
    "solis_cloud": {
        "name": "Solis (SolisCloud)",
        "platform": "solis",
        "match": r"update_timed_charge_discharge$",
        "source": "integration",
        "normal": [(r"select\..*energy_storage_control_switch$", "select", "re:self.?use.*no grid||^self.?use$||self.?use")],
        "hold": [(r"number\..*backup_soc$", "number", "{soc_hold}"),
                 (r"select\..*energy_storage_control_switch$", "select", "re:backup.*no grid||backup")],
        # The slots first, then the button that sends them, the mode last: plain Self-Use runs the timed slots and may
        # charge from the grid ("Self-Use - No Grid Charging" and "... No Timed Charge/Discharge" would block it)
        "charge": [(r"number\..*timed_discharge_current_1$", "number", "0"),
                   (r"time\..*timed_discharge_start_1$", "time", "{park2_from}"), (r"time\..*timed_discharge_end_1$", "time", "{park2_to}"),
                   (r"time\..*timed_charge_start_1$", "time", "{lease_from}"), (r"time\..*timed_charge_end_1$", "time", "{lease_to}"),
                   (r"number\..*timed_charge_current_1$", "number", "{charge_a}"),
                   (r"button\..*update_timed_charge_discharge$", "press", None),
                   (r"select\..*energy_storage_control_switch$", "select", "re:^self.?use$||self.?use(?!.*no (grid|timed))")],
        "export": [(r"number\..*timed_charge_current_1$", "number", "0"),
                   (r"time\..*timed_charge_start_1$", "time", "{park1_from}"), (r"time\..*timed_charge_end_1$", "time", "{park1_to}"),
                   (r"time\..*timed_discharge_start_1$", "time", "{lease_from}"), (r"time\..*timed_discharge_end_1$", "time", "{lease_to}"),
                   (r"number\..*timed_discharge_current_1$", "number", "{charge_a}"),
                   (r"button\..*update_timed_charge_discharge$", "press", None),
                   (r"select\..*energy_storage_control_switch$", "select", "re:^self.?use$||self.?use(?!.*no (grid|timed))")],
    },
    # GoodWe (Home Assistant's own goodwe integration, ET/EH/BT/BH hybrids): the inverter's operation mode, with the
    # eco mode power (% of the inverter's power) and the eco mode level (%) - written first, the mode reads them when it
    # is set. Checked by a user in New Zealand (GoodWe ET, own profile: normal, keep and charge all green).
    "goodwe": {
        "name": "GoodWe (ET/EH/BT/BH)",
        "match": r"goodwe|inverter_operation_mode|eco_mode_power",
        "source": "integration",
        "normal": [(r"select\..*(inverter_)?operation_mode$", "select", "re:^general")],
        "hold": [(r"number\..*eco_mode_power$", "number", "0"),
                 (r"select\..*(inverter_)?operation_mode$", "select", "re:^eco.?discharge")],
        "charge": [(r"number\..*eco_mode_power$", "number", "{rate}"), (r"number\..*eco_mode_soc$", "number", "{target}"),
                   (r"select\..*(inverter_)?operation_mode$", "select", "re:^eco.?charge")],
        # Selling from the battery (only when the user turns it on): eco discharge at a power, down to a level.
        "export": [(r"number\..*eco_mode_power$", "number", "{rate}"), (r"number\..*eco_mode_soc$", "number", "{target}"),
                   (r"select\..*(inverter_)?operation_mode$", "select", "re:^eco.?discharge")],
    },
    # GoodWe EMS (the experimental GoodWe integration, newer firmware): the EMS mode with a power limit in W - the newer
    # way GoodWe controls its inverters, next to the operation mode above (some show both; the operation mode is picked
    # by itself, EMS is chosen in the settings). Entity names from a user's GW10KL-ET; the self-test checks each step.
    "goodwe_ems": {
        "name": "GoodWe EMS (experimental integration)",
        "match": r"ems_mode|ems_power_limit",
        "source": "integration",
        "normal": [(r"select\..*ems_mode$", "select", "re:^auto$")],
        # Hold: "conserve" - the battery isn't discharged, but the sun still charges it. "battery_standby" stopped it
        # altogether, so a sunny day's surplus went to the grid instead of the battery (#371). Standby only where the
        # inverter has no conserve.
        "hold": [(r"select\..*ems_mode$", "select", "re:^conserve$|^battery_standby$|standby")],
        # ... but while a car charges on the sun, conserve fills the battery from the sun first and the car takes from
        # the grid (report 371): standby then - the battery rests, the sun goes to the car
        "hold_car_sun": [(r"select\..*ems_mode$", "select", "re:^battery_standby$|standby")],
        "charge": [(r"number\..*ems_power_limit$", "number", "{power_w}"),
                   (r"select\..*ems_mode$", "select", "re:^charge_battery$")],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"number\..*ems_power_limit$", "number", "{power_w}"),
                   (r"select\..*ems_mode$", "select", "re:^discharge_battery$")],
    },
    # Alpha ESS (Poshy163/homeassistant-alphaESS, cloud): charge and discharge windows by service, with the serial.
    # Alpha ESS cloud (CharlesGillanders/homeassistant-alphaESS). Its periodic schedule: times in whole quarters,
    # a period written 00:00-00:00 is deleted (and an empty list is refused), a new period needs its power in W, and
    # charge and discharge windows may not overlap. A discharge window is when the battery MAY discharge - so "hold"
    # is a discharge window far from now. The windows come from the clock (alpha_windows): charging from now for 4 h,
    # the parked windows 12 h away, each on its own quarter.
    # Kostal Plenticore (hybrid G1-G3 and BI) through Kostal Plenticore Battery Control (mbuhansen/kostal_plenticore_
    # battery_control, domain kostal_modbus_control). The inverter's battery management must be "External via protocol
    # (Modbus TCP)". The four control switches are mutually exclusive in the integration (one on turns the others off),
    # and the integration itself keeps the Modbus session alive while one is on - nothing to send again. All off hands
    # the battery back to the inverter's own self-use; Block Discharge holds the SoC (the sun may still fill it); Charge
    # Start / Discharge Start charge or discharge at the rate in watts. The integration waits Modbus timeout + 15 s
    # after a stop before it writes again, so a change of intent takes up to a minute to show.
    # With Predbat in an active control mode, Charge Start follows Predbat's best_charge_limit instead - Predbat must be
    # off (checks.py warns about it).
    "kostal_modbus_control": {
        "name": "Kostal Plenticore (Modbus)",
        "match": r"plenticore|kostal",
        "normal": [(r"switch\..*_charge_start$", "off", None), (r"switch\..*_discharge_start$", "off", None),
                   (r"switch\..*_block_charge$", "off", None), (r"switch\..*_block_discharge$", "off", None)],
        "hold": [(r"switch\..*_block_discharge$", "on", None)],
        # Holding while the plan sells the sun's surplus: Block Discharge alone lets the sun fill the battery, and the
        # switches can't be on together - so Block Charge instead. The sun covers the house and the rest is sold, as
        # planned; should a cloud leave the house short, the battery covers it rather than the grid.
        "hold_sun": [(r"switch\..*_block_charge$", "on", None)],
        "charge": [(r"number\..*_set_charge_rate$", "number", "{power_w}"), (r"switch\..*_charge_start$", "on", None)],
        # Selling from the battery (only when the user turns it on).
        "export": [(r"number\..*_set_discharge_rate$", "number", "{power_w}"), (r"switch\..*_discharge_start$", "on", None)],
        # The owner's own rates are put back after charging and selling.
        "restore_charge": [r"number\..*_set_charge_rate$"],
        "restore": [r"number\..*_set_discharge_rate$"],
        # Asleep at night ("Off") the inverter first runs StartUp and GridCheck before it charges - up to ~10 min.
        # The self-test waits for FeedIn (state 6) before it judges.
        "ready": (r"sensor\..*_inverter_state$", r"^(6|FeedIn)$"),
        # The integration's own SoC limits, which it keeps writing to the inverter while they are in use: the battery
        # won't go below the minimum or above the maximum, whatever is asked - so the plan stays inside them too.
        # 5 % and 100 % mean "not in use" (the inverter's own), which changes nothing.
        "limits": (r"number\..*_battery_minimum_soc_limit$", r"number\..*_battery_maximum_soc_limit$"),
        # The most the integration lets the battery charge or discharge (worked out from the battery's voltage and
        # current, in W): the battery's power when none is set, and the cap on what is set.
        "max_power": r"sensor\..*_battery_max_control_power$",
        # The house's main fuse in amps, as set in the integration (its own grid protection uses it): Energy Pilot's
        # import limit is set from it while that is still the 10 kW it starts with (autofix.py).
        "fuse": r"number\..*_house_fuse_size$",
        # G1-G3 are hybrids: the panels' power goes out through the same AC side as the battery's, so selling from the
        # battery in the sun is capped by the inverter's AC power (its Inverter Max Power sensor). The BI is AC-coupled.
        "sun_ac": r"^(?!.*\bbi\b)",
    },
    "alphaess": {
        "name": "Alpha ESS (cloud)",
        "match": r"alpha_?ess",
        "source": "integration",
        "normal": [("alphaess.setbatterycharge", "service", {"serial": "{serial}", "enabled": False, "cp1start": "{park_c_from}", "cp1end": "{park_c_to}",
                                                             "cp2start": "00:00", "cp2end": "00:00", "chargestopsoc": 100, "cp1power": "{max_charge_w}"}),
                   ("alphaess.setbatterydischarge", "service", {"serial": "{serial}", "enabled": False, "dp1start": "{park_d_from}", "dp1end": "{park_d_to}",
                                                                "dp2start": "00:00", "dp2end": "00:00", "dischargecutoffsoc": "{min_soc}", "dp1power": "{max_power_w}"})],
        "hold": [("alphaess.setbatterycharge", "service", {"serial": "{serial}", "enabled": False, "cp1start": "{park_c_from}", "cp1end": "{park_c_to}",
                                                           "cp2start": "00:00", "cp2end": "00:00", "chargestopsoc": 100, "cp1power": "{max_charge_w}"}),
                 ("alphaess.setbatterydischarge", "service", {"serial": "{serial}", "enabled": True, "dp1start": "{park_d_from}", "dp1end": "{park_d_to}",
                                                              "dp2start": "00:00", "dp2end": "00:00", "dischargecutoffsoc": "{soc}", "dp1power": "{max_power_w}"})],
        "charge": [("alphaess.setbatterydischarge", "service", {"serial": "{serial}", "enabled": False, "dp1start": "{park_d_from}", "dp1end": "{park_d_to}",
                                                                "dp2start": "00:00", "dp2end": "00:00", "dischargecutoffsoc": "{min_soc}", "dp1power": "{max_power_w}"}),
                   # A period may not run over midnight (start after end never starts): split in two, before and after it.
                   ("alphaess.setbatterycharge", "service", {"serial": "{serial}", "enabled": True, "cp1start": "{now_from}", "cp1end": "{now_to}",
                                                             "cp2start": "{now2_from}", "cp2end": "{now2_to}", "chargestopsoc": "{target}", "cp1power": "{power_w}"})],
    },
    # Emaldo (Power Core, Power Store …) through wertigpar's "Emaldo Battery" (HACS, domain emaldo; #321): a 15-minute
    # slot override over the cloud's encrypted channel. Charging and holding are written for the lease's window only,
    # the old overrides cleared first - should Energy Pilot stop, the slots run out and Emaldo's own AI takes over.
    # Normal is "discharge-low" over the lease: the battery covers the house down to Emaldo's own low marker, and the sun
    # still charges it (Emaldo's own words, #352) - the AI's plan in its place kept the power while the house bought from
    # the grid. "charge-100" charges on; Energy Pilot ends it at the target
    # itself (the markers are the AI's own range - left alone). Its discharge covers only the house: no selling here.
    "emaldo": {
        "name": "Emaldo (cloud)",
        "match": r"emaldo",
        "platform": "emaldo",
        "source": "integration",
        "reassert_s": 900,
        "normal": [("emaldo.reset_to_internal", "service", {"all": True}),
                   ("emaldo.set_slot_range", "service", {"start_time": "{lease_from}", "end_time": "{lease_to}", "action": "discharge-low"})],
        # Energy Pilot letting go (shadow, stopped): every override cleared - Emaldo's AI takes over at once
        "hand_back": [("emaldo.reset_to_internal", "service", {"all": True})],
        "hold": [("emaldo.reset_to_internal", "service", {"all": True}),
                 ("emaldo.set_slot_range", "service", {"start_time": "{lease_from}", "end_time": "{lease_to}", "action": "idle"})],
        "charge": [("emaldo.reset_to_internal", "service", {"all": True}),
                   ("emaldo.set_slot_range", "service", {"start_time": "{lease_from}", "end_time": "{lease_to}", "action": "charge-100"})],
    },
}

# Chargers: almost every integration has a switch to start/stop and a number for the current.
CHARGER_SWITCH = r"switch\..*(charg|enable|is_enabled|charge_control|charging_allowed|start_stop|pause|resume)"
# Switches on a charger that don't start or stop it: a mode, a lock, a light, a schedule … ("charger_operation_mode")
NOT_CHARGER_SWITCH = r"(?<![a-z0-9])(?:mode|operation|lock|locked|schedul\w*|timer|leds?|light|display|sound|notif\w*|eco|" \
                     r"boost|smart|solar|sun|phases?|balanc\w*|cable|update|debug|restart|reboot|discharg\w*|v2g|grid|" \
                     r"limit|price)(?![a-z0-9])"
CHARGER_CURRENT = r"number\..*(current|ampere|amp|charging_limit|dynamic_limit)"
CHARGER_CURRENT_SELECT = r"select\..*(current|ampere|courant|strom)"  # VEVOR (Tuya) and others: the current as a list
# Chargers by integration - from each integration's own source code. The current is in amps; {device_id} is the
# charger's device in Home Assistant. Not on the list: the generic switch + number above.
CHARGER_SERVICES = {
    "keba": {"charge": [("keba.set_current", "service", {"current": "{current}"}), ("keba.enable", "service", {})],
             "stop": [("keba.disable", "service", {})]},
    # Easee (nordicopen/easee_hass): actions with the charger's device
    # Easee charges at the lower of the charger's and the circuit's dynamic limit: both are set (the circuit's on
    # all three phases - a car on one phase takes only its own). Last, so charging has started if it's refused.
    # Easee starts late at 6 A (its firmware waits) - 7 A at the least, as evcc does
    "easee": {"min_a": 7, "charge": [("easee.set_charger_dynamic_limit", "service", {"device_id": "{device_id}", "current": "{current}"}),
                         ("easee.action_command", "service", {"device_id": "{device_id}", "action_command": "resume"}),
                         ("easee.set_circuit_dynamic_limit", "service", {"device_id": "{device_id}", "current_p1": "{current}",
                                                                          "current_p2": "{current}", "current_p3": "{current}"})],
              "stop": [("easee.action_command", "service", {"device_id": "{device_id}", "action_command": "pause"})]},
    # Zaptec (custom-components/zaptec): "Available current" and the Resume/Stop charging buttons
    # Zaptec asks for the installation's current to change at most once every 15 minutes - more often can interrupt
    # the car's charging (docs.zaptec.com, API usage guidelines; #162)
    # A Zaptec that needs authorising first (#416): "Authorize charging" before Resume - refused when it isn't waiting
    # for it, which is fine (SOFT_PRESS)
    "zaptec": {"current_every_s": 900, "charge": [(r"number\..*available_current$", "number", "{current}"),
                                                  (r"button\..*authori[sz]e_charg(e|ing)$", "press", None), (r"button\..*resume_charging$", "press", None)],
               "stop": [(r"button\..*stop_charging$", "press", None)]},
    # go-e (marq24/ha-goecharger-api2): "Requested current" and "Force state" (2 = charge, 1 = don't charge)
    # (never the load balancer's "lot_amp")
    "goecharger_api2": {"charge": [(r"number\.(?!.*lot_amp).*_amp$", "number", "{current}"), (r"select\..*_frc$", "select", "2")],
                        "stop": [(r"select\..*_frc$", "select", "1")]},
    # go-e over MQTT (syssi/homeassistant-goecharger-mqtt, #113 Energy-pilot): the same "Requested current" and
    # "Force state", here a list of words - both on by default (its Force state buttons are off by default)
    # From the shared setups, each checked in its integration's source:
    # Deye SUN-EVSE11K01/22K01 through ha-solarman's own charger profile (deye_evse.yaml, ha-solarman PR #1073): its
    # "Charging Power Limit" is the charger's register 0x0012 in watts - the current on three phases (690 W per amp),
    # and 0 stops it. Only that number on the charger's own device; the inverter's controls are never touched (#190).
    # Solarman is the Deye inverter's integration too: a charger on it is "deye_evse" only when that number is on
    # the charger's device (Controller._discover) - else it stays as it was (an owner's own template switch, #190).
    "deye_evse": {"charge": [(r"^number\..*charging_power_limit$", "number", "{watts}")],
                  "stop": [(r"^number\..*charging_power_limit$", "number", "0")]},
    # Sigenergy's AC charger (sigen): start/stop buttons by the integration's own keys (the DC charger's have the same names)
    # (any device name - the first home's was "TK"; the DC charger's buttons too: the one on the car's charger device)
    "sigen": {"onoff": True, "charge": [(r"^button\..*(?<![a-z])ac_charger_start$", "press", None), (r"^button\..*dc_charger_start$", "press", None)],
              "stop": [(r"^button\..*(?<![a-z])ac_charger_stop$", "press", None), (r"^button\..*dc_charger_stop$", "press", None)]},
    # Charge Amps (kirei/hass-chargeamps, Halo and Aura): the max current (6-32 A), then enable; disable stops
    "chargeamps": {"charge": [("chargeamps.set_max_current", "service", {"max_current": "{current}"}),
                              ("chargeamps.enable", "service", {})],
                   "stop": [("chargeamps.disable", "service", {})]},
    # DEFA Power: the connector's maximum current, then Start; Stop
    "defa_power": {"charge": [(r"^number\..*(?:current_limit|defa_power_ampere)$", "number", "{current}"),
                              (r"^button\..*start_charging$", "press", None)],
                   "stop": [(r"^button\..*stop_charging$", "press", None)]},
    # Evnex: a current profile, then "Charge now"; stop clears it and ends the session
    "evnex": {"charge": [(r"^number\..*connector_1_maximum_current$", "number", "{current}"), (r"^switch\..*charge_now$", "on", None)],
              "stop": [(r"^switch\..*charge_now$", "off", None),
                       (r"^button\..*(?:stop_charging_session|charger_stop_session)$", "press", None)]},
    # Tuya EV charger (tuya_ev_charger): the current, then its session switch
    "tuya_ev_charger": {"charge": [(r"^number\..*(?:current_setpoint|charge_current)$", "number", "{current}"),
                                   (r"^switch\..*(?:charging_session|charge_session)$", "on", None)],
                        "stop": [(r"^switch\..*(?:charging_session|charge_session)$", "off", None)]},
    "goecharger_mqtt": {"charge": [(r"number\.(?!.*lot_amp).*_amp$", "number", "{current}"), (r"select\..*_frc$", "select", "charge")],
                        "stop": [(r"select\..*_frc$", "select", "dont_charge")]},
    # Wallbox (built in): "Maximum charging current" and "Pause/resume" (on = charging)
    "wallbox": {"charge": [(r"number\..*maximum_charging_current$", "number", "{current}"), (r"switch\..*pause_resume$", "on", None)],
                "stop": [(r"switch\..*pause_resume$", "off", None)]},
    # Peblar (built in): "Charge limit" and "Charge"
    "peblar": {"charge": [(r"number\..*charge(_current)?_limit$", "number", "{current}"), (r"switch\.(?!.*always_charge).*_charge$", "on", None)],
               "stop": [(r"switch\.(?!.*always_charge).*_charge$", "off", None)]},
    # OCPP (lbbrhzn/ocpp): "Maximum Current" and "Charge Control"
    "ocpp": {"charge": [(r"number\..*maximum_current$", "number", "{current}"), (r"switch\..*charge_control$", "on", None)],
             "stop": [(r"switch\..*charge_control$", "off", None)]},
    # Alfen (leeyuentuen/alfen_wallbox): the socket's max current; 0 A pauses
    "alfen_wallbox": {"charge": [(r"number\..*power_connector_max_current_socket_1$", "number", "{current}")],
                      "stop": [(r"number\..*power_connector_max_current_socket_1$", "number", "0")]},
    # Ohme (built in): no current control - "Charge mode" max charge / paused
    # Handed back to Ohme's own smart charging when Energy Pilot lets go - "max charge" overrides the target set in the
    # Ohme app (Predbat does the same)
    "ohme": {"onoff": True,  # no current from Home Assistant: full power or nothing - the plan knows it
             "charge": [(r"select\..*charge_mode$", "select", "max_charge")], "stop": [(r"select\..*charge_mode$", "select", "paused")],
             "hand_back": [(r"select\..*charge_mode$", "select", "re:^smart")]},
    # evcc (marq24/ha-evcc): the loadpoint's "Mode" - now / off (evcc keeps its own current and phases)
    # Handed back to evcc's own planning ("smart"; "pv" in evcc before 0.200) when Energy Pilot lets go - else it would
    # stay at "off" or "now" and the owner's evcc plans would stop working.
    # "rest": between Energy Pilot's own charging evcc stays on "smart" (it switches to it itself when a car plugs in):
    # it follows the sun's surplus by its own limits, and its plans stay as a safety net. "off" only keeps the sun from
    # the car when selling it pays more than a later hour costs to buy (engine.car_sun_off).
    "evcc_intg": {"onoff": True,
                  "charge": [(r"select\..*_mode$", "select", "now")], "stop": [(r"select\..*_mode$", "select", "off")],
                  "rest": [(r"select\..*_mode$", "select", "re:^(smart|pv)$")],
                  "hand_back": [(r"select\..*_mode$", "select", "re:^(smart|pv)$")]},
    # Hypervolt (gndean/home-assistant-hypervolt-charger): "Activation Mode" starts and stops it (Plug and Charge /
    # Schedule Charge - its own schedule then decides, so keep it empty), "Max Current" the speed, Boost = full power
    # (its Eco modes would only use the sun the house battery leaves)
    # (the current mode only - never a schedule session's own "charge mode"; the integration's option is "Schedule")
    "hypervolt_charger": {"charge": [(r"select\.(?!.*schedule_session).*charge_mode$", "select", "Boost"), (r"number\..*max_current$", "number", "{current}"),
                                     (r"select\..*activation_mode$", "select", "Plug and Charge")],
                          "stop": [(r"select\..*activation_mode$", "select", "re:^schedule")]},
    # myenergi zappi (CJNE/ha-myenergi): "Charge Mode" Fast / Stopped (no current control)
    # Handed back as Eco+ when Energy Pilot lets go: "Stopped" would end the zappi's own solar diversion (Predbat)
    "myenergi": {"onoff": True,
                 "charge": [(r"select\..*charge_mode$", "select", "Fast")], "stop": [(r"select\..*charge_mode$", "select", "Stopped")],
                 "hand_back": [(r"select\..*charge_mode$", "select", "re:^eco\\+")],
                 # "Sun only": its own Eco+, which charges on the surplus alone - Fast took the full 7 kW and bought
                 # (or emptied the house battery for) whatever the sun didn't give (#268)
                 "sun": [(r"select\..*charge_mode$", "select", "re:^eco\\+")]},
}


LEAD_MIN = 30  # a new window starts this long before the quarter now: the inverter is well inside it at once
LEASE_LEAD_MIN = 90  # the inverter's own slot (Growatt, GivEnergy) starts this much earlier still: inside it also with
# a clock up to 2 hours slow. A start in the past changes nothing with a right clock - the slot is only turned on when
# the plan's block begins, and off again when it ends. (Alpha ESS runs on the cloud's clock: not needed there.)
CAP_H = 3  # a window never runs further ahead than this (in whole hours, so it isn't moved every quarter)
PAD_H = 2  # the inverter's slot ends this long after the plan's block: a clock that runs fast (21 November: a Growatt
# 70 minutes ahead, never moved to winter time) ended the slot early. Energy Pilot ends the block itself on time.


def quarter(now: Any) -> Any:
    return now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)


def window_start(now: Any) -> Any:
    """Where a new charge (or sell) window starts: a little before now, never before midnight."""
    from datetime import timedelta

    q = quarter(now)
    return max(q - timedelta(minutes=LEAD_MIN), q.replace(hour=0, minute=0))


def rate_ref_w(state: dict[str, Any] | None) -> int | None:
    """The power an inverter's % limits are taken of (a Fronius's WChaMax, #450), in W, from its sensor's state (W or
    kW). None when missing or absurd (under 1 kW, over 200 kW): {rate} then stays a share of the battery's own power."""
    st = state or {}
    try:
        v = float(st.get("state"))
    except (TypeError, ValueError):
        return None
    if str((st.get("attributes") or {}).get("unit_of_measurement") or "W").strip().lower() == "kw":
        v *= 1000
    return round(v) if 1000 <= v <= 200000 else None


def ref_rate(power_kw: float, ref_w: int) -> int:
    """{rate} against the inverter's reference: 0-100, at least 1 % while it should move at all."""
    r = 100 * power_kw * 1000 / ref_w
    return max(1, min(100, round(r))) if power_kw > 0 else 0


def alpha_windows(now: Any, start: Any = None, end: Any = None) -> dict[str, str]:
    """The inverter's own time windows. Charging (or selling) runs from where the plan's block began to where it ends:
    written once and left alone while the block lasts - not moved on every quarter (a Growatt went back to Load first
    for minutes each time its slot was moved to start at the quarter now). Without a block: from a little before now,
    75 minutes ahead (Alpha ESS: 4 h). The parked Alpha windows are 12 h away, apart."""
    from datetime import timedelta

    q = quarter(now)
    hm = lambda d: d.strftime("%H:%M")  # noqa: E731
    s = start if start is not None and start <= now and start.date() == q.date() else window_start(now)
    cap = q.replace(minute=0) + timedelta(hours=CAP_H + 1)  # 3-4 h ahead, moved once an hour at most
    if end is not None:
        alpha_end = max(min(end, cap), q + timedelta(minutes=30))
        e = max(min(end + timedelta(hours=PAD_H), cap + timedelta(hours=PAD_H)), q + timedelta(minutes=30))
    else:
        e, alpha_end = q + timedelta(minutes=75), q + timedelta(hours=4)
    if alpha_end.date() == q.date():
        win = {"now_from": hm(s), "now_to": hm(alpha_end), "now2_from": "00:00", "now2_to": "00:00"}
    elif q.hour == 23 and q.minute == 45:  # the last quarter: from midnight (period 2 stays empty)
        win = {"now_from": "00:00", "now_to": hm(alpha_end), "now2_from": "00:00", "now2_to": "00:00"}
    else:  # over midnight: until 23:45, and from 00:00 on (AlphaESS takes periods within one day only)
        win = {"now_from": hm(s), "now_to": "23:45", "now2_from": "00:00", "now2_to": hm(alpha_end)}
    # A lease: should Energy Pilot, Home Assistant or the network stop, the slot runs out and the inverter goes back to
    # its normal running by itself - an order is never left standing all day (Growatt, GivEnergy).
    ls = max(s - timedelta(minutes=LEASE_LEAD_MIN), q.replace(hour=0, minute=0))
    lease = {"lease_from": hm(ls), "lease_to": hm(e) if e.date() == q.date() else "23:59"}
    for k in ("lease_from", "lease_to"):  # as numbers too (Fox ESS's cloud scheduler takes hour and minute apart)
        lease[k + "_h"], lease[k + "_m"] = (int(x) for x in lease[k].split(":"))
    # SolPlanet's schedule: a slot starts on the hour or half hour, lasts 1-4 whole hours and stays inside the day -
    # the fixed 2-hour block now is in (00-02, 02-04 …), so it runs out by itself, and a slot written again in the same
    # block is the same slot. It moved with each half hour before, and when its clear_schedule hadn't taken yet, the
    # new slot overlapped the old one and was refused ("02:00-04:00 overlaps 02:30-04:30") - the battery then
    # discharged in Custom mode (#376). Blocks touch, never overlap. (Its own day names: "Tus", "Wen".)
    sh, sm, sdur = q.hour - q.hour % 2, 0, 2
    lease.update(sp_day=("Mon", "Tus", "Wen", "Thu", "Fri", "Sat", "Sun")[q.weekday()], sp_h=sh, sp_m=sm, sp_dur=sdur)
    return {**win, **lease,
            "park_c_from": hm(q + timedelta(hours=12)), "park_c_to": hm(q + timedelta(hours=12, minutes=15)),
            "park_d_from": hm(q + timedelta(hours=12, minutes=30)), "park_d_to": hm(q + timedelta(hours=12, minutes=45)),
            **_park_minutes(q)}


def _park_minutes(q: Any) -> dict[str, str]:
    """Two one-minute windows about 12 h from now, apart and within one day (Sofar ME: a window not in use)."""
    from datetime import timedelta

    # on a 6-hour mark (6-12 h ahead): the same windows for hours, so holding isn't the whole block written again
    # every quarter - a ZCS flicked to Auto and back on each write (#319)
    p = q + timedelta(hours=12)
    p = p.replace(hour=p.hour // 6 * 6, minute=0, second=0, microsecond=0)
    if p.hour == 23 and p.minute > 0:
        p = p.replace(minute=0)  # never over midnight
    hm = lambda d: d.strftime("%H:%M")  # noqa: E731
    return {"park1_from": hm(p), "park1_to": hm(p + timedelta(minutes=1)),
            "park2_from": hm(p + timedelta(minutes=30)), "park2_to": hm(p + timedelta(minutes=31))}


def fill(value: Any, ctx: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("txt:"):
        return value[4:]  # "txt:0": the text "0", as an integration that wants a string (E3DC's power_mode) takes it
    if isinstance(value, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
        return float(value) if "." in value else int(value)  # a plain number in a profile ("0")
    if isinstance(value, str) and "{" in value:
        if "{hold_soc" in value and isinstance(ctx.get("soc"), (int, float)):
            ctx = {**ctx, "hold_soc": min(100, round(ctx["soc"]) + 1)}  # holding: just above the level now (Deye LP1)
        if "{hold_soc_" in value and isinstance(ctx.get("hold_soc"), (int, float)):
            # "{hold_soc_90}": never above what the control takes - Luxpower's on-grid cut-off refused 97 (#172)
            ctx = {**ctx, **{f"hold_soc_{t}": min(ctx["hold_soc"], int(t)) for t in re.findall(r"\{hold_soc_(\d+)\}", value)}}
        if "{pw_" in value:  # a Powerwall's reserve: 0-80 % or 100 % (newer firmware ignores 81-99)
            # holding: at most 80 (a reserve above the level makes it buy from the grid to reach it); a charge
            # target above 80 is 100 - the plan holds it again at its own level
            h, t = ctx.get("soc_floor"), ctx.get("target")
            ctx = {**ctx, "pw_hold": min(h, 80) if isinstance(h, (int, float)) else h,
                   "pw_target": (t if t <= 80 else 100) if isinstance(t, (int, float)) else t}
        if "{power_kw1}" in value and isinstance(ctx.get("power_kw"), (int, float)):
            # to 0.1 kW: the inverter keeps its power target in 100 W steps (Solinteg) - -2.88 read back as -2.9 was
            # taken for something else setting it back (#207)
            ctx = {**ctx, "power_kw1": round(ctx["power_kw"], 1)}
        if "{rate_pct}" in value and isinstance(ctx.get("rate"), (int, float)):
            ctx = {**ctx, "rate_pct": int(min(100, max(1, round(ctx["rate"]))))}  # a whole 1-100 % (Growatt Modbus' action, #444)
        out = value.format(**{k: (round(v, 2) if isinstance(v, float) else v) for k, v in ctx.items()})
        if re.fullmatch(r"\{(serial|\w*_?id)\}", value):
            return str(out)  # an identifier stays text, even "45" (Easee refuses a number as device_id)
        try:
            return float(out) if "." in out else int(out)
        except ValueError:
            return out
    if isinstance(value, dict):
        return {k: fill(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, ctx) for v in value]
    return value


# An entity's id is in the user's language ("number.wallbox_maximal_laddningsstrom" in Swedish); the integration's own
# key for it is not ("maximum_charging_current"). The controller fills this from the entity registry: entity -> a
# second name built from that key, which the patterns are matched against as well.
ALIASES: dict[str, str] = {}


def alias_for(entity_id: str, translation_key: str | None) -> str | None:
    return f"{entity_id.split('.')[0]}.tk_{translation_key}" if translation_key else None


@functools.lru_cache(maxsize=4096)
def _rx(pattern: str, flags: int = 0) -> re.Pattern:
    """A compiled pattern, kept: the profiles hold far more patterns than re's own cache (512), which on a slow
    Home Assistant Green had them compiled again and again (#430)."""
    return re.compile(pattern, flags)


_NTH = re.compile(r"_\d+$")


def hit(pattern: str, entity: str) -> bool:
    """The pattern matches the entity's id, or its name in the integration's own words (any language)."""
    return _hit(pattern, entity, ALIASES.get(entity))


@functools.lru_cache(maxsize=1 << 17)
def _hit(pattern: str, entity: str, alias: str | None) -> bool:
    rx = _rx(pattern)
    if rx.search(entity) or (alias and rx.search(alias)):
        return True
    # Home Assistant's "_2" for a second entity of the same name (a re-added integration): the control is the same
    base = _NTH.sub("", entity)
    return base != entity and bool(rx.search(base))


def _find(pattern: str, entities: list[str]) -> str | None:
    if "." in pattern and not any(c in pattern for c in "\\*^$[(+"):
        return pattern if pattern in entities else None  # an exact entity (custom profiles)
    rx = _rx(pattern)
    return next((e for e in entities if rx.search(e)), None) or next((e for e in entities if hit(pattern, e)), None)


def check(steps: dict[str, list], entities: list[str], optional: list[str] | None = None,
          services: set[str] | None = None, regs: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """For each intent: the controls found, and the required ones that are missing. regs: the inverter's registers
    for controls its integration has no entity for (registers.py) - found too, as "register 0x1200"."""
    out = {}
    for intent, items in steps.items():
        found, missing = [], []
        for pattern, kind, _value in items:
            if kind == "service":
                ok = services is None or pattern in services
                (found if ok else missing).append({"control": pattern, "entity": pattern if ok else None, "optional": False})
                continue
            entity = _find(pattern, entities)
            if entity is None and regs and (spec := regs["controls"].get(pattern)):
                entity = f"register {spec['addr']:#06x}"
            opt = pattern in (optional or [])
            row = {"control": pattern, "entity": entity, "optional": opt}
            (found if entity or opt else missing).append(row)
        out[intent] = {"found": found, "missing": missing}
    return out


def missing(result: dict[str, dict[str, Any]]) -> list[str]:
    """Required controls that are missing. Selling is extra: without its controls the battery is still controlled,
    it just doesn't sell."""
    return [m["control"] for intent, r in result.items() if intent != "export" for m in r["missing"]]


def _s32_block(anchor: str, spec: dict[str, Any], entities: list[str], ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """Several 32-bit values that the inverter only takes in one Modbus write (a Sofar G3's passive grid power and
    battery min/max at 4487-4492, #298): one solarman.write_multiple_registers, each value high word first.
    Without the inverter's Solarman device the values go to their own entities one by one, as before."""
    if _find(anchor, entities) is None:
        return []
    try:
        vals = [int(round(float(fill(v, ctx)))) for v in spec["values"]]
    except (KeyError, TypeError, ValueError):
        return []
    if ctx.get("solarman_device"):
        words = []
        for v in vals:
            n = v & 0xFFFFFFFF  # two's complement: -20000 is 65535, 45536
            words += [n >> 16, n & 0xFFFF]
        # "whole": never split into single writes when refused - these registers only exist as one block (#298)
        return [{"domain": "solarman", "service": "write_multiple_registers", "whole": True,
                 "data": {"device": ctx["solarman_device"], ctx.get("solarman_field") or "address": spec["addr"], "values": words}}]
    out = []
    for pat, v in zip(spec.get("entities") or [], vals):
        if pat and (e := _find(pat, entities)):
            out.append({"domain": e.split(".")[0], "service": "set_value", "data": {"entity_id": e, "value": v}})
    return out


# Buttons a charger may refuse without harm: pressed in case it waits for them (Zaptec's "Authorize charging" when
# authorisation is off or already done, #416) - a refusal is let go and the rest of the command still goes.
SOFT_PRESS = (r"button\..*authori[sz]e_charg(e|ing)$",)


def soft_press(c: dict[str, Any]) -> bool:
    e = str((c.get("data") or {}).get("entity_id") or "")
    return c.get("service") == "press" and any(hit(p, e) for p in SOFT_PRESS)


def resolve(steps: list, entities: list[str], ctx: dict[str, Any], regs: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The service calls a list of steps means for these entities (steps whose control isn't there are left out).
    regs: a control without an entity is written to the inverter's register instead (registers.py)."""
    from . import registers

    if ctx.get("emma_device") and "tou_charge" not in ctx:
        # The EMMA's TOU periods (#278): today's weekday only (1 = Monday), so nothing repeats tomorrow. The charge
        # runs over the plan's block (the lease: it ends by itself), the hold has only a minute at midnight.
        from datetime import datetime as _dt

        d = _dt.now().isoweekday()
        a, z = ctx.get("lease_from") or _dt.now().strftime("%H:%M"), ctx.get("lease_to") or "23:59"
        z = "24:00" if z in ("23:59", "00:00") else z
        ctx = {**ctx, "tou_charge": f"{a}-{z}/{d}/+", "tou_hold": f"00:00-00:01/{d}/+"}
    if "target" in ctx and "target_below_full" not in ctx:
        try:  # a level that must stay under another set to 100 (SolPlanet's SOC min under its SOC max, #277)
            ctx = {**ctx, "target_below_full": min(99, round(float(ctx["target"])))}
        except (TypeError, ValueError):
            pass
    calls = []
    for pattern, kind, value in steps:
        if kind == "s32_block":
            calls += _s32_block(pattern, value, entities, ctx)
            continue
        if kind == "service":
            domain, service = pattern.split(".", 1)
            try:
                calls.append({"domain": domain, "service": service, "data": fill(value, ctx)})
            except KeyError:  # a value this round doesn't give (no device here): the step is left out
                pass
            continue
        entity = _find(pattern, entities)
        if entity is None:
            spec = regs["controls"].get(pattern) if regs else None
            if spec is not None and regs.get("device"):
                try:
                    want = fill(value, ctx)
                except KeyError:
                    continue
                if kind == "time" and isinstance(want, str) and want.count(":") == 2:
                    want = want.rsplit(":", 1)[0]
                word = registers.encode(spec, kind, want, ctx, (regs.get("raw") or {}).get(spec["addr"]))
                if word is not None:
                    domain, service = registers.SOLARMAN_WRITE.split(".", 1)
                    calls.append({"domain": domain, "service": service,
                                  "data": {"device": regs["device"], regs.get("field") or "address": spec["addr"], "values": [word]}})
            continue
        domain = entity.split(".")[0]
        if kind == "select":
            calls.append({"domain": domain, "service": "select_option", "data": {"entity_id": entity, "option": str(fill(value, ctx))}})
        elif kind == "number":
            try:
                calls.append({"domain": domain, "service": "set_value", "data": {"entity_id": entity, "value": fill(value, ctx)}})
            except KeyError:  # a value this plan doesn't give (no {charge_a} for a second inverter of another make)
                continue
        elif kind == "grid":
            # Deye's global grid-charge switch follows the setting "may charge from the grid" - set, not toggled:
            # the programmes decide when (each "Grid" or "Disabled").
            on = bool(ctx.get("grid_charge", True))
            calls.append({"domain": domain, "service": "turn_on" if on else "turn_off", "data": {"entity_id": entity}})
        elif kind in ("on", "off") and domain == "select":
            calls.append({"domain": domain, "service": "select_option", "data": {"entity_id": entity, "option": "Enabled" if kind == "on" else "Disabled"}})
        elif kind in ("on", "off"):
            calls.append({"domain": domain, "service": f"turn_{kind}", "data": {"entity_id": entity}})
        elif kind == "press":
            calls.append({"domain": domain, "service": "press", "data": {"entity_id": entity}})
        elif kind == "script":
            # The owner's own script (an inverter Energy Pilot has no profile for - Fronius, Anker X1, sofar2mqtt …):
            # run with what the plan wants as its variables, the way Predbat calls its *_service scripts.
            keys = ("target", "soc", "min_soc", "power_w", "power_kw", "export_w", "max_power_w", "max_charge_w")
            calls.append({"domain": "script", "service": "turn_on",
                          "data": {"entity_id": entity, "variables": {k: ctx[k] for k in keys if k in ctx}}})
        elif kind == "time":  # a time entity (SolaX Gen3's charge window): "HH:MM" from the context
            t = str(fill(value, ctx))
            calls.append({"domain": "time", "service": "set_value", "data": {"entity_id": entity, "time": t if t.count(":") == 2 else t + ":00"}})
    if regs and regs.get("block"):
        # only a whole block (every value from this plan) - never filled from readings up to half an hour old
        calls = registers.merge(calls, regs["block"], None, regs.get("field") or "address")
    return calls


_GUESSED: dict[tuple, str | None] = {}


def guess_profile(entities: list[str], platforms: set[str], model: str | None = None,
                  by_register: set[str] | None = None) -> str | None:
    """The built-in profile for the inverter in this home: its model first, then its integration or entity names.
    by_register: profiles whose controls were found in the inverter's own registers (registers.py) - they fit.
    Kept per answer: the status and the panel ask for it again and again with the same entities (#430)."""
    entities = list(entities)
    key = (tuple(entities), frozenset(platforms), model, frozenset(by_register or ()),
           tuple(ALIASES.get(e) for e in entities))  # (a changed name in the integration's own words counts too)
    if key in _GUESSED:
        return _GUESSED[key]
    if len(_GUESSED) > 256:
        _GUESSED.clear()
    _GUESSED[key] = out = _guess_profile(entities, set(platforms), model, by_register)
    return out


def _guess_profile(entities: list[str], platforms: set[str], model: str | None = None,
                   by_register: set[str] | None = None) -> str | None:
    auto = {k: p for k, p in PROFILES.items() if not p.get("manual_only")}  # some are only ever picked by hand
    regs_ok = by_register or set()

    def fits(p: dict) -> bool:
        if any(PROFILES.get(k) is p for k in regs_ok):
            return True
        hits = [s for steps in (p["normal"], p["hold"], p["charge"]) for s in steps if s[1] != "service"]
        if not hits:
            return True  # all by services (Alpha ESS): the integration's name is all there is
        return sum(1 for pat, _k, _v in hits if any(hit(pat, e) for e in entities)) >= max(1, len(hits) // 2)

    if model:
        # The model only counts when the profile's controls are there too: a Deye through deye_modbus or Solar
        # Assistant (MQTT) has none of Solarman's programme controls (#62-64)
        for key in regs_ok:  # read and checked in its own registers: that one, before a profile that only half fits
            if key in auto and auto[key].get("models") and _rx(auto[key]["models"], re.I).search(model):
                return key
        for key, p in auto.items():
            if p.get("models") and _rx(p["models"], re.I).search(model) and fits(p) and \
                    (any(_rx(p["match"]).search(e) for e in entities) or key.split("_")[0] in platforms or any(key.startswith(x) for x in platforms if x)):
                return key
    def gaps(p: dict) -> int:
        """How many of the profile's own (not optional) controls aren't here: the one with fewest wins."""
        steps = {i: p[i] for i in ("normal", "hold", "charge") if i in p}
        return len(missing(check(steps, entities, p.get("optional"))))

    # one integration, several makes or generations (SolaX Modbus: Gen3, Growatt) - the one that fits best, not just
    # the first that half fits (#266: a Growatt with VPP controls took the TOU profile and missed "allow grid charge")
    same = [key for key, p in auto.items() if p.get("platform") in platforms and fits(p)
            and not (model and p.get("models") and not _rx(p["models"], re.I).search(model))]
    if same:
        return min(same, key=lambda k: gaps(auto[k]))  # (a TL-XH through SolarAssistant isn't taken for an SPH)
    for key, p in auto.items():
        # The integration's name only counts when its controls are there too: Solarman serves Deye and Sofar alike.
        if key in platforms and fits(p):
            return key
    for key, p in auto.items():
        if set(p.get("not_for") or ()) & platforms:
            continue  # never guessed beside these integrations (#200: off-grid ESPHome for Zendure and SolPlanet)
        hits = [s for steps in (p["normal"], p["hold"], p["charge"]) for s in steps if s[1] != "service"]
        if any(hit(p["match"], e) for e in entities) and \
                sum(1 for pat, _k, _v in hits if any(hit(pat, e) for e in entities)) >= max(1, len(hits) // 2):
            return key
    return None


def pick_option(pattern: str, options: list[str]) -> str | None:
    """The first option that matches the pattern, ignoring case. "a||b": a if any option has it, else b (a newer
    version's own option first, an older one's after)."""
    for alt in pattern.split("||"):
        if (hit := next((o for o in options if re.search(alt, str(o), re.I)), None)) is not None:
            return hit
    return None


def _amp_option(options: list[str], current: float) -> str | None:
    """The highest current in the list that isn't above the wanted one (else the lowest): "16A", "16 A", "16"."""
    vals = []
    for o in options or []:
        m = re.search(r"\d+", str(o))
        if m and int(m.group()) > 0 and not re.search(r"ignore|off|disable", str(o), re.I):
            vals.append((int(m.group()), o))  # (MG's "0A (Ignore)" is no current to charge at)
    if not vals:
        return None
    under = [v for v in vals if v[0] <= current + 0.01]
    return max(under)[1] if under else min(vals)[1]


def phase_control(entities: list[str], states: dict[str, Any] | None, picked: bool = False) -> dict[str, Any] | None:
    """The charger's own 1/3-phase choice, when it has one Energy Pilot can read back: a select named for phases
    (evcc "phases_configured", go-e "phase_switch_mode" ...) with one option for 1 phase and one for 3 -
    {"entity", "1": option, "3": option, "now": 1 | 3 | None}. Chargers without it are never switched.
    picked: chosen by the owner (#233) - its name needn't say "phase", its options must still be readable."""
    one = re.compile(r"(^|[^0-9])1([^0-9]|$)|single|one|^en|1p", re.I)
    three = re.compile(r"(^|[^0-9])3([^0-9]|$)|three|^tre|3p", re.I)
    # A switch "force 1 phase" (Peblar's force_single_phase, Dutch "dwing_enkelvoudige_fase_af"): on = 1, off = 3.
    for e in entities or []:
        if e.startswith("switch.") and re.search(r"(single|enkel|einphas|enfas|one|1).*(phase|fase)|(phase|fase).*(single|enkel|1)", e, re.I):
            cur = ((states or {}).get(e) or {}).get("state")
            return {"entity": e, "switch": True, "1": "on", "3": "off", "now": 1 if cur == "on" else 3 if cur == "off" else None}
    for e in entities or []:
        if not e.startswith(("select.", "input_select.")) or not (picked or re.search(r"phas|fase", e, re.I)):
            continue
        st = (states or {}).get(e) or {}
        opts = [str(o) for o in (st.get("attributes") or {}).get("options") or []]
        o1 = next((o for o in opts if one.search(o) and not three.search(o) and "auto" not in o.lower()), None)
        o3 = next((o for o in opts if three.search(o) and not one.search(o) and "auto" not in o.lower()), None)
        if o1 and o3:
            cur = str(st.get("state"))
            return {"entity": e, "1": o1, "3": o3, "now": 1 if cur == o1 else 3 if cur == o3 else None}
    return None


def current_call(entity: str, value: Any, states: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Set a charger's current control: a number to the value, a list (select) to the highest step not above it.
    A select can't be set to 0 A (a pause): nothing then."""
    try:
        amps = float(value)
    except (TypeError, ValueError):
        return []
    if entity.startswith("select."):
        opts = (((states or {}).get(entity) or {}).get("attributes") or {}).get("options") or []
        opt = _amp_option(opts, amps) if amps > 0 else None
        return [{"domain": "select", "service": "select_option", "data": {"entity_id": entity, "option": opt}}] if opt is not None else []
    return [{"domain": "number", "service": "set_value", "data": {"entity_id": entity, "value": round(amps)}}]


def found_current(entities: list[str], platform: str | None) -> str | None:
    """The current control Energy Pilot found by itself for a charger (shown beside the picker, #233)."""
    if platform in CHARGER_SERVICES:
        pats = [pt for pt, kind, v in CHARGER_SERVICES[platform].get("charge") or [] if kind == "number" and v == "{current}"]
        return next((e for pt in pats if (e := _find(pt, entities))), None)
    return next((e for e in entities if hit(CHARGER_CURRENT, e)), None) or next((e for e in entities if hit(CHARGER_CURRENT_SELECT, e)), None)


def lowest_amps(entities: list[str], states: dict[str, Any] | None, current_entity: str | None = None) -> int | None:
    """The charger's lowest current when it only takes fixed steps (a select: 8/10/13/16 A) or has a minimum.
    current_entity: the current control picked in the settings (#233) - only it is read."""
    for e in [current_entity] if current_entity else entities or []:
        a = ((states or {}).get(e) or {}).get("attributes") or {}
        if hit(CHARGER_CURRENT_SELECT, e) or (current_entity and e.startswith("select.")):
            vals = [int(m.group()) for o in a.get("options") or [] if (m := re.search(r"\d+", str(o))) and int(m.group()) > 0
                    and not re.search(r"ignore|off|disable", str(o), re.I)]
            if vals:
                return min(vals)
        elif (hit(CHARGER_CURRENT, e) or current_entity) and a.get("min") not in (None, ""):
            try:
                return int(float(a["min"]) + 0.999)
            except (TypeError, ValueError):
                pass
    return None


def _not_start(e: str) -> bool:
    """A charger's switch that doesn't start it (a mode, a lock, a light): told by the integration's own key when
    there is one, else by the end of the id - not the device's name in front ("smart_charger_enabled" is a start)."""
    key = ALIASES.get(e)
    tail = "_".join(e.split(".", 1)[-1].split("_")[-2:])
    return bool(re.search(NOT_CHARGER_SWITCH, key if key else tail))


# A charger started and stopped by two buttons instead of a switch (NexBlue Modbus TCP and other local Modbus/OCPP
# integrations, #318): its own start and stop, used when it has no switch
CHARGER_START_BTN = r"^button\..*(?<!dc_)(?<!ac_)(start|resume)_charg"
CHARGER_STOP_BTN = r"^button\..*(?<!dc_)(?<!ac_)(stop|pause)_charg"


def charger_buttons(entities: list[str]) -> tuple[str, str] | None:
    """The charger's start and stop buttons - only both together."""
    start = next((e for e in entities if hit(CHARGER_START_BTN, e)), None)
    stop = next((e for e in entities if hit(CHARGER_STOP_BTN, e)), None)
    return (start, stop) if start and stop else None


def charger_switch(entities: list[str], lone_ok: bool = False) -> str | None:
    """The switch that starts and stops the charger: one named for it - or, on the charger's (or its power meter's)
    own device, its only switch (a Shelly or a smart plug the charger is plugged into)."""
    named = next((e for e in entities if hit(CHARGER_SWITCH, e) and not _not_start(e)), None)
    if named or not lone_ok:
        return named
    switches = [e for e in entities if e.startswith("switch.") and not _not_start(e)]
    return switches[0] if len(switches) == 1 else None


def charger_hand_back(platform: str | None, entities: list[str]) -> list[dict[str, Any]]:
    """What gives the charger back to its own planning when Energy Pilot lets go (evcc: its "smart" mode). Most
    chargers have none: they are left as they are."""
    steps = (CHARGER_SERVICES.get(platform or "") or {}).get("hand_back")
    return resolve(steps, entities, {}) if steps else []


def charger_sun(platform: str | None, entities: list[str]) -> list[dict[str, Any]]:
    """The charger's own surplus-only mode, for "Sun only" (a Zappi's Eco+): [] when it has none - Energy Pilot follows
    the sun for it itself then."""
    steps = (CHARGER_SERVICES.get(platform or "") or {}).get("sun")
    return resolve(steps, entities, {}) if steps else []


def charger_rest(platform: str | None, entities: list[str]) -> list[dict[str, Any]]:
    """The charger's own sun-following mode between Energy Pilot's charging (evcc: "smart"). Most chargers have none:
    Energy Pilot follows the sun for them itself."""
    steps = (CHARGER_SERVICES.get(platform or "") or {}).get("rest")
    return resolve(steps, entities, {}) if steps else []


def charger_calls(intent: str, entities: list[str], platform: str | None, current: float,
                  device_id: str | None = None, states: dict[str, Any] | None = None,
                  switch: str | None = None, chosen: str | None = None, shared_circuit: bool = False,
                  current_entity: str | None = None) -> list[dict[str, Any]]:
    """Start at a current, or stop - by the charger integration's own way where known, else its switch and number.
    A switch the user picked (chosen) is used as well with a known integration: an Easee that waits for a start
    ("awaiting start") isn't started by "resume", but by the owner's own start/stop switch.
    current_entity: the current control picked in the settings (#233) - used instead of the one guessed by name."""
    # watts for a charger that takes its limit in W (Deye EVSE): three phases, down to whole 100 W as it steps
    ctx = {"current": round(current), "device_id": device_id or "", "watts": int(round(current) * 690 // 100 * 100)}
    if platform in CHARGER_SERVICES:
        steps = CHARGER_SERVICES[platform][intent]
        own: list[dict[str, Any]] = []
        if current_entity:
            # The picked current takes the place of the integration's own current number (its {current} steps, and
            # the same number's pause at 0 A - an Alfen); its other steps (switches, modes, services) stay as they are.
            pats = {pt for k in ("charge", "stop") for pt, kind, v in CHARGER_SERVICES[platform].get(k) or []
                    if kind == "number" and v == "{current}"}
            mine = [st for st in steps if st[1] == "number" and st[0] in pats]
            steps = [st for st in steps if st not in mine]
            for _pt, _kind, v in mine:
                own += current_call(current_entity, fill(v, ctx), states)
            sets = any("{current}" in str(v) or "{watts}" in str(v) for _pt, _k, v in CHARGER_SERVICES[platform].get("charge") or [])
            if intent == "charge" and not sets:
                own += current_call(current_entity, ctx["current"], states)  # (an on/off integration: the current set first)
        calls = own + resolve(steps, entities, ctx)
        if shared_circuit:  # another charger on the same circuit: only this charger's own limit
            calls = [c for c in calls if c.get("service") != "set_circuit_dynamic_limit"]
        if chosen and chosen.split(".")[0] in ("switch", "input_boolean") and \
                not any((c.get("data") or {}).get("entity_id") == chosen for c in calls):
            # a "pause" switch is on while paused - Wallbox's "pause_resume" is on while charging
            on = (intent == "charge") != (hit(r"pause", chosen) and not hit(r"pause_resume", chosen))
            calls.append({"domain": chosen.split(".")[0], "service": "turn_on" if on else "turn_off", "data": {"entity_id": chosen}})
        return calls
    switch = switch or charger_switch(entities)
    if current_entity:  # picked in the settings (#233): only it
        number = current_entity if current_entity.startswith("number.") else None
        pick = current_entity if current_entity.startswith("select.") else None
    else:
        number = next((e for e in entities if hit(CHARGER_CURRENT, e)), None)
        pick = next((e for e in entities if hit(CHARGER_CURRENT_SELECT, e)), None)
    calls = []
    # "pause" (on = paused) - but Wallbox's "pause_resume" is on while charging: turning it off paused the charger
    paused = switch is not None and hit(r"pause", switch) and not hit(r"pause_resume", switch)
    buttons = None if switch else charger_buttons(entities)
    if intent == "charge":
        if number:
            calls.append({"domain": "number", "service": "set_value", "data": {"entity_id": number, "value": round(current)}})
        elif pick:
            calls += current_call(pick, current, states)
        if switch:
            calls.append({"domain": "switch", "service": "turn_off" if paused else "turn_on", "data": {"entity_id": switch}})
        elif buttons:
            calls.append({"domain": "button", "service": "press", "data": {"entity_id": buttons[0]}})
    elif switch:
        calls.append({"domain": "switch", "service": "turn_on" if paused else "turn_off", "data": {"entity_id": switch}})
    elif buttons:
        calls.append({"domain": "button", "service": "press", "data": {"entity_id": buttons[1]}})
    return calls
