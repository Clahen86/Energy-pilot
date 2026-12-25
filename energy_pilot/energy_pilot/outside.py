"""Something else is steering a battery Energy Pilot controls: an automation, the inverter's own schedule, the
supplier's app. Energy Pilot keeps control - it stepped aside into shadow before, and a wrong sign cost a night's
charge (#215) - and tells exactly what it saw (which setting changed to what, or when the battery charged or sold on
its own), in the app and as a message, so the owner can find what does it.

Two signs, both only while Energy Pilot controls the battery and nothing of its own explains them:
- the battery's own settings that Energy Pilot writes are changed by something else 3 times within 24 hours;
- the battery does what neither Energy Pilot's plan nor its own self-use would: it charges from the grid (more than
  1 kW in while the house buys more than 1 kW) or sells (more than 1 kW out while more than 1 kW goes to the grid)
  for 10 minutes while the plan holds it or runs it as normal - and its level moves the same way.

The warning ends by itself 48 hours after the last sign. "Got it" hides it for 7 days.
"""

from __future__ import annotations

from typing import Any

CHANGES = 3  # settings changed by something else this many times …
CHANGES_S = 24 * 3600  # … within a day
SIDE_W = 1000.0  # charging from (or selling to) the grid: both the battery and the grid above 1 kW …
SIDE_S = 600  # … for 10 minutes
CLEAR_S = 48 * 3600  # it ends by itself this long after the last sign
IGNORE_S = 7 * 24 * 3600  # control taken back: signs ignored this long


class Watch:
    """The signs as they come, in memory (a restart starts counting afresh; what was found is kept in the settings)."""

    def __init__(self) -> None:
        self.changes: dict[str, list[float]] = {}
        self.runs: dict[str, dict[str, Any]] = {}

    def changed(self, part: str, now: float) -> bool:
        """A setting of this battery was changed by something else. True from the CHANGES-th time within a day."""
        seen = [t for t in self.changes.get(part, []) if now - t < CHANGES_S] + [now]
        self.changes[part] = seen
        return len(seen) >= CHANGES

    def acts(self, part: str, intent: str | None, power_w: float | None, grid_w: float | None, sun_w: float | None,
             soc: float | None, now: float) -> bool:
        """The battery charges from the grid or sells to it on its own, for SIDE_S, while the plan holds it or runs it
        as normal, and its level follows. power_w: + = charging; grid_w: + = buying."""
        kind = _kind(power_w, grid_w, sun_w) if intent in ("hold", "normal") and soc is not None else None
        run = self.runs.get(part)
        if kind is None:
            self.runs.pop(part, None)
            return False
        if run is None or run["kind"] != kind:
            self.runs[part] = {"kind": kind, "since": now, "soc": soc}
            return False
        moved = soc - run["soc"]
        return now - run["since"] >= SIDE_S and (moved > 0 if kind == "charge" else moved < 0)

    def forget(self, part: str) -> None:
        self.runs.pop(part, None)
        self.changes.pop(part, None)


def _kind(power_w: float | None, grid_w: float | None, sun_w: float | None) -> str | None:
    if power_w is None or grid_w is None:
        return None
    # (more charging than the sun gives: the grid fills it - not a hybrid storing the sun its AC side can't pass on)
    if power_w > SIDE_W and grid_w > SIDE_W and power_w > float(sun_w or 0.0):
        return "charge"
    if power_w < -SIDE_W and grid_w < -SIDE_W:
        return "sell"
    return None


def active(settings: dict[str, Any], part: str) -> dict[str, Any] | None:
    """What was found for this battery (since, last, why) while it stands - None when nothing is."""
    d = (settings.get("outside_control") or {}).get(part)
    return d if isinstance(d, dict) else None


def ignored(settings: dict[str, Any], part: str, now: float) -> bool:
    """Control was taken back: signs aren't listened to for IGNORE_S."""
    try:
        return now < float((settings.get("outside_ok") or {}).get(part) or 0)
    except (TypeError, ValueError):
        return False


def over(d: dict[str, Any], now: float) -> bool:
    """CLEAR_S have gone without a sign: Energy Pilot controls it again."""
    try:
        return now - float(d.get("last") or 0) > CLEAR_S
    except (TypeError, ValueError):
        return True


WHY = {
    "da": ("{e} blev sat til {now} kl. {t} (Energipilot skrev {set})", "batteriet ladede {kw} kW fra nettet {a}–{b}", "batteriet solgte {kw} kW til nettet {a}–{b}", "uden at planen bad om det", "det gjorde noget andet, end Energipilot bad om"),
    "en": ("{e} was set to {now} at {t} (Energy Pilot wrote {set})", "the battery charged {kw} kW from the grid {a}–{b}", "the battery sold {kw} kW to the grid {a}–{b}", "without the plan asking for it", "it did something other than Energy Pilot asked"),
    "de": ("{e} wurde um {t} auf {now} gesetzt (Energy Pilot schrieb {set})", "die Batterie lud {a}–{b} mit {kw} kW aus dem Netz", "die Batterie speiste {a}–{b} {kw} kW ins Netz", "ohne dass der Plan es wollte", "sie tat etwas anderes, als Energy Pilot wollte"),
    "fr": ("{e} a été mis sur {now} à {t} (Energy Pilot avait écrit {set})", "la batterie a chargé {kw} kW depuis le réseau de {a} à {b}", "la batterie a vendu {kw} kW au réseau de {a} à {b}", "sans que le plan le demande", "elle a fait autre chose que ce qu'Energy Pilot demandait"),
    "nl": ("{e} werd om {t} op {now} gezet (Energy Pilot schreef {set})", "de batterij laadde {a}–{b} {kw} kW uit het net", "de batterij leverde {a}–{b} {kw} kW aan het net", "zonder dat het plan erom vroeg", "ze deed iets anders dan Energy Pilot vroeg"),
    "sv": ("{e} sattes till {now} kl. {t} (Energy Pilot skrev {set})", "batteriet laddade {kw} kW från nätet {a}–{b}", "batteriet sålde {kw} kW till nätet {a}–{b}", "utan att planen bad om det", "det gjorde något annat än Energy Pilot bad om"),
    "nb": ("{e} ble satt til {now} kl. {t} (Energipilot skrev {set})", "batteriet ladet {kw} kW fra nettet {a}–{b}", "batteriet solgte {kw} kW til nettet {a}–{b}", "uten at planen ba om det", "det gjorde noe annet enn Energipilot ba om"),
    "it": ("{e} è stato impostato su {now} alle {t} (Energy Pilot aveva scritto {set})", "la batteria ha caricato {kw} kW dalla rete dalle {a} alle {b}", "la batteria ha venduto {kw} kW alla rete dalle {a} alle {b}", "senza che il piano lo chiedesse", "ha fatto qualcosa di diverso da quanto chiesto da Energy Pilot"),
    "pl": ("{e} ustawiono na {now} o {t} (Energy Pilot zapisał {set})", "magazyn ładował się z sieci mocą {kw} kW w godz. {a}–{b}", "magazyn oddawał do sieci {kw} kW w godz. {a}–{b}", "choć plan tego nie zlecał", "zrobił coś innego, niż chciał Energy Pilot"),
}


def describe(d: dict[str, Any] | None, lang: str, tz: Any, names: dict[str, str] | None = None) -> str:
    """What was seen, in words: which setting changed to what (and what Energy Pilot wrote), or when the battery
    charged or sold on its own."""
    from datetime import datetime

    w = WHY.get(lang) or WHY["en"]
    hm = lambda t: datetime.fromtimestamp(float(t), tz).strftime("%H:%M")  # noqa: E731
    d = d or {}
    try:
        if d.get("why") == "behaviour" and isinstance(d.get("act"), dict):
            a = d["act"]
            text = (w[1] if a.get("kind") == "charge" else w[2]).format(kw=f"{abs(float(a.get('kw') or 0)):.1f}", a=hm(a["a"]), b=hm(a["b"]))
            return f"{text} {w[3]}"
        what = [x for x in d.get("what") or [] if isinstance(x, dict) and x.get("e")]
        if what:
            x = what[0]
            e = (names or {}).get(x["e"]) or x["e"]
            return w[0].format(e=e, now=x.get("now"), set=x.get("set"), t=hm(d.get("last") or d.get("since") or 0))
    except (KeyError, TypeError, ValueError, OSError):
        pass
    return w[4]  # an older note, without what was seen
