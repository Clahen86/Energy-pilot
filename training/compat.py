"""The inverter catalogue (docs/compatibility.md), made from the profiles themselves - so it never drifts from the code.

    PYTHONPATH=energy_pilot python training/compat.py > docs/compatibility.md

Status: ✅ for the profiles the README lists as running in real use (REAL_USE - keep the two in step), else 🧪 (built from the integration's own
code, waiting for someone with the hardware). How many homes passed the system test with a profile is shown live in
the app (Control), from the community's results.
"""
from __future__ import annotations

from energy_pilot import adapters

# The README's ✅ inverters, by profile (README.md, "Inverter / battery") - moved here when a profile is proven in use
REAL_USE = {"growatt", "victron", "solarman", "goodwe", "alphaess", "solax_modbus", "deye_esphome", "ecoflow", "kostal_modbus_control", "sofar",
            "huawei_solar", "marstek_venus", "foxess_modbus", "victron_ha", "solplanet"}


def limits(p: dict) -> list[str]:
    out = []
    if p.get("hold_max"):
        out.append(f"hold up to {p['hold_max']} %")
    if p.get("manual_only"):
        out.append("chosen by hand")
    if p.get("keepalive") or p.get("reassert_s"):
        out.append("orders sent again on time (the inverter forgets them)")
    if p.get("eeprom_floor"):
        out.append("the floor is written to flash only when it changes")
    if p.get("grid_charge") is False:
        out.append("no charging from the grid")
    if p.get("steered_by"):
        out.append("steered through another system")
    return out


def main() -> str:
    lines = ["# Inverter and battery catalogue", "",
             "Made from Energy Pilot's own inverter profiles (`training/compat.py`) – every profile the app can pick, what "
             "it can tell the battery, and what to know.", "",
             "✅ runs in real use · 🧪 built from the integration's own code, waiting for someone with the hardware – run "
             "**Test your system** in the app first. How many homes passed the test with your profile is shown in the app "
             "under **Control**.", "",
             "| | Inverter / battery | Home Assistant integration | Keep | Charge | Sell | Good to know |",
             "|---|---|---|---|---|---|---|"]
    rows = []
    for key, p in adapters.PROFILES.items():
        name = p["name"]
        status = "✅" if p.get("tested") or key in REAL_USE else "🧪"
        integ = p.get("platform") or "–"
        yes = lambda intent: "✓" if p.get(intent) else "–"  # noqa: E731
        rows.append((0 if status == "✅" else 1, name.lower(),
                     f"| {status} | {name} | {integ} | {yes('hold')} | {yes('charge')} | {yes('export')} | {'; '.join(limits(p)) or ''} |"))
    lines += [r[2] for r in sorted(rows)]
    lines += ["", "Missing yours? Any inverter whose controls are in Home Assistant can be set up by hand under Settings → "
              "Battery → *Your own controls*, and shared with one tap so the next owner gets it ready-made."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(main(), end="")
