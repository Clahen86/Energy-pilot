"""What the panel shows: the energy flowing right now, today's plan, and only the parts the home has.

Each part (sun, battery, grid, car) is found from the states - a sensor chosen in the settings wins, otherwise a
known name, otherwise a guess from device class and words. A part that isn't found isn't shown anywhere.
"""

from __future__ import annotations

from . import safefile

from datetime import datetime, timedelta
import json
import math
import re
import threading
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import evgrid as _evgrid

# The house's main meter (France's Linky): its apparent power - SINSTS (standard mode) or PAPP (historic mode)
_MAINS_RE = re.compile(r"linky|teleinfo|t[ée]l[ée]info|zlinky|lixee")
_MAINS_POWER_RE = re.compile(r"sinsts|\bpapp\b|_papp\b|apparent|puissance.?app")
_MAINS_NOT_RE = re.compile(r"inject|sinsti|max|_max|record|smaxsn|\bpref\b|pcoup")

HEAT_RE = (r"w(ae|ä|a)rmepumpe|varmepump|heat.?pump|warmtepomp|pompe.?(a|à).?chaleur|pompa.?di.?calore|"
           r"pompa.?ciep|stiebel|nibe|daikin|vaillant|viessmann|wpm|altherma|ecodan|panasonic.?aquarea")


def _is_power_state(s: dict[str, Any] | None) -> bool:
    a = (s or {}).get("attributes") or {}
    return a.get("device_class") == "power" or str(a.get("unit_of_measurement") or "").lower() in ("w", "kw")


# Known names first (the user's own setup), then words to look for.
GRID_SELL_PLUS = {"goodwe", "huawei_solar", "growatt_modbus"}  # integrations whose grid power is plus when selling (Huawei's power meter, #203; Growatt Modbus #444)
GRID_BUY_PLUS = {"myenergi"}  # integrations whose grid power is always plus when buying (a Zappi's grid CT, #413)
# Where a price can live: a sensor, a helper, Octopus' rate events - never an update, a button or a switch.
PRICE_DOMAINS = ("sensor", "input_number", "number", "event")
# A price by its unit (a currency, with or without "/kWh") or its name - offered as the feed-in price, never picked by itself
MONEY_UNIT = re.compile(r"^(kr|dkk|sek|nok|øre|öre|€|eur|£|gbp|p|c|ct|cents?|\$|usd|aud|nzd|chf|pln|zł|czk|huf)(\s*/\s*kwh)?$", re.I)
PRICE_NAME = re.compile(r"pris|price|prijs|preis|prix|tarif|rate", re.I)
# The meters the battery is steered by: a chosen one that is gone isn't replaced by a guess while Energy Pilot controls.
# A light sensor's units: lux, or the sun's power on a square metre (a pyranometer, a weather station's radiation)
LIGHT_UNITS = ("lx", "lux", "klx", "w/m²", "w/m2", "w/m^2")
GUARDED_ROLES = ("battery_soc", "battery_power", "grid_power", "house_power", "pv_power")

ROLES: dict[str, dict[str, Any]] = {
    "pv_power": {"known": ["sensor.growatt_sph_pv_power", "sensor.ferroamp_solar_power"], "class": "power", "words": ["pv_power", "solar_power", "sol_effekt", "pv"]},
    # Other power made on the spot that can't be switched (a small wind turbine, water): in the flow and the balance,
    # never in the solar forecast or what the panels are learned from. Only when chosen.
    "other_power": {"known": [], "class": "power", "words": []},
    "house_power": {"known": ["sensor.husets_forbrug_uden_bil", "sensor.ferroamp_consumption_power"], "class": "power", "words": ["house", "hus", "load", "forbrug", "consumption"]},
    "battery_power": {"known": ["sensor.growatt_sph_battery_power", "sensor.ferroamp_battery_power"], "class": "power", "words": ["battery_power", "batteri_effekt"]},
    # A battery with no power sensor of its own, only "Battery Charge Power" and "Battery Discharge Power", both 0 or
    # more (a Growatt SPH through SolaX Modbus, #442): the two picked instead - only when chosen
    "battery_charge_power": {"known": [], "class": "power", "words": []},
    "battery_discharge_power": {"known": [], "class": "power", "words": []},
    "battery_soc": {"known": ["sensor.growatt_sph_battery_state_of_charge", "sensor.ferroamp_system_state_of_charge"], "class": "battery", "words": ["state_of_charge", "soc", "battery_level"]},
    "grid_power": {"known": ["sensor.growatt_sph_grid_power", "sensor.ferroamp_grid_power"], "class": "power", "words": ["grid_power", "net_effekt", "grid"]},
    "ev_power": {"known": ["sensor.keba_p30_charging_power"], "class": "power", "words": ["charging_power", "ladeeffekt", "wallbox", "charger"]},
    "ev_plug": {"known": ["binary_sensor.keba_p30_plug"], "class": "plug", "words": ["plug", "stik", "plugged"]},
    "ev_session": {"known": ["sensor.keba_p30_session_energy"], "class": "energy", "words": ["session_energy"]},
    "price": {"known": ["sensor.stromligning_current_price_vat"], "class": None,
              "words": ["price", "pris", "prijs", "preis", "prix", "nordpool", "spot", "current_rate", "day_rates", "tariff", "tarif_actuel"]},
    "solar_today": {"known": ["sensor.solcast_pv_forecast_forecast_today"], "class": None, "words": ["forecast_today"]},
    "solar_tomorrow": {"known": ["sensor.solcast_pv_forecast_forecast_tomorrow"], "class": None, "words": ["forecast_tomorrow"]},
    "house_forecast": {"known": ["sensor.ml_forecast_appdaemon"], "class": None, "words": []},
    # Use the house meter leaves out (a heat pump on its own meter): its forecast is added on top of the house's in
    # the plan, like Predbat's load_forecast (extraload.py). Several can be chosen. Only when chosen.
    "extra_load": {"known": [], "class": None, "words": []},
    # That load's own power meter, when the house meter has it in: taken out of the house's use before the house is
    # learned, so it isn't counted twice (once in the house, once in its own forecast). Only when chosen.
    "extra_load_power": {"known": [], "class": "power", "words": []},
    "battery_cost": {"known": ["sensor.batteri_gennemsnitlig_kostpris_dkk_kwh"], "class": None, "words": ["kostpris", "battery_cost", "stored_cost", "average_cost"]},
    "battery_plan": {"known": ["sensor.appdaemon_comparison_controller"], "class": None, "words": []},
    # A feed-in price that changes (Amber, Tibber export …) - instead of the fixed sell price. Only when chosen.
    # Off-grid: the generator's on/off control and (optionally) whether it is running. Only when chosen.
    "generator_switch": {"known": [], "class": None, "words": ["generator", "genset"]},
    "generator_running": {"known": [], "class": None, "words": ["generator", "genset"]},
    "sell_price": {"known": [], "class": None, "words": ["feed_in", "feedin", "export_price", "export_current", "export", "sell_price", "salgspris"]},
    # The car's own battery level (%): from the car's integration only - see detect.car_socs.
    "ev_soc": {"known": [], "class": "battery", "words": []},
    "ev_manual": {"known": ["input_boolean.bil_lad_manuelt"], "class": None, "words": []},
    "ev_ready": {"known": ["input_datetime.bil_klar_tid"], "class": None, "words": []},
    "ev_cap": {"known": ["input_number.bil_lad_loft_kwh"], "class": None, "words": []},
    # The battery's own temperature: chosen, else found on the battery's device (engine.found_battery_temp) - and
    # where the battery stands (a cabinet outside), only when chosen. For the cold battery and a battery heater.
    "battery_temp": {"known": [], "class": "temperature", "words": []},
    "battery_cabinet_temp": {"known": [], "class": "temperature", "words": []},
    # A light sensor (lux or W/m²) near the panels: what the sun could give while selling is stopped or the export is
    # at its limit (sunpot.py, #221). Only when chosen.
    "light_sensor": {"known": [], "class": "light", "words": []},
}

NOTES = {  # a short line under "Right now" when something automatic changes the plan
    "da": {"away": "Væk – planen regner med lavt forbrug, mens I er væk", "cold": "Batteriet er koldt og lader langsommere – planen tager højde for det", "power_down": "Octopus-session meldt til – batteriet gemmer strøm til den", "axle": "Axle-event: batteriet fyldes inden, og Axle styrer det under eventet", "axle_import": "Axle-event: strømmen er gratis i den tid, og batteriet lader", "power_up": "Gratis strøm fra Octopus – batteriet og bilen lader i den tid", "free_own": "Gratis strøm fra dit elselskab – batteriet og bilen lader i den tid"},
    "en": {"away": "Away – the plan counts on low use while you're away", "cold": "The battery is cold and charges slower – the plan allows for it", "power_down": "Octopus session joined – the battery keeps power for it", "axle": "Axle grid event – the battery is full for it, and Axle runs it during the event", "axle_import": "Axle import event – power is free in that time, and the battery charges", "power_up": "Free power from Octopus – the battery and the car charge in that time", "free_own": "Free power from your supplier – the battery and the car charge then"},
    "de": {"away": "Abwesend – der Plan rechnet mit wenig Verbrauch, solange ihr weg seid", "cold": "Die Batterie ist kalt und lädt langsamer – der Plan berücksichtigt das", "power_down": "Octopus-Session angemeldet – die Batterie hält Strom dafür bereit", "axle": "Axle-Netzereignis – die Batterie ist voll dafür, und Axle steuert sie währenddessen", "axle_import": "Axle-Bezugsereignis – Strom ist in der Zeit kostenlos, die Batterie lädt", "power_up": "Kostenloser Strom von Octopus – Batterie und Auto laden in der Zeit", "free_own": "Gratisstrom von deinem Anbieter – Batterie und Auto laden in dieser Zeit"},
    "fr": {"away": "Absent – le plan compte sur une faible consommation pendant votre absence", "cold": "La batterie est froide et charge plus lentement – le plan en tient compte", "power_down": "Session Octopus rejointe – la batterie garde de l\'énergie pour elle", "axle": "Événement réseau Axle – la batterie est pleine pour lui, et Axle la pilote pendant ce temps", "axle_import": "Événement Axle de consommation – l\'électricité est gratuite pendant ce temps, la batterie charge", "power_up": "Électricité gratuite d\'Octopus – la batterie et la voiture chargent pendant ce temps", "free_own": "Électricité gratuite de votre fournisseur – la batterie et la voiture se chargent pendant ce temps"},
    "nl": {"away": "Weg – het plan rekent op weinig verbruik zolang jullie weg zijn", "cold": "De batterij is koud en laadt langzamer – het plan houdt er rekening mee", "power_down": "Octopus-sessie aangemeld – de batterij houdt stroom ervoor vast", "axle": "Axle-netevent – de batterij is er vol voor, en Axle stuurt hem tijdens het event", "axle_import": "Axle-afname-event – stroom is in die tijd gratis, de batterij laadt", "power_up": "Gratis stroom van Octopus – de batterij en de auto laden in die tijd", "free_own": "Gratis stroom van je leverancier – de batterij en de auto laden in die tijd"},
    "sv": {"away": "Borta – planen räknar med låg förbrukning medan ni är borta", "cold": "Batteriet är kallt och laddar långsammare – planen tar hänsyn till det", "power_down": "Octopus-session anmäld – batteriet sparar el till den", "axle": "Axle-nätevent – batteriet är fullt till det, och Axle styr det under eventet", "axle_import": "Axle-importevent – elen är gratis under den tiden, och batteriet laddar", "power_up": "Gratis el från Octopus – batteriet och bilen laddar under den tiden", "free_own": "Gratis el från ditt elbolag – batteriet och bilen laddar under den tiden"},
    "nb": {"away": "Borte – planen regner med lavt forbruk mens dere er borte", "cold": "Batteriet er kaldt og lader saktere – planen tar hensyn til det", "power_down": "Octopus-økt påmeldt – batteriet sparer strøm til den", "axle": "Axle-nettevent – batteriet er fullt til det, og Axle styrer det under eventet", "axle_import": "Axle-importevent – strømmen er gratis i den tiden, og batteriet lader", "power_up": "Gratis strøm fra Octopus – batteriet og bilen lader i den tiden", "free_own": "Gratis strøm fra strømselskapet – batteriet og bilen lader i den tiden"},
    "it": {"away": "Via – il piano conta su consumi bassi mentre siete via", "cold": "La batteria è fredda e si carica più lentamente – il piano ne tiene conto", "power_down": "Sessione Octopus confermata – la batteria tiene energia da parte per quel momento", "axle": "Evento di rete Axle – la batteria sarà piena e durante l'evento la gestisce Axle", "axle_import": "Evento di prelievo Axle – in quel periodo l'energia è gratis e la batteria si carica", "power_up": "Energia gratis da Octopus – in quel periodo si caricano la batteria e l'auto", "free_own": "Energia gratis dal tuo fornitore – in quel periodo si caricano la batteria e l'auto"},
    "pl": {"away": "Nieobecność – plan zakłada niskie zużycie podczas waszej nieobecności", "cold": "Magazyn jest zimny i ładuje się wolniej – plan to uwzględnia", "power_down": "Zgłoszono sesję Octopus – magazyn oszczędza na nią energię", "axle": "Zdarzenie sieciowe Axle – magazyn jest na nie pełny, a w trakcie steruje nim Axle", "axle_import": "Zdarzenie poboru Axle – prąd jest wtedy darmowy, a magazyn się ładuje", "power_up": "Darmowy prąd od Octopus – w tym czasie ładują się magazyn i samochód", "free_own": "Darmowy prąd od sprzedawcy – w tym czasie ładują się magazyn i samochód"}
}

DECISIONS = {
    "da": {
        "FREE_DISCHARGE": ("Batteriet forsyner huset", "discharge"), "DISCHARGE": ("Batteriet forsyner huset", "discharge"),
        "FREE_CHARGE": ("Batteriet lader", "charge"), "CHARGE": ("Batteriet lader", "charge"),
        "GRID_CHARGE": ("Lader batteriet med billig strøm", "grid"), "FREE_GRID_CHARGE": ("Lader batteriet med billig strøm", "grid"),
        "FREE_HOLD": ("Gemmer strømmen til senere", "hold"), "FREE_EXPORT": ("Sælger strøm fra batteriet", "export"), "HOLD": ("Gemmer strømmen til senere", "hold"),
        "SELL_SUN": ("Sælger solen – det giver mere end at gemme den", "export"),
        "NOOP": ("Alt kører som planlagt", "hold"), "AT_MIN": ("Batteriet er på minimum – det kan ikke betale sig at lade nu", "hold"), "AT_MIN_EST": ("Batteriet er på minimum – morgendagens priser er ikke ude endnu, så planen bygger på et gæt", "hold"),
        "CAR_HELP": ("Batteriet hjælper bilen – det fyldes igen, før huset får brug for det", "discharge"), "CAR_GRID": ("Bilen lader fra nettet – batteriet gemmes til huset", "hold"), "CAR_SUN": ("Bilen lader med sol – batteriet gemmes til huset", "hold"),
    },
    "en": {
        "FREE_DISCHARGE": ("The battery powers the house", "discharge"), "DISCHARGE": ("The battery powers the house", "discharge"),
        "FREE_CHARGE": ("The battery is charging", "charge"), "CHARGE": ("The battery is charging", "charge"),
        "GRID_CHARGE": ("Charging the battery with cheap power", "grid"), "FREE_GRID_CHARGE": ("Charging the battery with cheap power", "grid"),
        "FREE_HOLD": ("Saving the power for later", "hold"), "FREE_EXPORT": ("Selling power from the battery", "export"), "HOLD": ("Saving the power for later", "hold"),
        "SELL_SUN": ("Selling the sun – it pays more than storing it", "export"),
        "NOOP": ("Everything runs as planned", "hold"), "AT_MIN": ("Battery at its minimum – charging doesn't pay right now", "hold"), "AT_MIN_EST": ("Battery at its minimum – tomorrow's prices aren't out yet, so the plan rests on a guess", "hold"),
        "CAR_HELP": ("The battery helps the car – it fills up again before the house needs it", "discharge"), "CAR_GRID": ("The car charges from the grid – the battery is kept for the house", "hold"), "CAR_SUN": ("The car charges from the sun – the battery is kept for the house", "hold"),
    },
    "de": {
        "FREE_DISCHARGE": ("Die Batterie versorgt das Haus", "discharge"), "DISCHARGE": ("Die Batterie versorgt das Haus", "discharge"),
        "FREE_CHARGE": ("Die Batterie lädt", "charge"), "CHARGE": ("Die Batterie lädt", "charge"),
        "GRID_CHARGE": ("Lädt die Batterie mit günstigem Strom", "grid"), "FREE_GRID_CHARGE": ("Lädt die Batterie mit günstigem Strom", "grid"),
        "FREE_HOLD": ("Hebt den Strom für später auf", "hold"), "FREE_EXPORT": ("Verkauft Strom aus der Batterie", "export"), "HOLD": ("Hebt den Strom für später auf", "hold"),
        "SELL_SUN": ("Verkauft die Sonne – das bringt mehr als speichern", "export"),
        "NOOP": ("Alles läuft nach Plan", "hold"), "AT_MIN": ("Batterie am Minimum – Laden lohnt sich gerade nicht", "hold"), "AT_MIN_EST": ("Batterie am Minimum – die Preise für morgen sind noch nicht da, der Plan beruht auf einer Schätzung", "hold"),
        "CAR_HELP": ("Die Batterie hilft dem Auto – sie wird wieder voll, bevor das Haus sie braucht", "discharge"), "CAR_GRID": ("Das Auto lädt aus dem Netz – die Batterie bleibt fürs Haus", "hold"), "CAR_SUN": ("Das Auto lädt mit Sonne – die Batterie bleibt fürs Haus", "hold"),
    },
    "fr": {
        "FREE_DISCHARGE": ("La batterie alimente la maison", "discharge"), "DISCHARGE": ("La batterie alimente la maison", "discharge"),
        "FREE_CHARGE": ("La batterie charge", "charge"), "CHARGE": ("La batterie charge", "charge"),
        "GRID_CHARGE": ("Charge la batterie avec de l'électricité bon marché", "grid"), "FREE_GRID_CHARGE": ("Charge la batterie avec de l'électricité bon marché", "grid"),
        "FREE_HOLD": ("Garde l'énergie pour plus tard", "hold"), "FREE_EXPORT": ("Vend l'énergie de la batterie", "export"), "HOLD": ("Garde l'énergie pour plus tard", "hold"),
        "SELL_SUN": ("Vend le soleil – plus rentable que le stocker", "export"),
        "NOOP": ("Tout se déroule comme prévu", "hold"), "AT_MIN": ("Batterie au minimum – charger ne vaut pas le coup maintenant", "hold"), "AT_MIN_EST": ("Batterie au minimum – les prix de demain ne sont pas encore connus, le plan repose sur une estimation", "hold"),
        "CAR_HELP": ("La batterie aide la voiture – elle se remplit avant que la maison en ait besoin", "discharge"), "CAR_GRID": ("La voiture charge sur le réseau – la batterie est gardée pour la maison", "hold"), "CAR_SUN": ("La voiture charge au soleil – la batterie est gardée pour la maison", "hold"),
    },
    "nl": {
        "FREE_DISCHARGE": ("De batterij voedt het huis", "discharge"), "DISCHARGE": ("De batterij voedt het huis", "discharge"),
        "FREE_CHARGE": ("De batterij laadt", "charge"), "CHARGE": ("De batterij laadt", "charge"),
        "GRID_CHARGE": ("Laadt de batterij met goedkope stroom", "grid"), "FREE_GRID_CHARGE": ("Laadt de batterij met goedkope stroom", "grid"),
        "FREE_HOLD": ("Bewaart de stroom voor later", "hold"), "FREE_EXPORT": ("Verkoopt stroom uit de batterij", "export"), "HOLD": ("Bewaart de stroom voor later", "hold"),
        "SELL_SUN": ("Verkoopt de zon – dat levert meer op dan opslaan", "export"),
        "NOOP": ("Alles loopt volgens plan", "hold"), "AT_MIN": ("Batterij op minimum – laden loont nu niet", "hold"), "AT_MIN_EST": ("Batterij op minimum – de prijzen van morgen zijn er nog niet, het plan rust op een schatting", "hold"),
        "CAR_HELP": ("De batterij helpt de auto – hij is weer vol voordat het huis hem nodig heeft", "discharge"), "CAR_GRID": ("De auto laadt van het net – de batterij blijft voor het huis", "hold"), "CAR_SUN": ("De auto laadt op zon – de batterij blijft voor het huis", "hold"),
    },
    "sv": {
        "FREE_DISCHARGE": ("Batteriet försörjer huset", "discharge"), "DISCHARGE": ("Batteriet försörjer huset", "discharge"),
        "FREE_CHARGE": ("Batteriet laddar", "charge"), "CHARGE": ("Batteriet laddar", "charge"),
        "GRID_CHARGE": ("Laddar batteriet med billig ström", "grid"), "FREE_GRID_CHARGE": ("Laddar batteriet med billig ström", "grid"),
        "FREE_HOLD": ("Sparar strömmen till senare", "hold"), "FREE_EXPORT": ("Säljer ström från batteriet", "export"), "HOLD": ("Sparar strömmen till senare", "hold"),
        "SELL_SUN": ("Säljer solen – det ger mer än att spara den", "export"),
        "NOOP": ("Allt går som planerat", "hold"), "AT_MIN": ("Batteriet är på minimum – det lönar sig inte att ladda nu", "hold"), "AT_MIN_EST": ("Batteriet är på minimum – morgondagens priser är inte ute än, planen bygger på en gissning", "hold"),
        "CAR_HELP": ("Batteriet hjälper bilen – det fylls igen innan huset behöver det", "discharge"), "CAR_GRID": ("Bilen laddar från nätet – batteriet sparas till huset", "hold"), "CAR_SUN": ("Bilen laddar med sol – batteriet sparas till huset", "hold"),
    },
    "nb": {
        "FREE_DISCHARGE": ("Batteriet forsyner huset", "discharge"), "DISCHARGE": ("Batteriet forsyner huset", "discharge"),
        "FREE_CHARGE": ("Batteriet lader", "charge"), "CHARGE": ("Batteriet lader", "charge"),
        "GRID_CHARGE": ("Lader batteriet med billig strøm", "grid"), "FREE_GRID_CHARGE": ("Lader batteriet med billig strøm", "grid"),
        "FREE_HOLD": ("Sparer strømmen til senere", "hold"), "FREE_EXPORT": ("Selger strøm fra batteriet", "export"), "HOLD": ("Sparer strømmen til senere", "hold"),
        "SELL_SUN": ("Selger solen – det gir mer enn å lagre den", "export"),
        "NOOP": ("Alt går som planlagt", "hold"), "AT_MIN": ("Batteriet er på minimum – det lønner seg ikke å lade nå", "hold"), "AT_MIN_EST": ("Batteriet er på minimum – morgendagens priser er ikke ute ennå, planen bygger på et anslag", "hold"),
        "CAR_HELP": ("Batteriet hjelper bilen – det fylles igjen før huset trenger det", "discharge"), "CAR_GRID": ("Bilen lader fra nettet – batteriet spares til huset", "hold"), "CAR_SUN": ("Bilen lader med sol – batteriet spares til huset", "hold"),
    },
    "it": {
        "FREE_DISCHARGE": ("La batteria alimenta la casa", "discharge"), "DISCHARGE": ("La batteria alimenta la casa", "discharge"),
        "FREE_CHARGE": ("La batteria si sta caricando", "charge"), "CHARGE": ("La batteria si sta caricando", "charge"),
        "GRID_CHARGE": ("Carica la batteria con energia a basso prezzo", "grid"), "FREE_GRID_CHARGE": ("Carica la batteria con energia a basso prezzo", "grid"),
        "FREE_HOLD": ("Tiene l'energia da parte per dopo", "hold"), "FREE_EXPORT": ("Vende energia dalla batteria", "export"), "HOLD": ("Tiene l'energia da parte per dopo", "hold"),
        "SELL_SUN": ("Vende il sole – rende più che accumularlo", "export"),
        "NOOP": ("Tutto procede secondo il piano", "hold"), "AT_MIN": ("Batteria al minimo – caricare ora non conviene", "hold"), "AT_MIN_EST": ("Batteria al minimo – i prezzi di domani non sono ancora usciti, il piano si basa su una stima", "hold"),
        "CAR_HELP": ("La batteria aiuta l'auto – si riempie di nuovo prima che serva alla casa", "discharge"), "CAR_GRID": ("L'auto si carica dalla rete – la batteria resta per la casa", "hold"), "CAR_SUN": ("L'auto si carica col sole – la batteria resta per la casa", "hold"),
    },
    "pl": {
        "FREE_DISCHARGE": ("Magazyn zasila dom", "discharge"), "DISCHARGE": ("Magazyn zasila dom", "discharge"),
        "FREE_CHARGE": ("Magazyn się ładuje", "charge"), "CHARGE": ("Magazyn się ładuje", "charge"),
        "GRID_CHARGE": ("Ładowanie magazynu tanim prądem", "grid"), "FREE_GRID_CHARGE": ("Ładowanie magazynu tanim prądem", "grid"),
        "FREE_HOLD": ("Oszczędzanie energii na później", "hold"), "FREE_EXPORT": ("Sprzedaż energii z magazynu", "export"), "HOLD": ("Oszczędzanie energii na później", "hold"),
        "SELL_SUN": ("Sprzedaż energii słonecznej – opłaca się bardziej niż magazynowanie", "export"),
        "NOOP": ("Wszystko działa zgodnie z planem", "hold"), "AT_MIN": ("Magazyn na minimum – ładowanie teraz się nie opłaca", "hold"), "AT_MIN_EST": ("Magazyn na minimum – ceny na jutro nie są jeszcze znane, plan opiera się na szacunku", "hold"),
        "CAR_HELP": ("Magazyn pomaga samochodowi – naładuje się znowu, zanim dom będzie jej potrzebował", "discharge"), "CAR_GRID": ("Samochód ładuje się z sieci – magazyn zostaje dla domu", "hold"), "CAR_SUN": ("Samochód ładuje się ze słońca – magazyn zostaje dla domu", "hold"),
    },
}


def _num(state: dict | None) -> float | None:
    if not state:
        return None
    try:
        v = float(state.get("state"))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None  # "nan"/"inf" (a template or MQTT sensor) isn't a reading


from .detect import SOH as SOH_RE  # noqa: E402 - the battery's health, never its level


def _watts(state: dict | None) -> float | None:
    from . import energyrate

    if energyrate.is_energy(state):  # a kWh counter chosen as charging power (Monta): worked out from how fast it rises
        return energyrate.watts(str((state or {}).get("entity_id") or ""), state)
    v = _num(state)
    if v is None:
        return None
    unit = str((state.get("attributes") or {}).get("unit_of_measurement") or "W")
    return v * 1000 if unit.lower() == "kw" and not watts_as_kw(state.get("entity_id"), v) else v


# Sensors that say "kW" but send watts (a SmartEVSE charging at 9633 "kW" - #144): seen once, remembered for the history too
W_AS_KW: set[str] = set()
KW_MAX = 1000  # no power in a home reaches 1000 kW: a "kW" value this big is in watts


def watts_as_kw(entity_id: Any, v: float | None) -> bool:
    """A "kW" sensor that is in watts: a value of 1000 or more, or one that was before."""
    if v is not None and abs(v) >= KW_MAX:
        if isinstance(entity_id, str):
            W_AS_KW.add(entity_id)
        return True
    return isinstance(entity_id, str) and entity_id in W_AS_KW


def hourly_avg(prices: dict[datetime, float]) -> dict[datetime, float]:
    """Quarter (or half) hour prices as the hour's average, at the hour's start - for a supplier that bills per hour."""
    buckets: dict[datetime, list[float]] = {}
    for dt, v in prices.items():
        buckets.setdefault(dt.replace(minute=0, second=0, microsecond=0), []).append(v)
    return {k: round(sum(b) / len(b), 5) for k, b in sorted(buckets.items())}


from .detect import CAR_BRANDS as CAR_NAMES  # noqa: E402

def chargers_text_plug(e: str, st: dict) -> bool:
    from .chargers import text_plug

    return text_plug(e, st)



class Overview:
    def __init__(self, ha: Any, data_dir: Path) -> None:
        self.ha = ha
        self.file = data_dir / "energy_pilot_settings.json"
        self.settings: dict[str, Any] = self._load()
        self.detected: dict[str, dict[str, str]] = {}
        self.engine: Any = None
        self.controller: Any = None
        self.price_info: dict[str, Any] = {}
        self.sun_source: str | None = None  # where the plan's sun comes from: sensor, energy (dashboard), own

    async def async_detect(self) -> None:
        from .detect import detect

        try:
            self.detected = await detect(self.ha, ((self.settings.get("community") or {}).get("common") or {}).get("sensors"))
        except Exception:  # noqa: BLE001 - keep what was found before
            import logging

            logging.getLogger(__name__).warning("Finding the parts failed", exc_info=True)

    def _load(self) -> dict[str, Any]:
        try:
            return safefile.read_json(self.file)  # a broken file: the copy from before, never a fresh start
        except (OSError, ValueError):
            return {"roles": {}, "battery_kwh": None, "import_limit_kw": 10}

    # A change that makes the shadow days before it unfair to compare ("Your plan vs Energy Pilot"): the battery, its
    # power, the prices and what selling pays. The comparison counts again from the next whole day (#178).
    RIVAL_RESET = ("battery_kwh", "batteries", "battery_charge_kw", "battery_discharge_kw", "battery_min_soc", "grid_charge",
                   "price_source", "price_area", "tariff", "markup", "vat", "tou", "sell", "sell_price", "sell_fee", "sell_fixed",
                   "sell_market", "sell_mult", "sell_extra", "sell_vat", "battery_export", "inverter_profile")

    def save(self, changes: dict[str, Any], source: str | None = None) -> None:
        loop = getattr(self, "_loop", None)
        if loop is not None and threading.get_ident() != getattr(self, "_loop_thread", None):
            # from the plan's thread (#216): saved in the loop, where everything else reads and writes the settings
            loop.call_soon_threadsafe(self.save, changes, source)
            return
        self._ver = getattr(self, "_ver", 0) + 1  # what was made from the settings is made again (web: once_a_minute)
        if source == "app" and any(k in self.RIVAL_RESET and v != self.settings.get(k) for k, v in changes.items()):
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            changes = {**changes, "rival_from": (datetime.now(tz) + timedelta(days=1)).date().isoformat()}
        # Who changed what, when (the last 40): a setting that "moves by itself" shows where it came from in the diagnosis.
        if source:
            log = list(self.settings.get("change_log") or [])
            for key, value in changes.items():
                old = self.settings.get(key)
                if key != "roles" and not isinstance(value, (dict, list)) and value != old:
                    log.append({"t": datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC")).isoformat(timespec="seconds"), "key": key, "from": old, "to": value, "by": source})
            self.settings["change_log"] = log[-40:]
        if "ev_in_grid" in changes and changes["ev_in_grid"] != self.settings.get("ev_in_grid") and self.engine:
            # "Grid meter sees the car" changed (#437): what was learned starts again - and the highest buy, which may
            # have had the car in it twice
            ls = getattr(getattr(self.engine, "learning", None), "state", None)
            if isinstance(ls, dict):
                ls["ev_grid"] = {}
                ls.pop("grid_peak", None)
        if "phase_sensors" in changes or "roles" in changes:
            self.__dict__.pop("_phase_meters", None)  # the phases picked (or another grid meter): looked up at once
        for key, value in changes.items():
            if key == "roles":
                self.settings.setdefault("roles", {}).update({k: v for k, v in value.items() if k in ROLES})
            elif key in ("battery_kwh", "import_limit_kw", "fuse_a", "phase_sensors", "language", "setup_done", "style", "price_area", "tariff", "markup", "price_source", "tou", "vat", "battery_min_soc", "grid_charge",
                         "sell", "sell_price", "sell_fee", "sell_market", "sell_extra", "price_mult", "sell_mult", "sell_vat", "price_hourly", "price_hourly_asked", "transfer", "sell_bonus_pct", "sell_bonus_from", "sell_bonus_to", "sell_bonus_sun", "sl_buy", "sl_sell", "sl_grid", "be_sell", "be_buy", "peak_reserve", "emma_tou", "emma_force", "sp_charge_limited", "refused_steps", "solar_value", "ev_in_house", "ev_in_grid", "battery_sign", "grid_sign", "grid_noise", "app_links", "ev_follow_sun", "ev_fuse_guard",
                         "battery_export", "nl_2027_ok", "zero_margin_w", "rival_from", "rival_skip", "bill_fixed_day", "battery_no_export_cheap", "scene_fx", "battery_wear", "battery_care", "battery_eff_pct", "price_fields_vat", "be_auto", "battery_type", "battery_price", "fuse_ok", "capacity_ok", "offgrid_ok", "fuse_peak_ok", "limit_ok", "own_history", "things", "things_dismissed", "power_tariff_price", "power_tariff_kind", "power_tariff_hours", "power_tariff_cover", "power_tariff_area", "power_tariff_tiers", "power_tariff_source", "power_tariff_floor", "power_tariff_lookup", "power_tariff_price_off", "power_tariff_peaks", "power_tariff_night", "power_tariff_ref", "power_tariff_checked", "battery_grid_max", "export_limit_kw", "agile_region", "restore_values", "hand_back_due", "owner_settings", "owner_pending", "owner_last", "battery_control_device",
                         "offgrid", "reserve_soc", "emergency_soc", "gen_stop_soc", "gen_charge_kw", "gen_min_run_h",
                         "quiet_gen_from", "quiet_gen_to", "battery_charge_kw", "battery_discharge_kw", "ev_mode", "car_design", "car_colour", "car_home", "charger_kw", "ev_need_kwh", "ev_need_full", "evcc_url", "evcc_smart", "battery_name", "follow_house",
                         "quiet_from", "quiet_to", "quiet_battery", "quiet_car",
                         "quiet_battery_from", "quiet_battery_to", "quiet_car_from", "quiet_car_to",
                         # free power the supplier gives at a time chosen in its own app (Eneco, #248)
                         "free_at", "free_min", "free_weekly",
                         # away from home (away.py - the "Away" button)
                         "away",
                         # a run Home Assistant starts by itself, told by energy_pilot.planned_run (plannedrun.py, #228)
                         "planned_runs",
                         "control", "inverter_profile", "custom_profile", "battery_takeover", "ev_now", "ev_relay", "ev_target", "ev_limit", "ev_sun_target", "ev_trip", "ev_battery_kwh", "charger_phases", "ev_ready", "ev_ready_day", "ev_pause", "chargers_one", "car_not_battery", "supplier_ok", "supplier_car_ok", "not_twins", "ev_switch", "ev_phase_switch", "ev_current", "ev_phase_ctl", "ev_car_max_kw",
                         "batteries", "battery_dismissed", "chargers", "charger_dismissed", "battery_targets", "manual", "car_manual", "tariff_current", "tariff_show",
                         # the user's own fixed contract in the comparison (tariffs.own_fixed, #236)
                         "tariff_own_price", "tariff_own_monthly",
                         # more cars than chargers (carlist.py)
                         "cars", "car_in", "car_in_manual", "car_in_sure", "car_in_unsure", "car_soc0", "profile_switched", "own_limits",
                         # the self-test and what was mended by itself (selftest.py, autofix.py)
                         "pd_joined", "selftest", "observed", "auto_test", "auto_tested", "self_tune", "profile_fixes", "test_skipped", "autofix_log", "autofix_ignore", "role_scale", "role_scale_for", "price_scale", "price_scale_for", "grid_sign_kept", "ev_ready_own", "alerts_to", "car_min_a", "last_report",
                         # learning together (telemetry.py)
                         "install_id", "first_seen", "first_control", "share_anonymous", "share_asked", "share_new", "share_hours", "companion_snooze", "telemetry_sent", "hours_sent_day", "community", "community_ignore", "replies", "replies_seen", "last_error", "replies_hidden", "replies_shown",
                         # the update card (telemetry.py)
                         "latest", "behind", "update_snooze", "update_told", "whatsnew_seen", "changelog_for", "changelog_remote",
                         # stop selling at negative prices (curtail.py)
                         "curtail", "curtail_saved", "curtail_test", "curtail_check", "share_full",
                         # something else steering a battery (outside.py)
                         "outside_control", "outside_ok",
                         # storm watch (storm.py)
                         "storm", "storm_gust", "storm_soc", "storm_hold", "readonly_dismissed",
                         # the session meter at plug-in (async_plug_marks)
                         "plug_marks", "sell_sun",
                         # which savings the card shows (battery / sun and battery)
                         "saved_view", "report_notes", "home_cards", "grid_gln",
                         # "No thanks" on the automatic-updates card (autoupdate.py)
                         "battery_once", "reg_single", "profile_shared", "autoupdate_no", "night_update", "night_update_seen", "trial", "trial_done", "trial_done_seen", "ready_no"):
                self.settings[key] = value
        safefile.write_json(self.file, self.settings, backup=True, indent=2)

    # ---------- finding the parts ----------

    def _iog_now(self, price: float | None, fl: dict[str, Any]) -> float | None:
        """Intelligent Octopus Go: while the car charges in Octopus' slot the house is on the cheap rate too, though the
        price sensor shows the peak (#204)."""
        if price is None:
            return price
        try:
            from .engine import iog_cheap_now, supplier_car_w

            now = datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC"))
            iog = iog_cheap_now(self.ha.states, now, supplier_car_w(self.ha.states, fl, now), settings=self.settings, grid_w=fl.get("grid"))
        except (AttributeError, TypeError, ValueError):
            return price
        return min(price, iog) if iog is not None else price

    def free_best(self) -> dict[str, Any] | None:
        """The best free half hour to pick in the supplier's app (powerdown.best_free, #248) - for Settings → Prices."""
        from .powerdown import best_free

        eng = self.engine
        if not eng or not (self.settings.get("free_at") or self.ha.config.get("country") in ("NL", "GB")):
            return None
        try:
            b = eng.settings()
            mins = float(self.settings.get("free_min") or 30)
            batt = min(b.max_charge_kw * mins / 60, b.capacity_kwh) if b.capacity_kwh else 0.0
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            return best_free(getattr(self, "fine_prices", None) or {}, (eng.result or {}).get("house") or [], datetime.now(tz), tz, mins, batt)
        except Exception:  # noqa: BLE001 - a suggestion only
            return None

    def _hourly_now(self) -> float | None:
        """Billed per hour (price_hourly): the hour's average now, as the plan uses it - not the quarter's price
        from the sensor or Energy Pilot's own prices (a meter that can't measure quarters)."""
        fine = getattr(self, "fine_prices", None) or {}
        now = datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC"))
        past = [k for k in fine if k <= now]
        return fine[max(past)] if past else None

    def _price_now_from_rates(self) -> float | None:
        """An event entity (Octopus' current day rates) has no number as its state: the slot now from its rates."""
        from .pricefeed import now_price

        return now_price(self.ha.states, self.role("price"), ZoneInfo(self.ha.config.get("time_zone") or "UTC"), self.price_scale() * self.spot_factor(),
                         *self.spot_extra())

    def grid_sign(self) -> int:
        """+1: positive grid power is buying (most meters). -1: positive is selling (Solis/SolaX PCC …). Chosen, or found."""
        if getattr(self, "ha", None) is not None and self.grid_pair():
            return 1  # buying less selling: always positive when buying
        chosen = self.settings.get("grid_sign")
        if chosen in (1, -1):
            return chosen
        return self.grid_sign_found() or 1

    def grid_sign_found(self) -> int | None:
        """Found from the house's own balance: with the battery resting, what the grid gives is house - sun."""
        e_now = self.role("grid_power") if getattr(self, "ha", None) is not None else None
        reg0 = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
        if e_now and (reg0.get(e_now) or {}).get("platform") in GRID_BUY_PLUS:
            # known to count buying as plus: never learnt (a Zappi's meter was learnt the wrong way round and kept, #413)
            kept = self.settings.get("grid_sign_kept") or {}
            if kept.get("entity") == e_now and kept.get("sign") != 1:
                try:
                    self.save({"grid_sign_kept": {"entity": e_now, "sign": 1}})
                except Exception:  # noqa: BLE001
                    pass
            return 1
        if e_now and self._battery_unmeasured():
            # the balance can't tell with a battery whose power isn't read - and what it found before may be wrong
            reg = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
            return -1 if (reg.get(e_now) or {}).get("platform") in GRID_SELL_PLUS else None
        if getattr(self, "_grid_votes_for", e_now) != e_now and hasattr(self, "_grid_votes"):
            self._grid_votes.clear()  # another meter: its own sign is found afresh
        self._grid_votes_for = e_now
        votes = list(getattr(self, "_grid_votes", []))
        s = sum(votes)
        if len(votes) >= 8 and abs(s) >= 0.6 * len(votes):
            found = 1 if s > 0 else -1
            kept = self.settings.get("grid_sign_kept") or {}
            if e_now and (kept.get("entity") != e_now or kept.get("sign") != found):
                try:
                    self.save({"grid_sign_kept": {"entity": e_now, "sign": found}})  # remembered over a restart
                except Exception:  # noqa: BLE001
                    pass
            return found
        # Found before a restart, for this same meter: used until the votes are in again (a sunny restart with the
        # battery busy read a selling meter as buying for hours - and the month's peak with it)
        kept = self.settings.get("grid_sign_kept") or {}
        if kept.get("entity") and kept.get("entity") == e_now and kept.get("sign") in (1, -1):
            return int(kept["sign"])
        # Not found from the balance (no house sensor, say): what the integration is known to do. GoodWe's meter
        # counts selling as plus (a user in New Zealand had to turn it by hand).
        reg = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
        e = self.role("grid_power") if reg else None
        if e and (reg.get(e) or {}).get("platform") in GRID_SELL_PLUS:
            return -1
        return None

    def _battery_unmeasured(self) -> bool:
        """A home battery (its level is read) without its power - nor a charge/discharge pair, nor extra batteries' power."""
        try:
            return bool(self.role("battery_soc")) and not self.role("battery_power") and not self.battery_pair()
        except Exception:  # noqa: BLE001
            return False

    def _watch_grid(self, raw: float | None, house: float | None, pv: float | None, batt: float | None, ev: float | None,
                    watched_w: float = 0.0) -> None:
        if raw is None or house is None or pv is None or abs(raw) < 150:
            return
        # a busy battery is part of the balance (charging plus): a battery that seldom rests (a Sigen) gave too few
        # votes, and a wrong sign found once was kept for good (#413) - counted in, with a closer match asked
        busy = batt is not None and abs(batt) > 150
        if house < 50:
            return  # a house never uses that little: a sensor that always says 0 (Luxpower's "Load Power" is the backup
            # output, #159) taught the grid's direction the wrong way round
        if batt is None and self._battery_unmeasured():
            return  # a battery whose power isn't read: it may be giving the house what the grid seems to (#121, a Powerwall)
        # (a battery another system steers - a Homevolt, #119 - takes from or gives to the grid beside the house)
        expected = house - pv + (0.0 if (self.engine and self.engine.ev_in_house()) else (ev or 0.0)) + watched_w
        if busy:
            expected += batt
        if abs(expected) < 150:
            return
        tol = 0.2 if busy else 0.35
        if abs(raw - expected) < tol * abs(expected):
            vote = 1
        elif abs(raw + expected) < tol * abs(expected):
            vote = -1
        else:
            return  # doesn't add up either way - another sensor is off, don't guess
        from collections import deque

        if not hasattr(self, "_grid_votes"):
            self._grid_votes = deque(maxlen=30)
        self._grid_votes.append(vote)

    def sell_sun(self) -> bool:
        """"Sell the sun instead of storing it" - on for new installs, off for those who had Energy Pilot before
        (they are offered it, so the battery doesn't suddenly behave otherwise)."""
        if "sell_sun" in self.settings:
            return bool(self.settings["sell_sun"])
        return str(self.settings.get("first_seen") or "") >= "2026-11-17"

    def mains_meter(self) -> str | None:
        """The house's own main meter when Home Assistant has one (a Linky through Teleinfo or a ZLinky): its apparent
        power sees the whole house, the car included, wherever the inverter's meter sits - the fuse guard's floor
        (#346). Looked up again every 10 minutes; never the grid meter already chosen."""
        import time as _t

        at, got = getattr(self, "_mains_meter", (0.0, None))
        if _t.time() - at > 600:
            got = None
            chosen = set(self.role_all("grid_power")) if hasattr(self, "role_all") else set()
            for e, x in (self.ha.states or {}).items():
                if not e.startswith("sensor.") or e in chosen:
                    continue
                a = x.get("attributes") or {}
                text = f"{e} {a.get('friendly_name') or ''}".lower()
                if a.get("unit_of_measurement") in ("VA", "kVA", "W", "kW") and _MAINS_RE.search(text) and _MAINS_POWER_RE.search(text) \
                        and not _MAINS_NOT_RE.search(text):
                    got = e
                    break
            self._mains_meter = (_t.time(), got)
        return got

    def mains_power(self, st: dict[str, Any]) -> float | None:
        """The main meter's power now (W), or None."""
        e = self.mains_meter()
        if not e:
            return None
        x = st.get(e) or {}
        try:
            v = float(x.get("state"))
        except (TypeError, ValueError):
            return None
        if (x.get("attributes") or {}).get("unit_of_measurement") in ("kVA", "kW"):
            v *= 1000
        return v if 0 <= v < 100000 else None

    def phase_meters(self) -> list[str] | None:
        """The grid meter's three phase currents (phases.py): the three picked in Settings, else those on the grid
        meter's own device, else found by name - looked up again every 10 minutes (at once when picked, #453)."""
        import time as _t

        from . import phases

        at, got = getattr(self, "_phase_meters", (0.0, None))
        if _t.time() - at > 600:
            ctl = getattr(self, "controller", None)
            try:
                grid = self.role("grid_power")
            except Exception:  # noqa: BLE001 - no roles yet: found by name
                grid = None
            got = phases.find(self.ha.states, self.settings.get("phase_sensors"), grid,
                              getattr(ctl, "_ent_reg", None) or None, getattr(ctl, "_devices", None) or None)
            self._phase_meters = (_t.time(), got)
        return got

    def phase_room_a(self) -> float | None:
        """Amps left on the busiest phase before the main fuse (fuse_a), or None."""
        from . import phases

        return phases.room_a(self.ha.states, self.phase_meters(), self.settings.get("fuse_a"))

    def bare_spot(self) -> bool:
        """The chosen price sensor is the bare exchange price (Home Assistant's own Nord Pool): no taxes, surcharge or
        VAT in it. Outside Denmark those are then added here, as with Energy Pilot's own spot prices. (The HACS Nord
        Pool has its own VAT and costs - it keeps a raw_today list, and is left as it is.)"""
        e = self.role("price")
        if not e or str((getattr(self, "ha", None) and self.ha.config.get("country")) or "").upper() in ("", "DK"):
            return False
        reg = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
        attrs = (self.ha.states.get(e) or {}).get("attributes") or {}
        plat = (reg.get(e) or {}).get("platform")
        if plat == "epex_spot":
            return "net" not in e  # EPEX Spot's market price (its "net price" has the user's own surcharges, #275)
        return plat == "nordpool" and "raw_today" not in attrs

    def spot_extra(self) -> tuple[Any, float]:
        """(added per kWh, VAT) for a bare spot price sensor - nothing for any other. With a day/night transfer price
        what is added depends on the hour: then a function of the slot's time."""
        if not self.bare_spot():
            return 0.0, 0.0
        from .sources import VAT, transfer_at

        country = str(self.ha.config.get("country") or "").upper()
        try:
            vat = float(self.settings.get("vat", VAT.get(country, 0.2)))
            inc = 1 + vat if self.settings.get("price_fields_vat") else 1.0  # typed with VAT, as on the bill (#306)
            add = float(self.settings.get("markup") or 0.0) / inc
            if country == "BE" and (terms := self.settings.get("be_buy_terms")):
                add += float(terms.get("add") or 0.0)  # the supply deal's fixed part (its factor: price_scale)
            if country == "BE":
                from .sources import be_auto

                if auto := be_auto(self.settings):
                    add += auto["net"] + auto["excise"]  # Fluvius' kWh price and the federal excise, filled in (#306)
        except (TypeError, ValueError):
            return 0.0, 0.0
        if country != "DK" and transfer_at(self.settings, 12, country) is not None:
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            st = self.settings
            return (lambda t: add + (transfer_at(st, t.astimezone(tz).hour, country) or 0.0) / inc), vat
        return add, vat

    def price_scale(self) -> float:
        """1, or 0.01 when the price sensor gives øre/cents (found by autofix.py)."""
        if (known := self.settings.get("price_scale")):
            return float(known)
        from .pricefeed import outlook_scale

        return outlook_scale((self.ha.states.get(self.role("price") or "") or {}).get("attributes")) or 1.0

    def spot_factor(self) -> float:
        """On a bare spot price sensor outside Denmark: the factor on the market price (a Belgian deal's "EPEX x 1.12",
        or the supply deal picked, #275) - 1 for any other price. Apart from price_scale, so a new deal doesn't throw
        away the price history kept at its scale (blend.remember)."""
        if not self.bare_spot():
            return 1.0
        from .sources import _factor

        terms = self.settings.get("be_buy_terms") if str(self.ha.config.get("country") or "").upper() == "BE" else None
        return _factor(terms.get("mult")) if terms else _factor(self.settings.get("price_mult"))

    def scaled(self, role: str, v: float | None) -> float | None:
        """A sensor read the right way: a battery level given as 0-1, or kW without saying so (autofix.py)."""
        k = (self.settings.get("role_scale") or {}).get(role)
        return v * k if v is not None and k else v

    def _battery_eff(self) -> int | None:
        """The round-trip efficiency the plan uses now (learned, or the datasheet's), in % - shown with "why it holds"."""
        try:
            return round(self.engine.settings().efficiency * 100) if self.engine else None
        except Exception:  # noqa: BLE001 - only a hint on the front page
            return None

    def sun_store(self, flow: dict[str, Any], plan: dict[str, Any] | None, now: datetime | None = None) -> dict[str, Any] | None:
        """Why the sun goes into the battery instead of being sold: the stored kWh is worth more later (sold or used in the
        house) than the feed-in price now, after the battery's loss. None when the sun isn't being stored or selling is off."""
        try:
            if not self.engine or not self.settings.get("sell"):
                return None
            pv, house, batt = (flow or {}).get("pv"), (flow or {}).get("house"), (flow or {}).get("battery")
            if pv is None or batt is None or batt < 50 or pv - (house or 0) < 50:
                return None  # not charging from a sun surplus
            res = (self.engine.result or {}).get("battery") or {}
            steps, slot = res.get("steps") or [], timedelta(minutes=res.get("slot_min") or 60)
            now = now or datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC"))
            fee = self.engine.sell_fee() if hasattr(self.engine, "sell_fee") else 0.0
            sells, fixed = self.engine.sell_prices(), float(self.settings.get("sell_price") or 0) - fee
            sell_now = self.engine.sell_at(sells, now, fixed)
            hour = {datetime.fromisoformat(h["t"]): h["price"] for h in (plan or {}).get("hours") or [] if h.get("price") is not None}
            use = []  # (start, worth) of every later slot the battery gives power in
            for st in steps:
                t = datetime.fromisoformat(st["t"])
                if t <= now or st.get("action") not in ("export", "discharge"):
                    continue
                v = self.engine.sell_at(sells, t, fixed) if st["action"] == "export" else hour.get(t.replace(minute=0, second=0, microsecond=0))
                if v is not None:
                    use.append((t, v))
            if not use or sell_now is None:
                return None
            top = max(v for _, v in use)
            if top * self.engine.settings().efficiency <= sell_now:
                return None  # selling now would pay as well: nothing to explain
            runs: list[list[datetime]] = []  # the dear slots in unbroken runs; the longest is shown (the evening, not one odd slot)
            for t in sorted(t for t, v in use if v >= top * 0.9):
                if runs and t - runs[-1][-1] == slot:
                    runs[-1].append(t)
                else:
                    runs.append([t])
            run = max(runs, key=len)
            return {"now": sell_now, "p": top, "from": run[0].isoformat(), "to": (run[-1] + slot).isoformat()}
        except Exception:  # noqa: BLE001 - only a hint on the front page
            return None

    def _chosen_battery_pair(self) -> tuple[str, str] | None:
        """(charge, discharge) picked as two sensors under the battery's roles, both in Home Assistant (#442)."""
        r = (getattr(self, "settings", None) or {}).get("roles") or {}
        c, d = r.get("battery_charge_power"), r.get("battery_discharge_power")
        if not (c and d):
            return None
        st = self.ha.states
        return (c, d) if isinstance(c, str) and isinstance(d, str) and c and d and c != d and c in st and d in st else None

    def battery_pair(self) -> tuple[str, str] | None:
        """(charge, discharge) when the battery's power is two sensors that each show one way only - Fox ESS Modbus
        has "Battery Charge" and "Battery Discharge", both 0 or more. Then the power is charge less discharge."""
        if (chosen := Overview._chosen_battery_pair(self)) and ((getattr(self, "settings", None) or {}).get("roles") or {}).get("battery_power") is None:
            return chosen  # the two picked by the owner (#442: a Growatt SPH through SolaX Modbus)
        e = self.role("battery_power") or ""
        m = re.match(r"^(sensor\..*(?:battery|bat)_)(dis)?charge(_power)?$", e)  # Fox ESS cloud: "bat_charge_power" (#151)
        if not m:
            # Fronius in German: "Ladeleistung" and "Entladeleistung", each 0 or more (#325)
            g = re.match(r"^(sensor\..*?_?)(ent)?ladeleistung(_\d+)?$", e)
            if not g:
                return None
            other = g.group(1) + ("" if g.group(2) else "ent") + "ladeleistung" + (g.group(3) or "")
            if other not in self.ha.states:
                return None
            return (other, e) if g.group(2) else (e, other)
        other = m.group(1) + ("" if m.group(2) else "dis") + "charge" + (m.group(3) or "")
        if other not in self.ha.states:
            return None
        return (other, e) if m.group(2) else (e, other)

    def grid_pair(self) -> tuple[str, str] | None:
        """(buying, selling) when the grid's power is two sensors that each show one way only - Fox ESS Modbus has
        "Grid Consumption" and "Feed-in", others "import" and "export" power. Then the power is buying less selling;
        with the buying one alone, selling never showed (a user in the UK: "Export not shown")."""
        e = self.role("grid_power") or ""
        if not e.startswith("sensor.") or re.search(r"(^|[._])net([._]|$)|import_export|export_import", e):
            return None
        # (DSMR's P1 meter, #164 Energy-pilot: "Power consumption" and "Power production" - "energieverbruik" and
        # "energieproductie" in Dutch, "Bezug" and "Einspeisung" in German)
        # (Fox ESS cloud writes "feedin_power" without the underscore, #246 reports)
        for buy, sell in (("grid_consumption", "feed_in"), ("grid_consumption", "feedin"), ("consumption", "feed_in"),
                          ("consumption", "feedin"), ("import", "export"),
                          ("consumption", "production"), ("verbruik", "productie"), ("bezug", "einspeisung")):
            if buy in e and (other := e.replace(buy, sell, 1)) in self.ha.states:
                return e, other
        return None

    def battery_sign(self) -> int:
        """+1: positive battery power is charging (Growatt). -1: positive is discharging (Fox ESS). Chosen, or found."""
        if self.battery_pair():
            return 1  # charge less discharge: always positive when charging
        chosen = self.settings.get("battery_sign")
        if chosen in (1, -1):
            return chosen
        return (self.engine.sign_found() if self.engine else None) or self._profile_sign() or 1

    def _profile_sign(self) -> int | None:
        """The battery's own profile's sign (Marstek counts charging as minus) - before anything is learned."""
        try:
            from . import adapters

            key = self.controller.profile_key("battery") if getattr(self, "controller", None) else None
            prof = adapters.PROFILES.get(key or "") or {}
            # By the sensor's name, where one package has both ways (mkaiser's Sungrow: "battery_power" and
            # "battery_discharging_power_signed" count discharging as plus, "battery_charging_power_signed" charging, #177)
            if prof.get("battery_sign_names"):
                import re

                e = str(self.role("battery_power") or "")
                for pat, sign in prof["battery_sign_names"]:
                    if re.search(pat, e):
                        return sign
            v = prof.get("battery_sign")
            return v if v in (1, -1) else None
        except Exception:  # noqa: BLE001 - no controller yet
            return None

    def role_all(self, name: str) -> list[str]:
        """Every entity for a part - solar can be several arrays (and forecasts), added up."""
        chosen = (self.settings.get("roles") or {}).get(name)
        if isinstance(chosen, list):
            return [e for e in chosen if e in self.ha.states]
        one = self.role(name)
        return [one] if one else []

    async def async_plug_marks(self) -> None:
        """For each charger with a plug and a session meter: what the meter showed when the car was plugged in -
        read from the history at that moment, kept until the car is unplugged (see chargers.session)."""
        from . import chargers

        pairs = [(self.role("ev_plug"), self.role("ev_session"))]
        pairs += [(c.get("plug"), c.get("session")) for c in chargers.extras(self.settings)]
        marks = dict(self.settings.get("plug_marks") or {})
        changed = False
        for plug_e, session_e in pairs:
            if not plug_e or not session_e:
                continue
            if not chargers.is_plugged(chargers.plug_value(self.ha.states.get(plug_e))):
                changed |= marks.pop(plug_e, None) is not None
                continue
            if plug_e in marks:
                continue
            value = await self._meter_at_plug_in(plug_e, session_e)
            if value is not None:
                marks[plug_e], changed = value, True
        if changed:
            self.save({"plug_marks": marks})

    async def _meter_at_plug_in(self, plug_e: str, session_e: str) -> float | None:
        from . import chargers

        start = (datetime.now(ZoneInfo("UTC")) - timedelta(days=3)).isoformat()
        try:
            res = await self.ha.command({"type": "history/history_during_period", "start_time": start, "entity_ids": [plug_e],
                                         "minimal_response": True, "no_attributes": True, "significant_changes_only": False})
            rows = (res or {}).get(plug_e) or []
            at = None
            dc = ((self.ha.states.get(plug_e) or {}).get("attributes") or {}).get("device_class")
            inn = lambda r: chargers.is_plugged(chargers.plug_value({"state": r.get("s"), "attributes": {"device_class": dc}}))
            for prev, row in zip([None, *rows], rows):  # the last time it went from out to in
                if inn(row) and (prev is None or not inn(prev)):
                    at = row.get("lu") or row.get("lc")
            if at is None:
                return None
            when = datetime.fromtimestamp(float(at), ZoneInfo("UTC")).isoformat()
            res = await self.ha.command({"type": "history/history_during_period", "start_time": when, "entity_ids": [session_e],
                                         "minimal_response": True, "no_attributes": True, "include_start_time_state": True})
            first = ((res or {}).get(session_e) or [{}])[0]
            return float(first.get("s"))
        except Exception:  # noqa: BLE001 - no history: the last-changed rule decides
            return None

    def role(self, name: str) -> str | None:
        src = self.settings.get("price_source")
        if name == "price" and self.settings.get("sl_buy"):
            return None  # the user's own Danish deal picked (Strømligning, stromligning.py): its prices win
        if name == "price" and not (src == "tou" and self.settings.get("tou")):
            from . import tempo

            # EDF Tempo through its integration (Tarif EDF): the real price is the day's colour, never spot - taken
            # by itself, and a Tempo sensor picked wins over "spot" too (#228 reports: picked, but spot was used).
            # Another price sensor picked (or none) or an own tariff filled in: as chosen.
            pick = (self.settings.get("roles") or {}).get("price", None)
            if (pick is None or (isinstance(pick, str) and "tempo" in pick)) and (t := tempo.current(self.ha.states)):
                return pick if pick in self.ha.states else t
        if name == "price" and (src in ("spot", "deal") or (src == "tou" and self.settings.get("tou"))):
            return None  # the user picked Energy Pilot's own prices
        # ("Own tariff" tapped but never filled in: no prices at all - the chosen price sensor still counts. A user in
        # New Zealand had no plan for weeks this way, and the shadow days never started.)
        chosen = (self.settings.get("roles") or {}).get(name)
        states = self.ha.states
        if name in ("sell_price", "generator_switch", "generator_running", "other_power", "extra_load", "extra_load_power",
                    "battery_cabinet_temp", "light_sensor", "battery_charge_power", "battery_discharge_power") and not chosen:
            return None  # a changing feed-in price only when the user picks one
        if isinstance(chosen, list):  # several (solar arrays): the first stands for them where only one fits
            chosen = next((e for e in chosen if e in states), None)
        if name == "battery_power" and chosen is None and (pair := self._chosen_battery_pair()):
            return pair[0]  # charge and discharge picked as two sensors (#442): the charge one stands for both
        if chosen == "":
            return None  # switched off by the user
        if name == "battery_soc" and chosen in self._phones():
            chosen = None  # a phone's battery is never the house battery (one was picked, and nothing was controlled)
        if chosen and chosen in states and not (name in ("price", "sell_price") and chosen.split(".")[0] not in PRICE_DOMAINS) \
                and not (hasattr(self, "_unfit") and self._unfit(name, chosen)):
            return chosen  # (a price is never an update, a button or a switch - such a pick is passed over)
        if name in GUARDED_ROLES and self._gone(name) and self._controlling():
            # The user's own sensor is gone (renamed, removed): while Energy Pilot steers the battery it doesn't guess
            # another meter - the battery runs as normal until the sensor is back or chosen again (control._guard).
            return None
        if name == "battery_temp":
            eng = getattr(self, "engine", None)  # found on the battery's own device
            return eng.found_battery_temp() if eng is not None and hasattr(eng, "found_battery_temp") else None
        return self.role_found(name)

    def _unfit(self, name: str, entity: str) -> bool:
        """A pick that can't be this role (its unit says so: a power in W as the feed-in price, a session's kWh as the
        car's power, the battery's health as its level): passed over - checks.py tells the user."""
        from .detect import fits_role

        if name not in ("price", "sell_price", "battery_soc", "battery_power", "pv_power", "grid_power", "house_power",
                        "ev_power", "ev_plug", "ev_soc"):
            return False
        reg = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
        try:
            return not fits_role(name, entity, (self.ha.states.get(entity) or {}).get("attributes") or {}, (reg.get(entity) or {}).get("platform"))
        except Exception:  # noqa: BLE001
            return False

    def unfit_picks(self) -> list[tuple[str, str]]:
        """(role, entity) for each of the user's own picks that is passed over as unfit."""
        out = []
        for name, chosen in (self.settings.get("roles") or {}).items():
            for e in (chosen if isinstance(chosen, list) else [chosen]):
                if isinstance(e, str) and e and e in self.ha.states and self._unfit(name, e):
                    out.append((name, e))
        return out

    def _gone(self, name: str) -> list[str]:
        """The sensor(s) the user chose for this role when none of them is in Home Assistant any more ([] otherwise)."""
        chosen = (self.settings.get("roles") or {}).get(name)
        ids = [e for e in (chosen if isinstance(chosen, list) else [chosen]) if isinstance(e, str) and e]
        return ids if ids and not any(e in self.ha.states for e in ids) else []

    def gone_roles(self) -> dict[str, list[str]]:
        """The battery's own sensors the user chose that are gone from Home Assistant: role -> the chosen ids."""
        return {n: g for n in GUARDED_ROLES if (g := self._gone(n))}

    def _controlling(self) -> bool:
        """Does Energy Pilot steer a battery now (not shadow)?"""
        ctl = getattr(self, "controller", None)
        if ctl is None:
            return False
        try:
            return any(ctl.mode(p) == "control" for p in ["battery", *ctl.bat_parts()])
        except Exception:  # noqa: BLE001 - unknown: as in shadow
            return False

    def role_found(self, name: str) -> str | None:
        """The sensor Energy Pilot finds by itself for a role (a known one, or detected)."""
        states = self.ha.states
        spec = ROLES[name]
        for e in spec["known"]:
            if e in states and states[e].get("state") not in ("unavailable", "unknown", None):
                return e
        found = (self.detected.get(name) or {}).get("entity_id")
        return found if found in states else None

    def source(self, name: str) -> str | None:
        """Where a part was found: "chosen", "known", "energy", "integration:<platform>", "name" or "computed"."""
        chosen = (self.settings.get("roles") or {}).get(name)
        if chosen and not (name == "battery_soc" and chosen in self._phones()):
            return "chosen"
        if name == "battery_power" and chosen is None and self._chosen_battery_pair():
            return "chosen"  # as two sensors (#442)
        e = self.role(name)
        if e is None:
            if name == "house_power" and self.role("grid_power") and self.role("pv_power"):
                return "computed"
            eng = self.engine
            if eng and ((name == "price" and eng.own_prices) or (name in ("solar_today", "solar_tomorrow") and eng.own_solar)
                        or (name == "house_forecast" and eng.house_model.model is not None)):
                return "own"
            return None
        if e in ROLES[name]["known"]:
            return "known"
        if name == "battery_temp":
            return "name"  # found on the battery's device, by its name
        return (self.detected.get(name) or {}).get("source")

    def roles(self) -> dict[str, str | None]:
        return {name: self.role(name) for name in ROLES}

    def _phones(self) -> set[str]:
        """Phones' and tablets' entities (the Companion app), known once the controller has read the registry."""
        return getattr(getattr(self, "controller", None), "phones", None) or set()

    def candidates(self) -> dict[str, list[dict[str, str]]]:
        """For the settings: entities that could fill each part."""
        out: dict[str, list[dict[str, str]]] = {}
        for name, spec in ROLES.items():
            rows = []
            for e, s in self.ha.states.items():
                a = s.get("attributes") or {}
                cls = spec["class"]
                domain = e.split(".")[0]
                unit = str(a.get("unit_of_measurement") or "").lower()
                dc = a.get("device_class")
                # The right kind by device class, or by unit when a template or integration doesn't set one
                # (Victron, templates that add two solar arrays together …).
                if cls == "power" and not (dc == "power" or (domain == "sensor" and not dc and unit in ("w", "kw"))):
                    # A charger without live power (Monta): its kWh counter can be picked - the power is worked out.
                    if not (name == "ev_power" and domain == "sensor" and unit in ("kwh", "wh")
                            and a.get("state_class") in ("total_increasing", "total")):
                        continue
                if cls == "battery" and not (dc == "battery" or (domain == "sensor" and not dc and unit == "%")):
                    continue
                if name == "battery_soc" and e in self._phones():
                    continue  # a phone is not the house battery
                if name in ("battery_soc", "ev_soc") and SOH_RE.search(e):
                    continue  # a battery's health is not its level (#152)
                # A binary plug sensor, or a charger's status list (VEVOR, OCPP …) that says when the car is in.
                if cls == "plug" and not ((domain == "binary_sensor" and dc in ("plug", "power", None))
                                          or (domain == "sensor" and dc == "enum") or chargers_text_plug(e, s)):
                    continue  # (OCPP's "Status Connector" is plain text, #256)
                if cls == "energy" and not (dc == "energy" or (domain == "sensor" and not dc and unit in ("kwh", "wh"))):
                    continue
                if cls == "temperature" and not (dc == "temperature" or (domain == "sensor" and not dc and unit in ("°c", "°f", "c", "f"))):
                    continue
                if cls == "light" and not (domain == "sensor" and (dc in ("illuminance", "irradiance")
                                                                   or unit in LIGHT_UNITS)):
                    continue
                if name in ("price", "sell_price") and domain not in PRICE_DOMAINS:
                    continue  # "update.tibber_price_…" is named like a price but holds none
                if name in ("price", "sell_price") and (dc in ("power", "energy", "current", "voltage")
                                                         or unit in ("w", "kw", "mw", "wh", "kwh", "mwh", "a", "v", "%")):
                    continue  # "grid export power" is named like a feed-in price but holds watts (#275)
                guess = e in spec["known"] or any(w in e for w in spec["words"])
                if name == "sell_price" and not guess and (
                        (domain == "sensor" and (dc == "monetary" or "/kwh" in unit or "/mwh" in unit))
                        or MONEY_UNIT.match(unit) or PRICE_NAME.search(f"{e} {a.get('friendly_name') or ''}")):
                    # (an own helper - "spot less 5 øre" in kr, no /kWh - wasn't listed and couldn't be picked, #352)
                    rows.append({"entity_id": e, "name": a.get("friendly_name") or e, "guess": False})
                    continue  # every price sensor can be the feed-in price (an ENTSO-e/Nord Pool one too), none picked by itself
                if name == "ev_power" and not guess and domain == "sensor" and re.search(r"(battery|charg\w*)_power", e) \
                        and CAR_NAMES.search(f"{e} {a.get('friendly_name') or ''}"):
                    guess = True  # the car's own charging power (BYD's "battery power", #255): offered first, not picked by itself
                if name == "ev_soc":
                    # Cars' levels first; other % sensors may still be picked by hand (a template, MQTT …).
                    guess = e in str((self.detected.get("_ev_soc_options") or {}).get("entity_id", "")).split()
                    if not guess and (a.get("unit_of_measurement") != "%" or e == self.role("battery_soc")):
                        continue
                if name in ("solar_today", "solar_tomorrow") and not guess and domain == "sensor" and unit in ("kwh", "wh"):
                    # Forecast.Solar (energy_production_today), Open-Meteo and others are named otherwise: every
                    # kWh sensor is listed, the forecast-looking ones first - never picked by itself
                    day = name.split("_")[1]
                    if not (day in e and any(w in e for w in ("forecast", "prognose", "production", "prediction"))):
                        rows.append({"entity_id": e, "name": a.get("friendly_name") or e, "guess": False})
                        continue
                    guess = True
                if name == "extra_load":
                    from . import extraload

                    guess = domain == "sensor" and extraload.usable(s)  # only sensors that carry a forecast
                if cls is None and not guess:
                    continue
                rows.append({"entity_id": e, "name": a.get("friendly_name") or e, "guess": guess})
            found = self.role(name)
            if found and not any(r["entity_id"] == found for r in rows):
                rows.append({"entity_id": found, "name": (self.ha.states[found].get("attributes") or {}).get("friendly_name") or found, "guess": True})
            for e in self.role_all(name):
                if not any(r["entity_id"] == e for r in rows):
                    rows.append({"entity_id": e, "name": (self.ha.states[e].get("attributes") or {}).get("friendly_name") or e, "guess": True})
            # The user's own pick stays in the list, even one passed over as unfit (shown first: what they chose)
            picked = (self.settings.get("roles") or {}).get(name)
            picked = [e for e in (picked if isinstance(picked, list) else [picked]) if isinstance(e, str) and e in self.ha.states
                      and not (name == "battery_soc" and e in self._phones())  # (a phone is never offered as the house battery,
                      and not (name in ("price", "sell_price") and e.split(".")[0] not in PRICE_DOMAINS)]  # nor an update as a price)
            for e in picked:
                if not any(r["entity_id"] == e for r in rows):
                    rows.append({"entity_id": e, "name": (self.ha.states[e].get("attributes") or {}).get("friendly_name") or e, "guess": True})
            # Best guesses first, then the rest by name.
            out[name] = sorted(rows, key=lambda r: (r["entity_id"] not in picked, not r.get("guess"), str(r["name"]).lower()))[:150]
        return out

    def all_sensors(self) -> list[dict[str, str]]:
        """Every sensor, for the search field - for whoever can't find theirs in the list."""
        return sorted(({"entity_id": e, "name": (s.get("attributes") or {}).get("friendly_name") or e}
                       for e, s in self.ha.states.items() if e.split(".")[0] in ("sensor", "binary_sensor")),
                      key=lambda r: r["name"].lower())

    # ---------- now ----------

    def main_battery_kwh(self) -> float:
        """Battery 1's size when there are more: what's set, else a capacity sensor, else 10 kWh."""
        guess = self.engine._guess_capacity() if self.engine else None
        return float(self.settings.get("battery_kwh") or guess or 10)

    def flow(self) -> dict[str, Any]:
        r, st = self.roles(), self.ha.states
        arrays = [w for e in self.role_all("pv_power") if (w := _watts(st.get(e))) is not None]
        pv = self.scaled("pv_power", sum(arrays) if arrays else None)  # several arrays are added up
        sun = pv
        # Other power made on the spot (wind …): counted with the sun everywhere power is added up - "pv" is all that is
        # made here - while "sun" stays the panels' own, for what is learned about the sun.
        others = [w for e in self.role_all("other_power") if (w := _watts(st.get(e))) is not None]
        other = max(0.0, sum(others)) if others else None
        if other is not None:
            pv = (pv or 0.0) + other
        house = self.scaled("house_power", _watts(st.get(r["house_power"])) if r["house_power"] else None)
        batt = self.scaled("battery_power", _watts(st.get(r["battery_power"])) if r["battery_power"] else None)
        if (pair := self.battery_pair()) is not None:
            c, d = (self.scaled("battery_power", _watts(st.get(x))) for x in pair)
            batt = None if c is None and d is None else (c or 0) - (d or 0)
        elif batt is not None:
            batt *= self.battery_sign()  # some integrations (Fox ESS Modbus …) count discharging as positive
        soc = self.scaled("battery_soc", _num(st.get(r["battery_soc"])) if r["battery_soc"] else None)
        packs = None
        import time as _time

        from . import batteries

        more = batteries.extras(self.settings)
        # Readings no battery could give (a level jumping from 60 % to 0 after a Modbus link came back, a power of
        # billions of watts) are set aside: the last good one stands in for a while, then unknown (batteries.screen_soc)
        now_s, ok_mem = _time.time(), self.__dict__.setdefault("_plausible", {})
        main_rated = max(batteries.main_kw(self.settings))
        batt = batteries.screen_power(ok_mem, "battery_w", batt, main_rated, now_s)
        main_key = r["battery_soc"] or "battery"
        raw_soc = soc
        soc = batteries.screen_soc(ok_mem, main_key, soc, self.main_battery_kwh, max(main_rated, abs(batt or 0.0) / 1000), now_s)
        if soc is None and raw_soc is not None and not more:
            soc = batteries.held_soc(ok_mem, main_key, now_s)  # (more batteries: hold_levels below holds it)
        if more:
            # More than one battery: the plan sees one - the level weighted by size, the powers added up.
            main = {"name": str(self.settings.get("battery_name") or ""), "soc": soc, "power": batt, "kwh": self.main_battery_kwh()}
            votes = ((self.engine.learning.state.get("battery_signs") if self.engine else None) or {})
            meters = {r.get(k) for k in ("grid_power", "house_power")} | set(self.role_all("pv_power"))
            meters.discard(None)
            # an extra battery's power set to the grid's, the house's or the sun's meter (#145): not read - the grid
            # was added to the battery (checks.py says so)
            others = [batteries.read(st, {**b, "power": None} if b.get("power") in meters else b,
                                     batteries.sign_found(votes.get(b.get("power") or ""))) for b in more]
            for i, (b, x) in enumerate(zip(more, others)):
                key = b.get("soc") or f"bat{i + 2}"
                x["power"] = batteries.screen_power(ok_mem, f"{key}_w", x["power"], batteries.extra_kw(b), now_s)
                x["soc"] = batteries.screen_soc(ok_mem, key, x["soc"], x["kwh"], max(batteries.extra_kw(b), abs(x["power"] or 0.0) / 1000), now_s)
            # One battery not read for a moment (a Modbus link that drops, a local API slow after a restart, #119): its
            # last level for up to 10 minutes keeps the plan for the others - the pack itself stays unknown, so that
            # battery alone is held (control._guard) and gets no share of following the house (follow.split)
            keys = [r["battery_soc"] or "battery"] + [b.get("soc") or f"bat{i + 2}" for i, b in enumerate(more)]
            held = batteries.hold_levels(self.__dict__.setdefault("_soc_seen", {}), keys, [main] + others, _time.time())
            soc, batt = batteries.combine(held[0], held[1:])
            packs = [main] + others
        # Batteries another system steers (#119): their power is part of the house's balance, never of the plan's battery
        seen = [batteries.read(st, b) for b in batteries.watched(self.settings)]
        wpow = sum(float(x["power"] or 0.0) for x in seen)
        grid = self.scaled("grid_power", _watts(st.get(r["grid_power"])) if r["grid_power"] else None)
        if (gpair := self.grid_pair()) is not None:
            b, s_ = (self.scaled("grid_power", _watts(st.get(x))) for x in gpair)
            grid = None if b is None and s_ is None else (b or 0) - (s_ or 0)
        if grid is not None:
            self._watch_grid(grid, house, pv, batt, self.scaled("ev_power", _watts(st.get(r["ev_power"])) if r["ev_power"] else None), wpow)
            grid *= self.grid_sign()  # some meters (Solis/SolaX PCC …) count buying as negative
        ev = self.scaled("ev_power", _watts(st.get(r["ev_power"])) if r["ev_power"] else None)
        from . import chargers

        plug = self._plug_now(r["ev_plug"], chargers.plug_value(st.get(r["ev_plug"]))) if r["ev_plug"] else None
        own_plugs = [c.get("plug") for c in self.settings.get("cars") or [] if isinstance(c, dict) and c.get("plug")]
        if r["ev_plug"] and len(own_plugs) >= 2 and r["ev_plug"] in own_plugs:
            # The charger's "plugged in" is one car's own cable (the charger has none, #321: a Tesla's in an Emaldo
            # box): with the other car in, that one says "not plugged" - any of the cars' own cables tells instead
            plug = any(self._plug_now(e, chargers.plug_value(st.get(e))) for e in own_plugs if e in st) or plug
        if plug is None:
            # No plug sensor on the charger, but the cars all have the same one (SmartEVSE's "Car connected" set on
            # each car, #245 reports): that one tells for the charger. Unknown/unavailable: as before.
            own = {c.get("plug") for c in self.settings.get("cars") or [] if isinstance(c, dict)}
            if len(own) == 1 and (e := own.pop()):
                v = str((st.get(e) or {}).get("state") or "").strip().lower()
                if v not in ("", "unknown", "unavailable", "none"):
                    plug = chargers.is_plugged(v)
        if plug is None and self.settings.get("ev_switch"):
            plug = True  # a plain switch (a smart plug) can't tell whether a car is in: taken as plugged in, or it never turns on

        cars = [chargers.read(st, c, self.settings.get("plug_marks")) for c in chargers.live(self.settings)] or None
        ev_main = ev  # the first charger alone - the one a supplier (Intelligent Octopus Go) runs (#383)
        if cars and any(c["power"] is not None for c in cars):
            ev = (ev or 0.0) + sum(c["power"] or 0.0 for c in cars)  # all the chargers: shown and taken out of the house together
        ev_est, measured_grid_now, from_car = False, grid is not None, False
        if r["ev_power"] and not cars and grid is not None and self._cloud_ev_stale(ev, (pv or 0) + grid - (batt or 0)):
            ev = 0.0
        if r["ev_power"] and plug and not cars and (ev or 0) < 200 and grid is not None and measured_grid_now:
            # A car measured only through its maker's cloud (MySkoda, Tesla, VW …) can show 0 for many minutes while it
            # charges (#107): the charger's own power is taken when the car says it charges and the house really uses it
            if (guess := self._ev_guess(st, r["ev_power"], (pv or 0) + grid - (batt or 0))) is not None:
                ev, ev_est = guess, True
        if not r["ev_power"] and r["ev_plug"] and plug and not cars and grid is not None:
            # No charger power at all (an Alfen not in Home Assistant, #254): the car's own "charging" says it charges,
            # and the charger's set power is what it takes - the car isn't counted as the house (nor fed by the battery)
            if (guess := self._ev_from_car(st, r["ev_plug"], (pv or 0) + grid - (batt or 0))) is not None:
                ev, ev_est, from_car = guess, True, True
        # Positive battery = charging (Growatt reports discharge as negative). Grid: positive = buying.
        house_raw = house
        if house is not None and ev and self.engine and (self.engine.ev_in_house()
                                                         or (from_car and self.settings.get("ev_in_house") is None)):
            house = max(0.0, house - ev)  # the car is in the house's sensor: it is shown (and planned) on its own
        ev_grid_added, grid_raw = False, grid
        votes = (getattr(getattr(self.engine, "learning", None), "state", None) or {}).get("ev_grid") if self.engine else None
        if grid is not None and ev and ev > 0 and _evgrid.add_car(self.settings, votes):
            # the grid meter doesn't see the car (#346): it's bought beside it - the owner's "No", or learned (the votes
            # go on from grid_raw and can take it back, #437)
            grid, ev_grid_added = grid + ev, True
        measured_grid = grid is not None  # from a meter, not worked out from the others below
        if grid is None and None not in (pv, house):
            grid = (house or 0) + (ev or 0) + (batt or 0) + wpow - (pv or 0)
        if house is None and None not in (pv, grid):
            house = max(0.0, (pv or 0) + (grid or 0) - (batt or 0) - (ev or 0) - wpow)  # what's left is the house
        return {
            "pv": pv, "sun": sun, "other": other, "house": house, "battery": batt, "soc": soc, "grid": grid, "ev": ev, "plug": plug,
            "ev_main": ev_main if cars else ev, "batteries": packs, "cars": cars, "grid_measured": measured_grid, "ev_est": ev_est, "watched": seen or None,
            "extra": self._extra_now(st), "ev_grid_added": ev_grid_added, "grid_raw": grid_raw, "house_raw": house_raw,
            "ev_grid_learned": ev_grid_added and _evgrid.chosen(self.settings) is None, "mains": self.mains_power(st),
            "has": {"pv": pv is not None, "battery": soc is not None or batt is not None, "grid": grid is not None,
                    "ev": r["ev_power"] is not None or r["ev_plug"] is not None},
        }

    def _ev_from_car(self, st: dict[str, Any], plug_e: str, used_w: float) -> float | None:
        """The car's "charging" binary sensor on the same device as its plug sensor is on: the charger's set power (at
        most what the house uses now). Else None."""
        reg = (getattr(self.controller, "_ent_reg", None) or {}) if self.controller else {}
        dev = (reg.get(plug_e) or {}).get("device_id")
        if not dev:
            return None
        ch = next((x["entity_id"] for x in reg.values() if x.get("device_id") == dev and x["entity_id"].startswith("binary_sensor.")
                   and x["entity_id"] != plug_e and re.search(r"(charging|opladen|laden|lader|lädt|charge|laddar)$",
                                                               str(x.get("translation_key") or x["entity_id"]))
                   and not re.search(r"plug|cable|stik|stekker|kabel|connected|lock|door|port|error|fault", x["entity_id"])), None)
        if not ch or (st.get(ch) or {}).get("state") != "on":
            return None
        try:
            kw = float(self.settings.get("charger_kw") or 0)
        except (TypeError, ValueError):
            return None
        if kw <= 0 or used_w < kw * 600:
            return None
        return min(kw * 1000, used_w)

    def ev_cloud(self) -> str | None:
        """The car's power sensor comes from a car maker's cloud (MySkoda, Tesla …), not a charger on the wall: its
        "charging state" entity on the same car, if it has one (else "")."""
        from .detect import CAR_PLATFORMS

        e = self.roles().get("ev_power")
        reg = getattr(self.controller, "_ent_reg", None) or {} if self.controller else {}
        me = reg.get(e) if e else None
        if not me or me.get("platform") not in CAR_PLATFORMS or me.get("platform") in ("evcc_intg", "ocpp"):
            return None
        for x in reg.values():
            if x.get("device_id") and x.get("device_id") == me.get("device_id") and x["entity_id"].startswith("sensor.") \
                    and re.search(r"charg(ing|e)_(state|status)$", str(x.get("translation_key") or x["entity_id"])):
                return x["entity_id"]
        return ""

    def _extra_now(self, st: dict[str, Any]) -> dict[str, Any] | None:
        """The extra load's own meter (a heat pump, role extra_load_power) for the flow: part of the house, shown on
        its own (#341). None when none is chosen or it can't be read."""
        ents = self.extra_power_ents()
        vals = [w for e in ents if (w := _watts(st.get(e))) is not None]
        if not vals:
            return None
        a = (st.get(ents[0]) or {}).get("attributes") or {}
        text = f"{ents[0]} {a.get('friendly_name') or ''}"
        heat = bool(re.search(HEAT_RE, text, re.I))
        return {"power": round(max(0.0, sum(vals))), "heat": heat}

    def extra_power_ents(self) -> list[str]:
        """The extra load's own power meter(s) - for the flow and the card only."""
        roles = self.settings.get("roles") or {}
        ents = self.role_all("extra_load_power") if roles.get("extra_load_power") else []
        if not ents and (pick := roles.get("extra_load")):
            # Its power meter picked as the forecast instead (#341: the two fields sit one above the other): shown in
            # the flow all the same - only here, the plan still has no forecast for it and takes nothing out of the house
            from . import extraload

            st_ = self.ha.states or {}
            ents = [e for e in (pick if isinstance(pick, list) else [pick]) if isinstance(e, str) and e in st_
                    and not extraload.usable(st_[e]) and _is_power_state(st_[e])]
        return ents

    def _plug_now(self, entity: str, state: Any) -> bool:
        """The plug sensor's answer - and while it drops out for a moment (OCPP mid-session, #256), the last one it gave,
        for up to 15 minutes."""
        import time as _time

        from . import chargers

        last = self.__dict__.setdefault("_plug_last", {})
        v = str(state or "").strip().lower()
        if v in ("", "unavailable", "unknown", "none"):
            seen = last.get(entity)
            return bool(seen and _time.time() - seen[1] < 900 and seen[0])
        plugged = chargers.is_plugged(state)
        last[entity] = (plugged, _time.time())
        return plugged

    def _cloud_ev_stale(self, ev: float | None, used_w: float) -> bool:
        """A car maker's cloud lags the other way too: 5 kW minutes after the car stopped, more than the whole house
        takes from the meters (#107). The car can't use more than that - it isn't charging."""
        return bool(ev) and ev > used_w + 300 and self.ev_cloud() is not None

    def _ev_guess(self, st: dict[str, Any], ev_entity: str, used_w: float) -> float | None:
        """The car's power when its own sensor lags (a car maker's cloud): its "charging state" says charging and the
        house uses at least most of the charger's power. Else None."""
        state_e = self.ev_cloud()
        if not state_e:
            return None
        try:
            kw = float(self.engine.charger_kw() if self.engine and hasattr(self.engine, "charger_kw") else self.settings.get("charger_kw") or 0)
        except (TypeError, ValueError):
            return None
        if kw <= 0 or used_w < kw * 800 or str((st.get(state_e) or {}).get("state", "")).lower() != "charging":
            return None
        return min(kw * 1000, used_w)

    def engine_decision(self, lang: str) -> dict[str, Any] | None:
        b = ((self.engine.result if self.engine else None) or {}).get("battery")
        if not b:
            return None
        key = {"discharge": "FREE_DISCHARGE", "charge": "FREE_CHARGE", "grid": "GRID_CHARGE", "hold": "FREE_HOLD", "export": "FREE_EXPORT"}[b["now"]]
        first = (b.get("steps") or [{}])[0]
        if key == "FREE_HOLD" and (first.get("grid") or 0) < -0.01 and self.sell_sun() and self.controller and self.controller.can_block_sun():
            key = "SELL_SUN"  # the sun's surplus is sold, not stored
        if (getattr(self.controller, "car_hold", False) or getattr(self.controller, "car_house_only", False)) \
                and key in ("FREE_DISCHARGE", "FREE_HOLD"):
            key = "CAR_GRID"  # a charger Energy Pilot doesn't control: the battery is kept for the house (control.intents)
        elif ((self.flow() or {}).get("ev") or 0) > 1000 and key in ("FREE_DISCHARGE", "FREE_HOLD"):
            key = "CAR_HELP" if key == "FREE_DISCHARGE" else "CAR_GRID"  # the car charging: what the battery does for it
        if key == "CAR_GRID":
            # #268: the car on the sun ("Sun only", 3.8 kW of sun) was said to charge from the grid
            f = self.flow() or {}
            ev, grid = f.get("ev") or 0, f.get("grid") or 0
            if ev > 1000 and grid < ev * 0.3:
                key = "CAR_SUN"
        if key == "FREE_HOLD":
            # At or below its minimum there is nothing to keep: "saving the power for later" read wrong (#119)
            soc = (self.flow() or {}).get("soc")
            try:
                floor = float(self.engine.settings().min_soc) if self.engine else None
            except Exception:  # noqa: BLE001
                floor = None
            if soc is not None and floor is not None and soc <= floor + 0.5:
                # Tomorrow's prices still a guess: said so - "charging doesn't pay" read wrong next to a dearer tomorrow
                # the app itself showed (#223)
                key = "AT_MIN_EST" if (getattr(self, "price_info", None) or {}).get("estimated") else "AT_MIN"
        text, kind = DECISIONS.get(lang, DECISIONS["en"]).get(key) or DECISIONS["en"][key]
        notes = NOTES.get(lang, NOTES["en"])
        return {"key": key, "text": text, "kind": kind, "reason": None, "target": b["target"], "plan": [], "engine": True,
                "saving": b["saving"], "blocked": self._not_discharging(key),
                "notes": [notes.get(n) or NOTES["en"].get(n, n) for n in getattr(self.engine, "notes", None) or []]}

    def _not_discharging(self, key: str) -> bool:
        """The plan says the battery covers the house, but for 5 minutes it has stood still while the house buys from
        the grid: the headline then says it is planned, not happening (something else holds the battery back)."""
        import time

        f = self.flow() or {}
        b, g, soc = f.get("battery"), f.get("grid"), f.get("soc")
        idle = key == "FREE_DISCHARGE" and b is not None and -50 < b < 50 and (g or 0) > 100 and (soc is None or soc > 15)
        if not idle:
            self._idle_since = None
            return False
        now = time.time()
        if getattr(self, "_idle_since", None) is None:
            self._idle_since = now
        return now - self._idle_since >= 300

    def decision(self, lang: str) -> dict[str, Any] | None:
        """Energy Pilot's own decision - the same plan as the curve below it. Another system (AppDaemon) that
        plans the battery is shown beside it, so the two can be compared."""
        own, other = self.engine_decision(lang), self.other_decision(lang)
        if not own:
            return other
        if other:
            own = {**own, "other": {"text": other["text"], "kind": other["kind"]}}
        return own

    def other_decision(self, lang: str) -> dict[str, Any] | None:
        """What another system planning the battery (AppDaemon) decided - None when there is none."""
        e = self.role("battery_plan")
        s = self.ha.states.get(e) if e else None
        if not s:
            return None
        a = s.get("attributes") or {}
        key = str(s.get("state"))
        text, kind = DECISIONS.get(lang, DECISIONS["en"]).get(key, (key.replace("_", " ").capitalize(), "hold"))
        return {"key": key, "text": text, "kind": kind, "reason": a.get("appdaemon_reason"),
                "target": a.get("ad_soc_target"), "plan": a.get("battery_charge_plan") or []}

    # ---------- today's plan ----------

    def runtime(self, plan: dict[str, Any], flow: dict[str, Any]) -> dict[str, Any] | None:
        """How long the battery lasts (runtime.py) - only with a battery."""
        if not self.engine or not ((flow or {}).get("has") or {}).get("battery"):
            return None
        from . import runtime

        try:
            b = self.engine.settings()
            tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
            now = datetime.now(tz)
            res = self.engine.result or {}
            r = runtime.compute(plan, flow, b.capacity_kwh, b.min_soc, now, getattr(self.engine, "storm", None),
                                steps=(res.get("battery") or {}).get("steps"), events=self._rt_events(res, now),
                                sky=self._sky())
        except Exception:  # noqa: BLE001
            return None
        if r is not None:
            self._steady_until(r, now)
            try:
                r["stats"] = self.engine.battstats.summary(now, b.min_soc) if getattr(self.engine, "battstats", None) else None
                r["sun_share"] = self.engine.ledger.summary(now).get("sun_share")
            except Exception:  # noqa: BLE001
                pass
        return r

    def _steady_until(self, r: dict[str, Any], now: datetime) -> None:
        """The battery's "lasts until" in 10-minute steps - and, when it is empty, the time it became empty (not "now"
        on every round, which made the sensor change every 15 seconds). The house's use to 0.1 kW, for the same reason."""
        if isinstance(r.get("house_kw"), (int, float)):
            r["house_kw"] = round(r["house_kw"], 1)
        if r.get("empty"):
            since = getattr(self, "_empty_since", None)
            if not since:
                since = self._empty_since = now.replace(second=0, microsecond=0).isoformat()
            r["until"], r["hours"] = since, 0.0
            return
        self._empty_since = None
        if r.get("until"):
            t = datetime.fromisoformat(r["until"])
            t = t.replace(second=0, microsecond=0) - timedelta(minutes=t.minute % 10)
            r["until"], r["hours"] = t.isoformat(), round(max(0.0, (t - now).total_seconds() / 3600), 1)
        elif r.get("hours") is not None:
            r["hours"] = round(r["hours"], 1)

    def _sky(self) -> dict[str, Any] | None:
        """Sunset and sunrise, from HA's own sun."""
        a = ((self.ha.states.get("sun.sun") or {}).get("attributes") or {})
        return {"set": a.get("next_setting"), "rise": a.get("next_rising")} if a.get("next_setting") else None

    def _rt_events(self, res: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
        """What else runs on the plan: the car's charges and the small things - an icon at each start."""
        out: list[dict[str, Any]] = []

        def starts(hours: list[str], icon: str) -> None:
            prev = None
            for t in sorted(hours or []):
                d = datetime.fromisoformat(t)
                if prev is None or (d - prev).total_seconds() > 3600:
                    out.append({"t": d.replace(minute=0).isoformat(), "icon": icon})
                prev = d

        starts((res.get("car") or {}).get("hours") or [], "🚗")
        for c in res.get("cars") or []:
            starts(c.get("hours") or [], "🚗")
        icons = {"dish": "🍽️", "dryer": "🌀", "wash": "🧺", "mower": "🌱", "bike": "🚲", "tool": "🔧", "heater": "🔥"}
        try:
            for t in self.engine.things.view(self.settings, now) if self.settings.get("things") else []:
                ic = icons.get(t.get("icon"), "🔌")
                if t.get("start"):
                    out.append({"t": datetime.fromisoformat(t["start"]).replace(minute=0, second=0, microsecond=0).isoformat(), "icon": ic})
                else:
                    starts(t.get("hours") or [], ic)
        except Exception:  # noqa: BLE001
            pass
        return out

    def _remembered(self, prices: dict[datetime, float], now: datetime, tz: Any) -> dict[datetime, float]:
        """Real prices are remembered for a week (pricememo.py). With none at all - the price integration gone after a
        power cut (#344) - the newest day remembered stands in, marked so, and the integration is named."""
        memo = self.__dict__.get("_price_memo")
        if memo is None:
            from .pricememo import PriceMemory

            memo = self._price_memo = PriceMemory(self.file.parent / "energy_pilot_price_memory.json")
        try:
            if prices:
                memo.keep(prices, self.role("price"), now)
                return prices
            if self.settings.get("offgrid"):
                return prices
            down = memo.entity in (self.ha.states or {}) and (self.ha.states[memo.entity] or {}).get("state") in ("unavailable", "unknown", None)
            if not down and self.role("price") is None and self.settings.get("price_source") not in ("spot", "deal", "tou"):
                # no price in use and the one remembered isn't down (removed, or working but not picked): say that no
                # price is chosen - "isn't answering" sent a user to reload a working integration (#439)
                self.price_info["unchosen"] = True
            elif (name := self._price_gone(memo.entity)):
                self.price_info["gone"] = name
            got = memo.fill(now, tz)
            if got:
                self.price_info["remembered"] = True
            return got
        except Exception:  # noqa: BLE001 - only a stand-in: without it, as before
            import logging

            logging.getLogger(__name__).debug("Price memory failed", exc_info=True)
            return prices

    def _offer_prices(self, prices: dict[datetime, float], tz: Any, now: datetime) -> tuple[dict[datetime, float], str | None]:
        """The deal picked under "your deal" (Australia, Italy, the US: tariffs.offer_prices) as the buy price - only
        when no price is chosen: a price sensor, spot, an own tariff or a Strømligning deal always wins (#439). An
        index-linked deal with no hourly index leaves Energy Pilot's own spot prices in place (they follow the market)."""
        st = self.settings
        cur, src = st.get("tariff_current"), st.get("price_source")
        tf = getattr(self, "tariffs", None)
        if not cur or tf is None or src in ("spot", "tou") or st.get("sl_buy") or self.role("price") is not None:
            return {}, None
        from .sources import ZONES

        country = str(self.ha.config.get("country") or "").upper()
        if st.get("tou") and (src in (None, "auto") and country not in ZONES):
            return {}, None  # the own tariff filled in is used (engine.refresh_prices)
        d = next((x for x in (tf.c.get("sched") or []) if x.get("id") == cur), None)
        if not d:
            return {}, None
        try:
            from .pricefeed import parse
            from .tariffs import offer_prices

            day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
            index: dict[datetime, float] = {}
            if d.get("index") or d.get("index_val") is not None:
                # the market price the deal follows: the PUN sensor picked as the sell price (Italy), hour by hour
                sell = self.role("sell_price")
                st_s = (self.ha.states.get(sell) or {}) if sell else {}
                label = f"{sell} {(st_s.get('attributes') or {}).get('friendly_name') or ''}".lower()
                if sell and "pun" in label:
                    got = parse(st_s.get("attributes") or {}, tz, day0)
                    index = {k: v for k, v in got.items() if v is not None and -0.5 < v < 1.5}  # EUR/kWh only
            if (d.get("index") or d.get("index_val") is not None) and not index and prices:
                return {}, None
            out = offer_prices(d, day0, tz, index)
        except Exception:  # noqa: BLE001 - as before without it
            import logging

            logging.getLogger(__name__).debug("Offer prices failed", exc_info=True)
            return {}, None
        if out and d.get("partial") and isinstance(getattr(self, "price_info", None), dict):
            self.price_info["offer_est"] = True  # Italy: the grid charges and taxes on top are an estimate (IT_COMMON)
        return out, (f"{d.get('name')} ({d.get('supplier')})" if d.get("supplier") else str(d.get("name") or cur)) if out else None

    def _price_gone(self, entity: str | None) -> str | None:
        """The integration whose price sensor gave the prices and is now gone or unavailable - by its name."""
        if not entity:
            return None
        st = (self.ha.states or {}).get(entity)
        if st is not None and st.get("state") not in ("unavailable", "unknown", None):
            return None
        from .pricememo import integration_name

        reg = (getattr(self.controller, "_ent_reg", None) or {}) if self.controller else {}
        if (name := integration_name((reg.get(entity) or {}).get("platform"))):
            return name
        if entity.startswith("sensor.octopus_energy_"):
            return "Octopus Energy"
        return ((st or {}).get("attributes") or {}).get("friendly_name") or entity

    def plan(self) -> dict[str, Any]:
        """Hour by hour for today and tomorrow (as far as prices reach): price, sun, house, battery charging."""
        tz = ZoneInfo(self.ha.config.get("time_zone") or "UTC")
        now = datetime.now(tz)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        hours: dict[str, dict[str, Any]] = {}

        def slot(dt: datetime) -> dict[str, Any] | None:
            dt = dt.astimezone(tz)
            if dt < start or dt >= start + timedelta(days=2):
                return None
            key = dt.strftime("%Y-%m-%dT%H%z")  # with the offset: the two 02:00 hours of the autumn clock change apart
            return hours.setdefault(key, {"t": dt.replace(minute=0, second=0, microsecond=0).isoformat()})

        from .pricefeed import collect

        prices, self.price_info = collect(self.ha.states, self.role("price"),
                                          (self.engine.own_prices if self.engine else []) or [], tz,
                                          (self.engine.service_prices if self.engine else []) or [], self.price_scale() * self.spot_factor(),
                                          *self.spot_extra())
        if self.settings.get("price_hourly"):
            prices = hourly_avg(prices)  # the supplier bills each hour at its quarters' average (#118: Budget Energie)
        offer, oname = self._offer_prices(prices, tz, now)
        if offer:  # no buy price chosen, but the user's own deal is (#439): its prices, before any remembered ones
            prices = offer
            self.price_info["offer"] = oname
        prices = self._remembered(prices, now, tz)  # the price sensor gone (#344): the last days' prices stand in
        self.fine_prices = prices  # quarter/half-hour prices as they come - the engine plans in those slots
        if self.engine and getattr(self.engine, "service_failed", None):
            self.price_info["service_failed"] = self.engine.service_failed  # (#119) own spot prices in its place
        if not prices and not self.settings.get("offgrid"):
            self.price_info["none"] = True  # no prices at all (the market's data is late): the battery runs as normal
        if prices:
            buckets: dict[str, list[float]] = {}
            for dt, value in sorted(prices.items()):
                if (h := slot(dt)) is not None:
                    buckets.setdefault(h["t"], []).append(value)
            for key, h in hours.items():
                if h["t"] in buckets:
                    b = buckets[h["t"]]
                    h["price"] = round(sum(b) / len(b), 3)
                    if len(b) > 1 and max(b) - min(b) > 0.0005:
                        h["q"] = [round(v, 3) for v in b]  # the hour's quarters (or halves): the graphs draw each
        # Tomorrow's prices before they're out (around 13:00): estimated - replaced by the real ones when they come.
        if self.engine and prices:
            last = max(prices)
            end = start.replace(hour=0) + timedelta(days=2)  # to the end of tomorrow
            gaps = [t for t in (start + timedelta(hours=i) for i in range(48))
                    if last < t < end and "price" not in hours.get(t.astimezone(tz).strftime("%Y-%m-%dT%H%z"), {})]
            if gaps:
                eng = self.engine
                est = eng.price_model.estimate(gaps, eng.weather if eng.weather and eng.weather.hours else None, eng.mixer.share("price"),
                                              eng.mixer.zone_share("price") if hasattr(eng.mixer, "zone_share") else 0.0)
                # Octopus Agile: Agile Predict's forecast for the whole market wins over the own estimate.
                agile = getattr(eng, "agile_forecast", None) or {}
                if agile:
                    for t in gaps:
                        vals = [v for when, v in agile.items() if t <= when < t + timedelta(hours=1)]
                        if vals:
                            est[t] = sum(vals) / len(vals)
                    self.price_info["forecast"] = "Agile Predict"
                for when, v in est.items():
                    if (h := slot(when)) is not None:
                        h["price"], h["est"] = round(v, 3), True
                self.price_info["estimated"] = len(est)
        for role in ("solar_today", "solar_tomorrow"):
            for e in self.role_all(role):
                if not (s := self.ha.states.get(e)):
                    continue
                for p in (s.get("attributes") or {}).get("detailedHourly") or []:
                    try:
                        dt = datetime.fromisoformat(str(p.get("period_start")))
                        kwh = float(p.get("pv_estimate"))
                    except (TypeError, ValueError):
                        continue
                    if (h := slot(dt)) is not None:
                        h["sun"] = round(h.get("sun", 0.0) + kwh, 2)  # several forecasts (arrays) add up
                        try:  # Solcast's poor day (10 % chance of less): how sure the forecast is
                            h["sun10"] = round(h.get("sun10", 0.0) + min(kwh, float(p.get("pv_estimate10"))), 2)
                        except (TypeError, ValueError):
                            pass
        # Not every forecast sensor carries the hours (Solcast does): next the ones that carry them in another
        # shape (Open-Meteo Solar Forecast's wh_period), then Home Assistant's Energy dashboard forecast
        # (Forecast.Solar and the rest), and last its own learned forecast - so the plan always knows the sun.
        has_sun = any("sun" in h for h in hours.values())
        if not has_sun:
            per: dict[datetime, float] = {}
            for role in ("solar_today", "solar_tomorrow"):
                for e in self.role_all(role):
                    a = (self.ha.states.get(e) or {}).get("attributes") or {}
                    for t, wh in (a.get("wh_period") or {}).items() if isinstance(a.get("wh_period"), dict) else []:
                        try:
                            per[datetime.fromisoformat(str(t))] = float(wh) / 1000  # the same moment twice: once
                        except (TypeError, ValueError):
                            continue
            for dt, kwh in per.items():
                if (h := slot(dt)) is not None:
                    h["sun"] = round(h.get("sun", 0.0) + kwh, 3)
                    has_sun = True
        self.sun_source = "sensor" if has_sun else None
        if not has_sun and self.engine and getattr(self.engine, "ha_solar", None):
            for when, kwh in self.engine.ha_solar.items():
                if (h := slot(when)) is not None:
                    h["sun"] = round(h.get("sun", 0.0) + kwh, 2)
                    has_sun, self.sun_source = True, "energy"
        if not has_sun and self.engine and self.engine.own_solar:
            for when, kwh in self.engine.own_solar.items():
                if (h := slot(when)) is not None:
                    h["sun"] = kwh
                    self.sun_source = "own"
        if any("sun" in h for h in hours.values()):
            for h in hours.values():  # forecasts leave out the night (Forecast.Solar): no number is no sun
                h.setdefault("sun", 0.0)
        if (e := self.role("house_forecast")) and (s := self.ha.states.get(e)):
            hourly = (s.get("attributes") or {}).get("hourly_kwh") or []
            if isinstance(hourly, list):
                for i, kwh in enumerate(hourly[:24]):
                    if isinstance(kwh, (int, float)) and (h := slot(start + timedelta(hours=i))) is not None:
                        h["house"] = round(kwh, 2)
            elif isinstance(hourly, dict):
                for k, kwh in hourly.items():
                    try:
                        if (h := slot(start + timedelta(hours=int(k)))) is not None:
                            h["house"] = round(float(kwh), 2)
                    except (TypeError, ValueError):
                        continue
        by_hour: dict[str, list[str]] = {}  # the user's own choices are kept by "YYYY-MM-DDTHH" (without the offset)
        for key in hours:
            by_hour.setdefault(key[:13], []).append(key)
        for k, v in (self.settings.get("manual") or {}).items():
            for key in by_hour.get(k[:13], []):
                if len(k) == 13:
                    hours[key]["manual"] = v  # the user's own choice for that hour
                else:  # … or for one half of it ("…T19:30", a half-hourly tariff): the row is the whole hour
                    hours[key].setdefault("manual_half", {})[k[14:16]] = v
        for part, own in (self.settings.get("car_manual") or {}).items():
            for k, v in (own or {}).items() if isinstance(own, dict) else ():
                for key in by_hour.get(k, []):
                    hours[key].setdefault("car_man", {})[part] = v  # the user's own choice for a car that hour
        # The plan shows Energy Pilot's own charging; another system's plan (AppDaemon) is only compared.
        res = (self.engine.result if self.engine else None) or {}
        # For the detailed plan (Plan > Detailed plan): what the battery does, what is bought (+) or sold (-), and the
        # feed-in price that hour - a slot of a quarter hour adds to its hour.
        sells = self.engine.sell_prices() if self.engine and hasattr(self.engine, "sell_prices") else {}
        fixed_sell = (self.engine.sell_fixed() if self.engine and hasattr(self.engine, "sell_fixed")
                      else float(self.settings.get("sell_price") or 0) if self.settings.get("sell") else 0.0)
        from .engine import shown_action

        sun_sold = self.sell_sun()
        for st in (res.get("battery") or {}).get("steps", []):
            st = {**st, "action": shown_action(st, sun_sold)}  # a hold that buys nothing runs normally (#97)
            if (h := slot(datetime.fromisoformat(st["t"]))) is not None:
                h["soc"] = st["soc"]
                if st.get("worth") is not None and "worth" not in h:
                    # what a stored kWh is worth to the plan after the hour's first slot - with that slot's own price
                    # and action, so the "why" never sets a quarter's worth against the hour's average
                    h["worth"], h["worth_p"], h["worth_a"] = st["worth"], st.get("price"), st["action"]
                h["grid"] = round(h.get("grid", 0.0) + float(st.get("grid") or 0.0), 3)
                if "sun" in st:  # the sun and the house the plan counts on (after its corrections): the table adds up
                    h["p_sun"] = round(h.get("p_sun", 0.0) + float(st["sun"]), 3)
                    h["p_house"] = round(h.get("p_house", 0.0) + float(st["house"]), 3)
                    h["p_slots"] = h.get("p_slots", 0) + 1
                if "action" in h and h.get("action") != st["action"] and not h.get("mixed"):
                    h["mixed"] = True  # the quarters of the hour do different things
                if st["action"] != "hold" or "action" not in h:
                    h["action"] = st["action"]
                if "sell" not in h and self.engine is not None and hasattr(self.engine, "sell_at"):
                    try:
                        h["sell"] = round(self.engine.sell_at(sells, datetime.fromisoformat(st["t"]), fixed_sell), 3)
                    except Exception:  # noqa: BLE001 - the table just shows no feed-in price
                        pass
                if st["action"] in ("charge_grid", "charge_sun"):
                    h["charge"] = True
                elif st["action"] == "export":
                    h["export"] = True  # sells from the battery
        # What the cars take in each hour (kWh): full speed through the planned slots until what they need is in.
        from . import chargers

        # Only chargers Energy Pilot really runs: a charger in shadow is charged by something else (the car's own app,
        # Octopus, an automation), and Energy Pilot's guess at its slots would show charging that won't happen.
        ctl = getattr(self, "controller", None)
        running = (lambda part: ctl.mode(part) == "control") if ctl else (lambda part: False)
        cars = [(res.get("car"), self.engine.charger_kw() if self.engine and hasattr(self.engine, "charger_kw") else float(self.settings.get("charger_kw") or 7.4), "car")]
        kw_of = (lambda x, part: self.engine.extra_kw(x, part)) if self.engine and hasattr(self.engine, "extra_kw") \
            else (lambda x, part: float(x.get("charger_kw") or 7.4))
        cars += [(c, kw_of(x, f"car{i + 2}"), f"car{i + 2}") for i, (c, x) in enumerate(zip(res.get("cars") or [], chargers.extras(self.settings)))]
        # A charger in shadow: the charge Energy Pilot would have made (kept from when the car was plugged in), drawn
        # apart from real plans - to compare with what charges the car today, not as something that will happen.
        ghosts = (getattr(self.engine, "ghosts", None).s if self.engine and getattr(self.engine, "ghosts", None) else {})
        for _plan, kw, part in cars:
            g = (ghosts.get(part) or {}).get("plan")
            if running(part) or not g:
                continue
            left, step = float(g.get("need") or 0), float(g.get("slot_h") or 1)
            for t in g.get("hours") or []:
                if (h := slot(datetime.fromisoformat(t))) is not None:
                    h["car_ghost"] = True
                    got = min(float(g.get("kw") or kw) * step, left) if left > 0 else 0.0
                    left -= got
                    h["car_ghost_kwh"] = round(h.get("car_ghost_kwh", 0.0) + got, 2)
        for plan, kw, part in cars:
            if not running(part):
                continue
            left = float((plan or {}).get("need_kwh") or 0)
            step = int((plan or {}).get("slot_min") or 60) / 60
            for t in sorted((plan or {}).get("hours", [])):
                if (h := slot(datetime.fromisoformat(t))) is not None:
                    h["car"] = True
                    h.setdefault("car_parts", []).append(part)  # which car: "Next car charge" is the first car's own (#274)
                    got = min(kw * step, left) if left > 0 else 0.0
                    left -= got
                    h["car_kwh"] = round(h.get("car_kwh", 0.0) + got, 2)
                    by = h.setdefault("car_by", {})  # each car's own share: one colour per car in the plan (#274)
                    by[part] = round(by.get(part, 0.0) + got, 2)
        # The engine's own forecast covers every planned hour: it fills what another forecast doesn't reach
        # (an AppDaemon forecast that only covers today).
        for row in res.get("house", []):
            if (h := slot(datetime.fromisoformat(row["t"]))) is not None:
                h.setdefault("house", row["kwh"])
        # The extra load (a heat pump with its own forecast - extraload.py) is in what the plan covers: shown in the
        # house's use, so the plan adds up. "extra" keeps it apart (the engine takes it back out - see Engine.run).
        for row in res.get("extra", []):
            if (h := slot(datetime.fromisoformat(row["t"]))) is not None and row["kwh"]:
                h["extra"] = row["kwh"]
                h["house"] = round(h.get("house", 0.0) + row["kwh"], 2)
        rows = sorted(hours.values(), key=lambda h: datetime.fromisoformat(h["t"]))  # in real time (the autumn's two 02:00)
        prices = [p for h in rows if "price" in h for p in (h.get("q") or [h["price"]])]  # the quarters set the scale
        hour_now = now.replace(minute=0, second=0, microsecond=0)
        cheapest = sorted((h for h in rows if "price" in h and datetime.fromisoformat(h["t"]) >= hour_now),
                          key=lambda h: h["price"])[:3]
        return {"now": now.isoformat(), "hours": rows,
                "price_min": min(prices) if prices else None, "price_max": max(prices) if prices else None,
                "cheapest": sorted(h["t"] for h in cheapest),
                # the one cheapest coming hour (the earliest when two cost the same) - not just the first of the three
                "cheapest_one": cheapest[0]["t"] if cheapest else None,
                # the cheapest within the next 12 hours: the washing machine needn't wait for tomorrow night (#319)
                "cheapest_soon": soon[0]["t"] if (soon := sorted((h for h in rows if "price" in h and hour_now <= datetime.fromisoformat(h["t"]) < hour_now + timedelta(hours=12)),
                                                              key=lambda h: h["price"])) else None}

    def _ready_hm(self, value: Any) -> Any:
        """A "ready at" sensor as the local "HH:MM" the page shows: evcc's plan time is a whole timestamp in UTC
        ("2026-11-24T06:30:00+00:00" - shown as "2026-" before). A helper's "07:30:00" or an unreadable value is left
        as it is (the page shows its first five characters)."""
        from .engine import ready_time

        if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}[T ]", value):
            return value
        hm = ready_time(value, datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC")))
        return f"{hm[0]:02d}:{hm[1]:02d}" if hm else None

    def ev(self) -> dict[str, Any] | None:
        r, st = self.roles(), self.ha.states
        if not (r["ev_power"] or r["ev_plug"]):
            return None

        def val(role: str) -> Any:
            return (st.get(r[role]) or {}).get("state") if r[role] else None

        from . import carlist, chargers

        car = carlist.car_in(self.settings, "car")
        guest = carlist.is_guest(car)
        if guest:  # a guest (#352): the charger's own ready time and "at most", as without a list of cars
            car = None
        # Without helpers of its own, the car's buttons are Energy Pilot's (its settings); with a list of cars, the
        # ready time and "at most" are the car's in the charger.
        return {"manual": val("ev_manual") == "on" if r["ev_manual"] else bool(self.settings.get("ev_now")),
                # a time set here wins over a sensor that can't be set (evcc's plan time): the user's own choice
                "ready": (car.get("ready") or "") if car else (self.settings.get("ev_ready_own") or self._ready_hm(val("ev_ready")))
                if r["ev_ready"] and not str(r["ev_ready"]).startswith("input_datetime.") else self._ready_hm(val("ev_ready")) if r["ev_ready"]
                else (self.settings.get("ev_ready") or ""),
                "cap": chargers.at_most(car) if car else _num(st.get(r["ev_cap"])) if r["ev_cap"] and str(r["ev_cap"]).startswith("input_number.")
                else (self.settings.get("ev_need_kwh") if r["ev_cap"] is None or self.settings.get("ev_need_kwh") is not None else _num(st.get(r["ev_cap"]))),
                "car": carlist.view(self.settings, "car"),
                "paused": bool(self.settings.get("ev_pause")),  # stopped by hand until unplugged (#241)
                "ready_day": self.settings.get("ev_ready_day") or "",  # a later day (#152): "2026-12-11"
                "cap_max": chargers.size_kwh(car) if chargers.size_kwh(car) else
                ((st.get(r["ev_cap"]) or {}).get("attributes") or {}).get("max") if r["ev_cap"] else None,
                "session_kwh": chargers.session(st, r["ev_session"], r["ev_plug"],
                                                (self.settings.get("plug_marks") or {}).get(r["ev_plug"] or "")),
                **self._ev_soc(), "charge": self._ev_charge(), "today": self._ev_today(),
                # the card's title without a car picked: the device the car's level comes from ("Polestar 4", #274)
                "name": carlist.GUEST_NAME if guest else self._device_name(r["ev_soc"]),
                **self._full_view("car", None),
                "entities": {k: r[k] for k in ("ev_manual", "ev_ready", "ev_cap", "ev_soc")}}

    def _full_view(self, part: str, conf: dict[str, Any] | None) -> dict[str, Any]:
        """"Full" (carfull.py) for the card: on or off, what the car usually takes to get full, full now."""
        from . import carfull

        out = {"full": carfull.wanted(self.settings, part, conf), "full_kwh": None, "full_n": 0, "full_now": False}
        eng = getattr(self, "engine", None)
        w = eng.full_watch() if eng is not None and hasattr(type(eng), "full_watch") else None
        if w is not None:
            out.update(w.view(part, carfull.key(self.settings, part, conf)))
        return out

    def _planned_runs(self) -> list[dict[str, Any]]:
        """What Home Assistant will start by itself (energy_pilot.planned_run, #228) - for the Now page."""
        from . import plannedrun

        return plannedrun.view(self.settings.get("planned_runs"), datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC")))

    def _carlist(self) -> list[dict[str, Any]]:
        """Every car with where it is (home / away / not known) and its colour - for the garage on the car card."""
        try:
            from . import carhome

            reg = getattr(getattr(self, "controller", None), "_ent_reg", None) or {}
            return carhome.view(self.settings, reg, self.ha.states, self.role("ev_soc"))
        except Exception:  # noqa: BLE001 - only a picture: never in the way of the page
            return []

    def cars(self) -> list[dict[str, Any]] | None:
        """The extra cars (charger 2, 3 …) the way the first car is shown: now, its level, its buttons and its plan -
        for the dashboard card and the companion's entities."""
        from . import chargers

        from .carlist import view

        conf = chargers.live(self.settings)
        if not conf:
            return None
        now = (self.flow() or {}).get("cars") or []
        plans = ((self.engine.result if self.engine else None) or {}).get("cars") or []
        out = []
        for i, c in enumerate(conf):
            n, p = (now[i] if i < len(now) else {}), (plans[i] if i < len(plans) else {})
            soc_known = bool(c.get("soc"))
            out.append({"n": i + 2, "name": c.get("name") or "", "plug": bool(n.get("plug")), "power": n.get("power"),
                        "session_kwh": n.get("session_kwh"), "soc": n.get("soc"), "soc_known": soc_known,
                        "target": chargers.target(c), "everyday": chargers.target({**c, "trip": False}), "trip": bool(c.get("trip")),
                        "car_kwh": chargers.car_kwh(c) if soc_known else None,
                        "manual": bool(c.get("now")), "ready": c.get("ready") or "", "cap": chargers.at_most(c),
                        "cap_max": chargers.size_kwh(c),
                        "mode": c.get("mode") or "cheapest",
                        "charger_kw": self.engine.extra_kw(c, f"car{i + 2}") if self.engine and hasattr(self.engine, "extra_kw")
                        else float(c.get("charger_kw") or 7.4),
                        "hours": p.get("hours") or [], "need_kwh": p.get("need_kwh"), "car": view(self.settings, f"car{i + 2}"),
                        # this charge and today's, like the first car's card (#274)
                        "charge": self._ev_charge(f"car{i + 2}"), "today": self._ev_today(f"car{i + 2}"),
                        **self._full_view(f"car{i + 2}", c)})
        return out

    def _device_name(self, entity: str | None) -> str:
        """The name of the device an entity belongs to (the owner's own name for it first), or ""."""
        ctl = getattr(self, "controller", None)
        reg = (getattr(ctl, "_ent_reg", None) or {}).get(entity or "") or {}
        d = (getattr(ctl, "_devices", None) or {}).get(reg.get("device_id") or "") or {}
        return str(d.get("name_by_user") or d.get("name") or "")

    def _ev_charge(self, part: str = "car") -> dict[str, Any] | None:
        """This charge so far (while plugged in): kWh, what it cost, and how much of it the sun gave."""
        g = getattr(self.engine, "ghosts", None) if self.engine else None
        own = (g.part(part).get("own") if g else None) or {}
        if not own.get("kwh"):
            return None
        return {"kwh": round(own["kwh"], 2), "cost": round(own.get("cost", 0.0), 2),
                "sun": round(min(1.0, own.get("sun_kwh", 0.0) / own["kwh"]), 2)}

    def _ev_today(self, part: str = "car") -> dict[str, Any] | None:
        """What the car charged today (all its charges): kWh, cost, the sun's share."""
        g = getattr(self.engine, "ghosts", None) if self.engine else None
        if not g:
            return None
        try:
            return g.today(part, datetime.now(self.engine.tz))
        except Exception:  # noqa: BLE001
            return None

    def _car_kw(self) -> float | None:
        """The power the car charges with, for its charging loss (evsoc.loss)."""
        from . import evsoc

        size = getattr(self.engine, "car_size", None)
        seen = size.charge_kw() if size is not None and hasattr(size, "charge_kw") else None
        return evsoc.charger_kw(self.settings, seen) if seen or self.settings.get("charger_kw") else None

    def _ev_soc(self) -> dict[str, Any]:
        """The car's own level and the target it charges to (see evsoc.py)."""
        from . import evsoc

        from . import carlist, chargers

        car = carlist.car_in(self.settings, "car")
        if car is not None:  # more cars than chargers: the level, size, target and trip of the car in it
            e = car.get("soc") or None
            st = {**self.settings, "ev_trip": car.get("trip"), "ev_target": car.get("target")}
            size = (chargers.car_kwh(car), "set" if car.get("car_kwh") else "guess")
        else:
            e = self.role("ev_soc")
            st = self.settings
            size = self.engine.car_size.kwh(self.settings) if self.engine and hasattr(self.engine, "car_size") else (evsoc.DEFAULT_KWH, "guess")
            if size[1] in ("guess", "peers") and (c := evsoc.charger_kwh(self.ha.states)):
                size = (c, "charger")  # what the charger (evcc) knows of the car, until it is learned or set
        soc = raw = evsoc.num(self.ha.states.get(e)) if e else None
        if e:  # a level that stands still while it charges: the charged kWh added on (#128)
            r = self.roles()
            kwh = chargers.session(self.ha.states, r["ev_session"], r["ev_plug"], (self.settings.get("plug_marks") or {}).get(r["ev_plug"] or ""))
            carry = self.__dict__.setdefault("_soc_carry", evsoc.SocCarry())
            plug = chargers.is_plugged(plug_v) if (plug_v := chargers.plug_value(self.ha.states.get(r["ev_plug"] or ""))) is not None else None
            if soc is not None:
                soc = carry.soc(e, soc, kwh, size[0], self._car_kw())
            # a car asleep gives no level: the last one it gave, and what was charged since (#466)
            kept = getattr(getattr(self.engine, "learning", None), "state", None)
            if isinstance(kept, dict):
                soc = evsoc.last_known(kept.setdefault("soc_last", {}), e, raw, soc, kwh, size[0], plug, __import__("time").time(), self._car_kw())
        return {"soc": soc, "soc_raw": raw, "soc_known": e is not None, "target": evsoc.target(st), "trip": bool(st.get("ev_trip")),
                "sun_target": evsoc.sun_target(st), "sun_target_set": bool(self.settings.get("ev_sun_target")),
                "has_sun": bool(self.role("pv_power")),
                "everyday": evsoc.target({**st, "ev_trip": False}), "car_kwh": size[0], "car_kwh_from": size[1],
                "charge_kw_seen": self.engine.car_size.charge_kw() if self.engine and hasattr(self.engine, "car_size") else None}

    def snapshot(self, lang: str = "da") -> dict[str, Any]:
        from .engine import shown_action

        price_e = self.role("price")
        price = self.ha.states.get(price_e) if price_e else None
        if price is None and self.engine and self.engine.own_prices:
            now = datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC"))
            cur = [p for p in self.engine.own_prices if datetime.fromisoformat(p["start"]) <= now < datetime.fromisoformat(p["end"])]
            if cur:
                price = {"state": cur[0]["price"], "attributes": {"unit_of_measurement": "kr/kWh"}}
        solar = {k: (sum(v for e in self.role_all(k) if (v := _num(self.ha.states.get(e))) is not None) if self.role_all(k) else None)
                 for k in ("solar_today", "solar_tomorrow")}
        house_e = self.role("house_forecast")
        return {
            "flow": (fl := self.flow()), "decision": self.decision(lang), "plan": (pl := self.plan()), "ev": self.ev(), "cars": self.cars(),
            "carlist": self._carlist(),
            "planned_runs": self._planned_runs(),
            "runtime": self.runtime(pl, fl),
            "price": {"now": self._iog_now(self._hourly_now() if self.settings.get("price_hourly") and self._hourly_now() is not None
                                           else _num(price) if _num(price) is not None and not self.bare_spot() else self._price_now_from_rates(), fl),
                      "unit": ((price or {}).get("attributes") or {}).get("unit_of_measurement")},
            # Home today: the engine's own (what the plan uses); another system's forecast is shown beside it.
            "solar": solar,
            "house_today": (self.engine.house_today() if self.engine else None)
            or (_num(self.ha.states.get(house_e)) if house_e else None),
            "house_other": _num(self.ha.states.get(house_e)) if house_e and self.engine and self.engine.house_today() else None,
            "house_other_appdaemon": bool(house_e and "appdaemon" in house_e),
            "settings": self.settings,
            "battery_eff": self._battery_eff(),
            # the slot under way: its price, action and worth (the "why" on the front page)
            "why_now": (lambda s0: {"price": s0.get("price"), "action": shown_action(s0, self.sell_sun()), "worth": s0.get("worth")} if s0 else None)(
                (((getattr(self.engine, "result", None) or {}).get("battery") or {}).get("steps") or [None])[0]) if self.engine else None,
            # the wear the plan counts per kWh in or out: the "why" of a slot weighs with it
            "battery_wear": ((getattr(self.engine, "result", None) or {}).get("battery") or {}).get("wear") if self.engine else None,
            "sun_store": self.sun_store(fl, pl),
            "sell_sun": {"on": self.sell_sun(), "can": bool(getattr(self, "controller", None) and self.controller.can_block_sun())},
            "scene": self._scene(),
            "ghosts": self.engine.ghosts.view() if self.engine and getattr(self.engine, "ghosts", None) else {},
            # the sun held back and what it could give, from the light sensor (sunpot.py, #221) - None otherwise
            "sun_potential": self.engine.sun_pot.shown(__import__("time").time()) if self.engine and getattr(self.engine, "sun_pot", None) else None,
        }

    def _scene(self) -> dict[str, Any] | None:
        """The weather, the time of day, the season and the holiday for the flow card (off in the settings: None)."""
        if self.settings.get("scene_fx") is False:
            return None
        from . import scene

        try:
            return scene.build(self.ha.states, self.ha.config, datetime.now(ZoneInfo(self.ha.config.get("time_zone") or "UTC")))
        except Exception:  # noqa: BLE001 - decoration never breaks the page
            return None
