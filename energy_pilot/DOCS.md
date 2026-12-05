# Energy Pilot

Runs your energy system (battery, solar, EV charging) as an app. It always starts in **shadow**: it plans and shows
what it would do, but controls nothing. Each part can be set to *Shadow*, *Control* or *Off* in the panel, and
**Everything to shadow** stops all control with one tap.

Open **Energy Pilot** in the sidebar to set it up. The panel follows your Home Assistant language
(English, Danish, German, French, Dutch, Swedish, Norwegian, Italian).

More: https://github.com/Clahen86/Energy-pilot

## What you see

Every card has a small ⓘ: tap it for what the card shows, where its numbers come from and what they do to the plan. The same, card by card:

**Energy flow**
- *What it is:* Where the power goes right now: sun, grid, battery, house and car. The lines move the way the power flows.
- *Where it comes from:* Measured – the sensors chosen under Settings → What you have, updated every few seconds.
- *What it does:* Nothing by itself – it shows the plan at work.

**What it does now**
- *What it is:* What the battery is doing right now and why, in plain words.
- *Where it comes from:* The plan for this hour, made from the prices, the sun forecast and your house's usual use.
- *What it does:* This is the plan in action. "Why (technical)" shows the numbers behind it.

**Today in numbers**
- *What it is:* The price now, the sun today, the battery level and the house's use today.
- *Where it comes from:* Price: your price integration. Sun: the solar forecast. Battery: measured, with the plan's target. House: measured so far today ("expected" is the forecast).
- *What it does:* The plan uses them all: the price says when to charge, the sun how much room to leave, the house how much is needed.

**Savings**
- *What it is:* What the battery (and the sun) saved you: today, this month, this year and in total.
- *Where it comes from:* Measured – what you really bought and sold, against the same house and sun without a battery. "Energy Pilot's share" is against the same battery without Energy Pilot: worked out, not measured, so it's shown as a range. "In the battery" is the power stored now and what it cost.
- *What it does:* Nothing – it's the score. The cost of the power in the battery keeps it from being sold or used for less than it cost.

**Cheapest hours**
- *What it is:* The cheapest hours ahead, with their price.
- *Where it comes from:* Your price integration (tomorrow's prices usually come in the afternoon). Hours not known yet are estimated and marked.
- *What it does:* These are the hours the plan prefers for charging from the grid and for the car.

**The car**
- *What it is:* Whether the car is plugged in, what it has charged and when it charges next.
- *Where it comes from:* Your charger's sensors, and the car's own battery level if you picked it.
- *What it does:* The plan puts the charging in the cheapest hours (or the sun) before "Ready by". "Charge now" skips the plan.

**More cars**
- *What it is:* Each extra charger and its car.
- *Where it comes from:* That charger's own sensors.
- *What it does:* Each car is planned like the first one, all of them within your main fuse.

**The battery lasts until**
- *What it is:* How long the battery can cover the house from now.
- *Where it comes from:* The battery level now and the house's expected use hour by hour.
- *What it does:* Nothing – it's a forecast. The plan may still keep power for dearer hours.

**Things to check**
- *What it is:* Anything that needs you: a sensor that looks wrong, a setting that doesn't fit, an update.
- *Where it comes from:* Energy Pilot checks your setup and the measurements by itself every few minutes.
- *What it does:* A problem here can make the plan worse. Many have a one-tap fix.

**What if?**
- *What it is:* What a bigger battery, more panels or no battery would have saved or cost a month.
- *Where it comes from:* The planner run again on your own last days – the same house, prices and sun.
- *What it does:* Nothing – it only helps you decide on an upgrade.

**Electricity deals**
- *What it is:* Which deal would have been cheapest for the way you really use power.
- *Where it comes from:* Your own use hour by hour, priced with each deal's published prices.
- *What it does:* Nothing – your price still comes from your price integration. It only compares.

**Generator**
- *What it is:* Whether the generator runs or rests, and why.
- *Where it comes from:* Your battery level and the off-grid settings.
- *What it does:* It starts the generator when the battery runs low and stops it when it's full enough.

**Ask Energy Pilot**
- *What it is:* Ask in your own words, like "why isn't the battery charging?"
- *Where it comes from:* The AI set up in Home Assistant, given Energy Pilot's plan and numbers.
- *What it does:* Nothing – it only explains.

**The plan**
- *What it is:* The plan hour by hour: the price (bars), sun and house, and the battery level it aims for (line). The strip below shows what the battery really did today. "Detailed plan" is the same as a table.
- *Where it comes from:* Prices from your price integration, the solar forecast, and the house's use learned from its history. Made again every 15 minutes.
- *What it does:* This is what Energy Pilot does. When reality differs (a cloud, guests), the next plan adjusts.

**What it learned**
- *What it is:* How well yesterday's forecasts hit, and what Energy Pilot has learned from it.
- *Where it comes from:* Every night it compares yesterday's forecasts with what really happened.
- *What it does:* The corrections (the sun on cloudy and clear days, the margin on the house) go into every new plan.

## Your own inverter with scripts

No profile for your inverter? Energy Pilot can run your own Home Assistant scripts instead. Make one script for each
step, then pick them under **Settings → House battery → Inverter control → Chosen by you (any brand)** (**+ Add step** under each step).

| Step | What your script must make the inverter do |
|---|---|
| **Normal** | Run on its own again (self-use): the battery covers the house and takes the sun. |
| **Hold** | Keep the power in the battery: don't discharge (the sun may still charge it). |
| **Charge** | Charge from the grid up to `target` % at about `power_w` W. |
| **Sell** (optional) | Discharge to the grid down to `target` % at about `power_w` W. Only used if you allow selling. |

Each script gets these variables, used as `{{ target }}` and so on:

| Variable | Meaning |
|---|---|
| `target` | The level the battery should reach (%) |
| `soc` | The battery's level now (%) |
| `min_soc` | Your minimum (%) |
| `power_w` / `power_kw` | The power the plan wants to charge or sell with |
| `export_w` | How much may be sold |

Example (the entity names are made up - use your inverter's own):

```yaml
inverter_normal:
  alias: Inverter normal
  sequence:
    - action: select.select_option
      target: { entity_id: select.my_inverter_work_mode }
      data: { option: "Self Use" }
    - action: number.set_value
      target: { entity_id: number.my_inverter_discharge_power }
      data: { value: 5000 }

inverter_hold:
  alias: Inverter hold
  sequence:
    - action: select.select_option
      target: { entity_id: select.my_inverter_work_mode }
      data: { option: "Self Use" }
    - action: number.set_value
      target: { entity_id: number.my_inverter_discharge_power }
      data: { value: 0 }

inverter_charge:
  alias: Inverter charge
  sequence:
    - action: number.set_value
      target: { entity_id: number.my_inverter_charge_target_soc }
      data: { value: "{{ target }}" }
    - action: number.set_value
      target: { entity_id: number.my_inverter_charge_power }
      data: { value: "{{ power_w }}" }
    - action: select.select_option
      target: { entity_id: select.my_inverter_work_mode }
      data: { option: "Force Charge" }

inverter_sell:
  alias: Inverter sell
  sequence:
    - action: number.set_value
      target: { entity_id: number.my_inverter_discharge_target_soc }
      data: { value: "{{ target }}" }
    - action: number.set_value
      target: { entity_id: number.my_inverter_discharge_power }
      data: { value: "{{ power_w }}" }
    - action: select.select_option
      target: { entity_id: select.my_inverter_work_mode }
      data: { option: "Force Discharge" }
```

Then run the **self-test** (**Test your system**): it checks that the battery really holds, charges and goes back to
normal with your scripts.

## Solinteg (SolaX Modbus)

Energy Pilot finds a Solinteg MHT/MHS through the SolaX Modbus integration by itself. Nothing to set up:

| Step | What Energy Pilot does |
|---|---|
| **Normal** | Working mode **EMS General** (the inverter's own self-use) |
| **Hold** | **EMS BattCtrl** at 0 kW: the battery stands still |
| **Charge** | **EMS BattCtrl** at minus the planned power (kW) |
| **Sell** | **EMS BattCtrl** at the planned power (kW) |

EMS BattCtrl at 0 kW also keeps the sun out of the battery. When sun the plan didn't foresee goes out to the grid
while it holds, Energy Pilot lets it into the battery (EMS General) and holds again as soon as the battery starts to
cover the house.

**Your own tariff rules.** Some owners want the battery to cover the house in every high-tariff hour, whatever the plan
says. You can do that with your own steps (**Inverter control → Chosen by you**): a Hold script that picks EMS General
in high tariff and EMS BattCtrl at 0 kW in low tariff, plus an automation that runs it again when the tariff changes.
Thanks to a Solinteg owner in Sweden for writing this up.

## Heat pump (SG Ready)

Energy Pilot can tell a heat pump to run more when the sun would otherwise be sold. Your heat pump keeps its own
temperatures, schedule and safety.

1. Add a **Heat pump** under **Settings → Things** (or say yes when Energy Pilot finds one) and pick the contact for
   SG Ready's recommended operation ("run more"), or a hot water boost button.
2. Confirm on its card that it is the right contact (your heat pump's manual says which), then switch it from
   **Shadow** to **Control** when you like what it shows.

- SG Ready must be switched on in the heat pump itself (on a Viessmann Vitocal 250-A: commissioning → Extensions →
  Smart Grid). There you also set how much extra it heats: on the 250-A only hot water (+10 K) by default, the house
  0 K (parameter 2543.0). The heat pump only runs more within its own time programme and when there is demand.
- Each boost runs 15–60 minutes, never when it is colder than 3 °C outside.
- A Shelly is told to switch itself off after an hour, so it ends even if Home Assistant is down (Home Assistant
  2026.12 or newer). Another relay is only used once you have set its own auto-off and said so.
- Now and then a boost is skipped on purpose and compared. After about 20 of each, Energy Pilot knows what a boost
  really saves. Only then does it also use cheap hours and show the savings.
- A pause with the other contact in the dearest hours is only offered when the measurements show your house holds
  its heat, and only runs if you say yes.
