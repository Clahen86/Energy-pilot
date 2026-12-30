"""Messages only when something needs the owner - never "all is well". To the phones the owner picked (Settings ->
Messages; none by default), and the serious ones (the battery not handed back, no prices while controlling, the battery
doing the opposite) also as a Home Assistant notification. Each at most once per event, never more than every 6 hours."""
from __future__ import annotations

from datetime import datetime
import logging
import time
from typing import Any

_LOGGER = logging.getLogger(__name__)
AGAIN_S = 6 * 3600

TEXT = {
    "da": {"car_on": "{name} lader stadig, selvom Energipilot har sendt stop to gange. Stop opladningen i laderens egen app, og se efter en tidsplan eller en anden app, der starter den.", "car_word": "Bilen", "outside": "Noget andet ændrede batteri {name}: {why}. Energipilot styrer videre – se efter en automatisering, Predbat eller inverterens egen tidsplan.", "car": "Bilen bliver ikke klar til {t} – der mangler {k} kWh. Sæt den til at lade nu, eller ryk tiden.",
           "back": "Batteriet blev ikke givet tilbage til normal – Energipilot prøver igen. Tjek inverteren, hvis det fortsætter.",
           "prices": "Energipilot har ingen priser – batteriet kører normalt, til de er tilbage.",
           "opposite": "Batteriet gjorde det modsatte af det, det fik besked på – det kører normalt den næste time."},
    "en": {"car_on": "{name} is still charging although Energy Pilot sent stop twice. Stop it in the charger's own app, and look for a schedule or another app that starts it.", "car_word": "The car", "outside": "Something else changed battery {name}: {why}. Energy Pilot keeps control – look for an automation, Predbat or the inverter's own schedule.", "car": "The car won't be ready by {t} – {k} kWh short. Charge now, or move the time.",
           "back": "The battery wasn't handed back to normal – Energy Pilot keeps trying. Check the inverter if this goes on.",
           "prices": "Energy Pilot has no prices – the battery runs as normal until they're back.",
           "opposite": "The battery did the opposite of what it was told – it runs as normal for the next hour."},
    "de": {"car_on": "{name} lädt weiter, obwohl Energy Pilot zweimal Stopp gesendet hat. Stoppe das Laden in der App des Ladegeräts und such nach einem Zeitplan oder einer anderen App, die es startet.", "car_word": "Das Auto", "outside": "Etwas anderes hat Batterie {name} verändert: {why}. Energy Pilot steuert weiter – such nach einer Automation, Predbat oder dem eigenen Zeitplan des Wechselrichters.", "car": "Das Auto wird bis {t} nicht fertig – es fehlen {k} kWh. Jetzt laden oder die Zeit verschieben.",
           "back": "Die Batterie wurde nicht auf normal zurückgegeben – Energy Pilot versucht es weiter. Prüfe den Wechselrichter, wenn es so bleibt.",
           "prices": "Energy Pilot hat keine Preise – die Batterie läuft normal, bis sie wieder da sind.",
           "opposite": "Die Batterie tat das Gegenteil des Befehls – sie läuft die nächste Stunde normal."},
    "fr": {"car_on": "{name} charge toujours alors qu'Energy Pilot a envoyé stop deux fois. Arrête la charge dans l'app de la borne, et cherche un programme ou une autre app qui la démarre.", "car_word": "La voiture", "outside": "Quelque chose d'autre a modifié la batterie {name} : {why}. Energy Pilot garde la main – cherche une automatisation, Predbat ou le programme de l'onduleur.", "car": "La voiture ne sera pas prête pour {t} – il manque {k} kWh. Charge maintenant ou décale l'heure.",
           "back": "La batterie n'a pas été remise en normal – Energy Pilot réessaie. Vérifie l'onduleur si cela continue.",
           "prices": "Energy Pilot n'a pas de prix – la batterie fonctionne normalement jusqu'à leur retour.",
           "opposite": "La batterie a fait l'inverse de l'ordre – elle fonctionne normalement pendant l'heure qui vient."},
    "nl": {"car_on": "{name} laadt nog, hoewel Energy Pilot twee keer stop stuurde. Stop het laden in de eigen app van de laadpaal en zoek naar een schema of een andere app die hem start.", "car_word": "De auto", "outside": "Iets anders veranderde batterij {name}: {why}. Energy Pilot blijft sturen – zoek naar een automatisering, Predbat of het eigen schema van de omvormer.", "car": "De auto is om {t} niet klaar – er ontbreekt {k} kWh. Laad nu of verschuif de tijd.",
           "back": "De batterij is niet teruggezet naar normaal – Energy Pilot blijft het proberen. Controleer de omvormer als het zo blijft.",
           "prices": "Energy Pilot heeft geen prijzen – de batterij draait normaal tot ze terug zijn.",
           "opposite": "De batterij deed het tegenovergestelde van de opdracht – ze draait het komende uur normaal."},
    "sv": {"car_on": "{name} laddar fortfarande, fast Energy Pilot har skickat stopp två gånger. Stoppa laddningen i laddarens egen app och leta efter ett schema eller en annan app som startar den.", "car_word": "Bilen", "outside": "Något annat ändrade batteri {name}: {why}. Energy Pilot fortsätter styra – leta efter en automation, Predbat eller växelriktarens eget schema.", "car": "Bilen blir inte klar till {t} – det saknas {k} kWh. Ladda nu eller flytta tiden.",
           "back": "Batteriet lämnades inte tillbaka till normalt – Energy Pilot försöker igen. Kontrollera växelriktaren om det fortsätter.",
           "prices": "Energy Pilot har inga priser – batteriet går normalt tills de är tillbaka.",
           "opposite": "Batteriet gjorde motsatsen till ordern – det går normalt nästa timme."},
    "nb": {"car_on": "{name} lader fortsatt, selv om Energipilot har sendt stopp to ganger. Stopp ladingen i laderens egen app, og se etter en tidsplan eller en annen app som starter den.", "car_word": "Bilen", "outside": "Noe annet endret batteri {name}: {why}. Energipilot styrer videre – se etter en automasjon, Predbat eller vekselretterens egen tidsplan.", "car": "Bilen blir ikke klar til {t} – det mangler {k} kWh. Lad nå, eller flytt tiden.",
           "back": "Batteriet ble ikke gitt tilbake til normalt – Energipilot prøver igjen. Sjekk vekselretteren hvis det fortsetter.",
           "prices": "Energipilot har ingen priser – batteriet går normalt til de er tilbake.",
           "opposite": "Batteriet gjorde det motsatte av ordren – det går normalt den neste timen."},
    "it": {"car_on": "{name} sta ancora caricando anche se Energy Pilot ha inviato stop due volte. Ferma la ricarica nell'app del caricatore e cerca un programma o un'altra app che la avvia.", "car_word": "L'auto", "outside": "Qualcos'altro ha modificato la batteria {name}: {why}. Energy Pilot mantiene il controllo – cerca un'automazione, Predbat o il programma dell'inverter.", "car": "L'auto non sarà pronta per le {t} – mancano {k} kWh. Ricarica ora o sposta l'orario.",
           "back": "La batteria non è stata rimessa in normale – Energy Pilot riprova. Controlla l'inverter se continua.",
           "prices": "Energy Pilot non ha prezzi – la batteria funziona normalmente finché non tornano.",
           "opposite": "La batteria ha fatto il contrario dell'ordine – funziona normalmente per la prossima ora."},
    "pl": {"car_on": "{name} nadal się ładuje, choć Energy Pilot dwa razy wysłał stop. Zatrzymaj ładowanie w aplikacji ładowarki i sprawdź, czy nie uruchamia go harmonogram albo inna aplikacja.", "car_word": "Samochód", "outside": "Coś innego zmieniło magazyn {name}: {why}. Energy Pilot steruje dalej – poszukaj automatyzacji, Predbata lub harmonogramu falownika.", "car": "Samochód nie będzie gotowy na {t} – brakuje {k} kWh. Naładuj teraz albo przesuń godzinę.", "back": "Magazyn nie wrócił do normalnej pracy – Energy Pilot wciąż próbuje. Jeśli to potrwa, sprawdź falownik.", "prices": "Energy Pilot nie ma cen – magazyn działa normalnie, dopóki nie wrócą.", "opposite": "Magazyn zrobił odwrotnie, niż mu kazano – przez następną godzinę działa normalnie."},
}
SERIOUS = {"back", "prices", "opposite", "outside", "car_on"}  # also in Home Assistant's notifications


def phones(services: set[str] | None) -> list[str]:
    """The phones Home Assistant can send to (its mobile app's notify services)."""
    return sorted(s.split(".", 1)[1] for s in (services or set()) if s.startswith("notify.mobile_app_"))


class Alerts:
    def __init__(self, ov: Any) -> None:
        self.ov = ov
        self.sent: dict[str, float] = {}
        self.since: dict[str, float] = {}

    def lang(self) -> str:
        code = str(self.ov.settings.get("language") or self.ov.ha.config.get("language") or "en")[:2].lower()
        code = "nb" if code in ("no", "nn") else code
        return code if code in TEXT else "en"

    def found(self, now: datetime) -> list[tuple[str, str, dict[str, Any]]]:
        """(key, kind, values) for what needs the owner now."""
        out: list[tuple[str, str, dict[str, Any]]] = []
        ctl = getattr(self.ov, "controller", None)
        eng = getattr(self.ov, "engine", None)
        t = time.time()
        # the battery wasn't handed back for 15 minutes
        for part, d in (self.ov.settings.get("hand_back_due") or {}).items():
            if isinstance(d, dict) and t - float(d.get("since") or t) > 900:
                out.append((f"back:{part}:{int(float(d.get('since') or 0))}", "back", {}))
        controlling = bool(ctl and any(ctl.mode(p) == "control" and not ctl.blocked(p) for p in ctl.parts() if ctl.is_battery(p)))
        # no prices for two hours while controlling
        if controlling and (getattr(self.ov, "price_info", None) or {}).get("none"):
            first = self.since.setdefault("prices", t)
            if t - first > 7200:
                out.append((f"prices:{int(first)}", "prices", {}))
        else:
            self.since.pop("prices", None)
        # the battery did the opposite and runs as normal for an hour (control.guard)
        until = (getattr(ctl, "safe_until", None) or {}).get("battery", 0) if ctl else 0
        if until > t:
            out.append((f"opposite:{int(until)}", "opposite", {}))
        # something else changed a battery Energy Pilot controls (outside.py, #215): told, with what was seen
        if ctl:
            from . import outside as _out

            for part in [p for p in ctl.parts() if ctl.is_battery(p)]:
                d = _out.active(self.ov.settings, part)
                if d and ctl.mode(part) == "control" and not _out.ignored(self.ov.settings, part, t):
                    why = ctl.outside_why(d, self.lang()) or "?"
                    out.append((f"outside:{part}:{int(float(d.get('since') or 0))}", "outside", {"name": ctl._bat_name(part), "why": why}))
        # a charger told to stop twice that goes on charging (#447)
        if ctl and hasattr(ctl, "car_still_on"):
            from . import chargers as _ch

            names = {p: c.get("name") or "" for p, c in zip(ctl.car_parts(), _ch.extras(self.ov.settings))}
            for part, s in ctl.car_still_on().items():
                name = names.get(part) or TEXT[self.lang()].get("car_word", "")
                out.append((f"car_on:{part}:{int(s.get('since') or 0)}", "car_on", {"name": name}))
        # the car won't be ready - only when Energy Pilot charges it
        car = ((eng.result if eng else None) or {}).get("car") or {}
        if ctl and ctl.mode("car") == "control" and (self.ov.flow() or {}).get("plug") and (car.get("short_kwh") or 0) >= 1:
            try:
                ready = datetime.fromisoformat(car["ready"]).astimezone(now.tzinfo)
                if 0 < (ready - now).total_seconds() < 12 * 3600:
                    out.append((f"car:{ready.date()}:{ready.strftime('%H%M')}", "car", {"t": ready.strftime("%H:%M"), "k": f"{car['short_kwh']:.0f}"}))
            except (KeyError, TypeError, ValueError):
                pass
        elif ctl and ctl.mode("car") == "control" and (f := self.ov.flow() or {}).get("plug") and car.get("ready"):
            # The plan counts on the charger's full power; a car that takes less (the charger's own load balancing, #241)
            # would only show short at the end. Charging slower than planned for 10 minutes: what the planned slots
            # still give at the speed it really charges - told now, not 10 minutes before it leaves.
            try:
                short = self._slow_short(eng, car, f, now)
            except Exception:  # noqa: BLE001 - only a warning
                short = None
            if short is not None and short >= 1:
                first = self.since.setdefault("carslow", t)
                if t - first >= 600:
                    ready = datetime.fromisoformat(car["ready"]).astimezone(now.tzinfo)
                    out.append((f"car:{ready.date()}:{ready.strftime('%H%M')}", "car", {"t": ready.strftime("%H:%M"), "k": f"{short:.0f}"}))
            else:
                self.since.pop("carslow", None)
        return out

    @staticmethod
    def _slow_short(eng: Any, car: dict[str, Any], f: dict[str, Any], now: datetime) -> float | None:
        """kWh short at leaving when the car keeps charging at the speed it does now - None when it charges as planned."""
        from datetime import timedelta

        from .engine import car_kw

        kw, w = float(car_kw(eng)), float(f.get("ev") or 0.0)
        if kw <= 0 or w < 500 or w >= kw * 850:
            return None
        ready = datetime.fromisoformat(car["ready"]).astimezone(now.tzinfo)
        if not 0 < (ready - now).total_seconds() < 12 * 3600:
            return None
        slot = timedelta(minutes=int(car.get("slot_min") or 60))
        hours = sum(max(0.0, (min(s + slot, ready) - max(s, now)).total_seconds() / 3600)
                    for s in (datetime.fromisoformat(x).astimezone(now.tzinfo) for x in car.get("hours") or []))
        need = float(car.get("need_kwh") or 0.0)
        return round(need - hours * w / 1000, 1) if need > 0 else None

    async def tick(self, now: datetime) -> None:
        targets = [p for p in (self.ov.settings.get("alerts_to") or []) if isinstance(p, str)]
        ctl = getattr(self.ov, "controller", None)
        services = getattr(ctl, "services", None) or set()
        targets = [p for p in targets if f"notify.{p}" in services]
        lang = self.lang()
        for key, kind, values in self.found(now):
            base = key.split(":", 1)[0]
            if key in self.sent or time.time() - self.sent.get(f"kind:{base}", 0) < AGAIN_S:
                continue
            if kind not in SERIOUS and not targets:
                continue  # only for the phones: none picked (or none there now) - kept until there is one
            text = TEXT[lang][kind].format(**values)
            got = False
            if kind in SERIOUS:
                got |= await self._send("persistent_notification", "create",
                                        {"notification_id": f"energy_pilot_{base}", "title": "Energy Pilot", "message": text})
            for p in targets:  # each phone on its own: one that fails doesn't keep the others from it
                got |= await self._send("notify", p, {"title": "Energy Pilot", "message": text})
            if got:
                self.sent[key] = self.sent[f"kind:{base}"] = time.time()  # (none delivered: tried again next minute)
        if len(self.sent) > 200:
            self.sent = {k: v for k, v in self.sent.items() if time.time() - v < 2 * 86400}

    async def _send(self, domain: str, service: str, data: dict[str, Any]) -> bool:
        try:
            await self.ov.ha.call_service(domain, service, data)
            return True
        except Exception:  # noqa: BLE001 - a message never stops a round
            _LOGGER.info("Could not send a message (%s.%s)", domain, service, exc_info=True)
            return False
