<div align="center">

# ⚡ Energy Pilot

<a href="https://ko-fi.com/clahen86"><img src="https://storage.ko-fi.com/cdn/kofi3.png?v=6" height="64" alt="Buy me a coffee at ko-fi.com"></a>

**Your home battery, solar panels and electric car – planned for the lowest price.**<br>
One app for Home Assistant that finds what you have, learns your home and gets better every night.

[![Version](https://img.shields.io/github/v/tag/Clahen86/Energy-pilot?label=version&color=7c6cff)](https://github.com/Clahen86/Energy-pilot/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-app-41BDF5?logo=homeassistant&logoColor=white)](#install)
[![Languages](https://img.shields.io/badge/languages-9-3ddc97)](#good-to-know)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

[Install](#install) · [Features](#features) · [Dashboard cards](#dashboard-cards) · [Brands](#brands) · [FAQ](#faq) · 🇩🇰 [Dansk](README.da.md)

![Energy Pilot](docs/hero_en.png)

</div>

> [!TIP]
> **🧪 Help test your inverter.** Energy Pilot runs homes every day. Many inverters and chargers marked 🧪 below are
> built from their integration's own code but not yet tried on real hardware. Have one? Run the self-test and
> [open an issue](https://github.com/Clahen86/Energy-pilot/issues) – one tap in the app shares what's needed.

**Set up in two minutes:** it finds what you have, you check the live numbers, it tests your system (about 10 minutes –
sped up here) and starts in shadow.

![Setting up Energy Pilot](docs/setup_en.gif)

## Why Energy Pilot

| | |
|---|---|
| 🔍 **Set up in two minutes** | It finds your solar, battery, grid, house, car and prices by itself and shows them with live numbers, so a wrong sensor stands out. No YAML, no templates. |
| 👻 **Safe from the start** | It always starts in *shadow*: it shows what it would do, but controls nothing until you say so. |
| 🧠 **Learns your home** | A simple forecast from day one, and ML models trained every night on your own data take over when they hit better. |
| ⏱️ **Plans in quarter hours** | Uses the market's own slots (15 min in Europe, 30 min on UK Agile), so the cheapest quarters are used. |
| 💰 **Shows what it saved** | Measured from what you really bought and sold, against the same house and sun without the battery. |
| 🔒 **Stays at home** | Runs on a Raspberry Pi next to Home Assistant. No cloud, no subscription. Sharing anonymously with the developer happens only if you say yes – see [Privacy](#privacy--what-leaves-your-home). |

## Install

Energy Pilot is one package: the **app** (it plans and steers, with its own panel) and the **integration** (buttons,
sensors, actions and the dashboard card in Home Assistant). Pick one way – both give you both.

**a) Marketplace (HACS) – easiest (Home Assistant OS / Supervised)**

1. In Marketplace (HACS): *⋮ → Custom repositories* → add `https://github.com/Clahen86/Energy-pilot`, type
   **Integration**, and download **Energy Pilot**. It may say the repository *contains apps, but the Marketplace
   doesn't install apps* – that's fine: the integration installs the app in step 2. Restart Home Assistant.
2. *Settings → Devices & services → Add integration → Energy Pilot*. If the app isn't there yet, one screen says
   *"Energy Pilot needs its app – it's installed now"*: press Submit and it adds the app store, installs the app, starts
   it and connects – a few minutes.
3. Open **Energy Pilot** in the sidebar. The guide shows what it found; fix anything that's wrong and press
   **Get started**. It then offers to **test your system** (about 10 minutes) – or skip it and test later.

**b) The app store**

[![Add the repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FClahen86%2FEnergy-pilot)

1. Press the button (or *Settings → Apps → App store → ⋮ → Repositories* → add `https://github.com/Clahen86/Energy-pilot`).
2. Install **Energy Pilot** and start it. It appears in the sidebar; the guide is the same as above.
3. The integration comes with it: Home Assistant shows *Energy Pilot found* under *Devices & services* (after one
   restart) – add it.

**Docker (Home Assistant Container/Core):** there is no app store, so run the app another way – see
[`docker/docker-compose.yml`](docker/docker-compose.yml). Give it your Home Assistant address and a long-lived access
token, and open `http://<host>:8099`. The panel asks for a password (any user name): set your own with `EP_PASSWORD`, or
use the one written to the log at the first start. Changes are only taken as JSON from the panel itself, so another web
page can't send them. Then add the integration from Marketplace (way a, step 1–2): without an app store it asks for the
app's address.

**What the app may reach:** its own folder, and your Home Assistant configuration folder – only to put the integration
in `custom_components/energy_pilot` when HACS didn't, and the dashboard card in `www/energipilot`. A HACS install is
left alone (HACS keeps it up to date) and the integration serves the card. It talks to Home Assistant through the
Supervisor, like other apps, and only answers Home Assistant itself and its login (ingress). Auto update is your
choice – it only suggests it.

**Used the separate energy-pilot-companion repository before?** It still works, and Home Assistant shows a repair
telling you to switch: in Marketplace (HACS) remove it and add `https://github.com/Clahen86/Energy-pilot` instead (type
Integration). Your settings and entities stay.

## How it works

1. **Finds what you have** – and only shows that. No battery? No battery screens.
2. **Makes a plan** for today and tomorrow – when to charge the battery, when to use it, when to charge the car.
3. **Runs in shadow** next to what you use today and shows what it would send to your inverter and charger. *Your plan vs
   Energy Pilot* then sets each whole day's real bill beside what its own plan would have paid on the same day – the same
   house, sun and prices.
4. **Tests your system** when you press the button – it checks that your inverter and charger really do what they're told.
5. **Learns every night** from what really happened.
6. **You switch it on** part by part – battery, car – when you trust it. One tap puts everything back in shadow.

## Features

### 🔋 Home battery
- Charges when power is cheap or the sun gives too much, and covers the house when power is dear.
- **Sells from the battery when it pays** (optional) – after losses, wear and your export limit. It can skip the cheap hours.
- **Battery targets** – "at least 80 % at 7:00", every day. Tap ☀️ for sun only: filled with surplus sun as far as it
  reaches, never bought from the grid.
- **Counts the wear** – finds the battery type (LFP, NMC, sodium, lead) and never cycles it for a few cents. Buying
  power for the battery has to save about 7 % after the loss. You choose how
  careful: *Spare the battery*, *In between* or *Most saved*.
- **Says why** – "For tomorrow 17–21 at up to 3.30 · now 2.15" when it holds the battery (with the efficiency it counts
  with), and "Storing the sun: worth up to 0.27 today 16–19 · selling now 0.19" when it keeps the sun instead of selling it.
- **Learns the battery** – its real usable capacity, how it slows down near full, and its efficiency, measured on whole
  charges and discharges and only used when it passes its own checks.
- **Plans for an unsure sun** – when the forecast's poor day is far below what it expects (Solcast), it counts on a
  little less sun, so a cloudier day doesn't leave the battery short.
- **Charges gently** – when hours cost about the same, it spreads the charge at a calm power instead of full power in one.
- **Away** – tap "Away" on the front page or the dashboard card (or the companion's switch) and pick the day you're
  home again: the plan counts on the house's standby use until then.
- **A cold battery charges slower** – learned from its own temperature, and shown as a curve under *Plan*.
- **Keeps room for the sun** – it finds a limit on selling by itself and doesn't fill the battery with bought power
  before a sunny day the sun would otherwise be lost on.
- **Your own hours** – tap an hour in the plan and choose *Charge here*, *Sell here* or *Keep the power*. The plan
  plans the rest around it; *Automatic* gives the hour back. With half-hourly prices you can pick the whole hour or just one half.
- **Octopus Power Down sessions** (UK) are joined by themselves, and the battery keeps power for them. **Free power
  sessions** (Power Up) are planned as free, so the battery and the car fill up then.
- **Axle Energy grid events** (UK) are found through Home Assistant's Axle integration: the battery is full before an
  export event, Axle runs it during the event, and Energy Pilot takes over again when it ends.

<p align="center"><img src="docs/hours_en.png" width="380" alt="Your own hours in the plan"> <img src="docs/curve_en.png" width="380" alt="The battery's charging curve"></p>
- **Never half a command** – if a control is missing, it doesn't control and tells you what's missing.
- **Keeps its settings in place** – and tells you if Predbat or an automation keeps changing the battery too.
- **How long the battery lasts** – "until 06:40" without the grid, worked out hour by hour from your house's expected
  use and the sun, with the plan's curve, the lowest level tonight and when it's full. On the home page, in the
  dashboard card and as a sensor for your own automations.
- **Storm watch** (off unless you turn it on) – a storm or thunder on its way, from the forecast or an official warning
  (Meteoalarm, DWD, Météo-France, Environment Canada, GDACS, NWS, BOM, MetService, MET, Met Office, NHC): the battery
  is filled up in the cheapest hours before and kept high until it's over, so the house has power if the grid goes down.

<p align="center"><img src="docs/runtime_storm_en.png" width="620" alt="How long the battery lasts, and storm watch"></p>

### ☀️ Stop selling at negative prices
- When selling would cost money, the inverter's **export limit is turned down** – the house and the battery still use
  all the sun, only the grid gets none. Afterwards your own setting is put back.
- **Off by default.** Turn it on under *Settings* and it picks the right setting from your inverter brand (Growatt:
  export limiter on and the limit at 0 %) – or choose another.
- **Test it**: it stops selling for up to 2 minutes, checks that the export really drops to 0 and puts everything back.
  If it doesn't work, you can send the diagnostics right there. Follows the battery's shadow/control.

<p align="center"><img src="docs/sell_en.png" width="300" alt="Stop selling at negative prices"></p>

### 🚗 Car and charger
- **Follows the sun** minute by minute (6 A and up) and **never trips the main fuse**.
- **Ready at** a set time, charged in the cheapest slots before it.
- **Two limits** – from the grid up to, say, 80 %, and free solar surplus up to 100 %.
- **The car's own battery %** from its integration (Tesla, Kia/Hyundai, VW group, BMW, Polestar, Volvo …). A level that
  stands still while charging (Renault Zoe) is carried on from the charged kWh, so it stops at the target.
- **"100 % for the next trip"** – turns itself off when the car leaves.
- **Never counted twice** – if your house sensor includes the car, it takes it out.
- **evcc can follow the sun itself** (optional) – between the planned hours evcc stays on "smart" and gives the car
  the sun's surplus by its own limits.
- **The house battery and the car** – the car's charging is part of the battery plan: the battery only helps the car
  with power the house won't need before the sun or cheap power fills it again, and never on a dear evening. If the
  battery may not charge from the grid, a charger that can be turned down gives the battery the sun first.

### 🔌 Runs cheaply
Small batteries and machines on the sun or in the cheapest hours – **after** the house battery and the car.

- **Batteries** (robot mower, e-bike, tool batteries) on a smart plug: switched on in the best hours, off when the
  charger stops drawing power – full.
- **Machines** (washing machine, dryer, dishwasher): tap **▶ Ready** and it starts at the best time. Never switched off
  mid-programme. Without remote start it tells you when to press start. In a hurry? **⏵ Start now** starts it at once,
  whatever the price – it still counts in the plan, and the next run is planned by price again.
- **One choice:** *Sun, else cheap*, *Sun only* or *Cheapest time* – plus an optional "done by".
- **Learns** how much and how long each thing takes, and **finds them by itself** – never phones, lights or the car.
- Only the sun that would otherwise be sold, and always within the main fuse.
- **Water heater** on a switch: found by itself, stays on and only rests in up to 4 dear hours a day – the water
  stays hot. Turn it on yourself and it stays on. With a temperature of its own in Home Assistant it also heats 10 °C
  extra on sun that would otherwise be sold cheaply – the tank stores the sun as heat.

<p align="center"><img src="docs/things_en.png" width="640" alt="Runs cheaply"></p>

### 💡 What if, and which electricity deal
- **What if** – what a bigger battery, more panels or no battery would have meant, worked out on your own last 30 days
  with the same plan.
- **Electricity deals** – which deal would have been cheapest for *your* use, each with its own battery plan:
  every private deal in Denmark (elpris.dk), Octopus in the UK, every retailer at your postcode in Australia, Italy's
  open offers and your US utility's tariffs. Elsewhere: hourly price against fixed. Pick your own deal (under
  *Settings → Electricity price*) to see what you'd save. Hide it with ✕.

<p align="center"><img src="docs/deals_en.png" width="380" alt="What if and electricity deals"></p>

### 🧠 It learns your home

Two ways of forecasting side by side, and the better one decides:

- **From day one:** the average for each hour and weekday from your own history, adjusted for temperature and holidays.
- **As it earns it:** ML models for house use, solar (your panels, direction and shade) and tomorrow's prices before
  they're out. They get no say for the first three weeks, then a share that follows how well they hit. If they start
  to miss – a new heat pump, a new car – their share drops again by itself.
- **Tomorrow's prices from the weather where the power is made:** the price guess follows the wind at your price
  area's wind farms and the sun over its solar parks, not just the weather at your house – tested on 120 days, it
  missed 14–17 % less in western Denmark and Germany.
- **Also learned:** the solar forecast's usual error on cloudy and clear days, a safety margin for the dear hours, and
  the car's habits.
- **No statistics in Home Assistant?** If your house sensor has no `state_class`, it says so – and can keep the
  history itself with one tap.
- **Plan vs. actual:** under *Plan*, the Self-check card shows yesterday hour by hour – house, solar and battery,
  planned against what really happened – with how accurate the plan was in %. Tap an hour for its numbers.

<p align="center"><img src="docs/learn_en.png" width="380" alt="What it has learned"> <img src="docs/pvr_en.png" width="380" alt="Plan vs. actual"></p>

### 🛡️ Safe and easy
- **Test your system** – tries hold, charge and sell (and the charger if the car is plugged in) at most 1 kW for a
  couple of minutes each, and checks that the battery really does it. If a step fails, it tries the inverter's other
  safe options by itself and keeps the one that works (you can undo it). Everything is put back afterwards – also if
  Home Assistant restarts in the middle.
- **Get help** – on its own **Help** tab at the bottom: write what's wrong, attach up to 3 pictures and press *Send*. The test result and diagnostics go
  privately to the developer, and you get a reference number. You see exactly what is sent first.
- **Answers from the developer** – when the developer replies to your *Get help* (or to an error the app reported),
  the answer shows on the *Help* tab with a notification in Home Assistant. You can write back from there.
- **Fixes simple mistakes by itself**, shown as one line with an undo: a main fuse written in amps, a battery level
  given as 0–1, power in kW without a unit, a price in cents, a sensor that was renamed or stopped updating, a battery or
  solar sensor that stopped answering. A price taken from a select (Peak / Off Peak) is pointed out.
- **Tells you about updates – without nagging**: a small card in the app when a newer version is out – small fixes
  once you're a week behind, new features after two days, and at once when an error you had is fixed. *Later* hides it
  for a week. A notification in Home Assistant (never on the phone) only for your own error fixed, or an important fix.
- **A status light** at the top – green, yellow or red – with one tap to what needs attention.
- **Always the safe way:** a battery doing the opposite of what it's told goes back to normal for an hour with a
  warning; a charger that won't start is restarted once.

<p align="center"><img src="docs/test_en.png" width="300" alt="Test your system"> <img src="docs/help_en.png" width="300" alt="Get help"></p>

### 🏠 Inside Home Assistant
- A sidebar panel in 9 languages, in light and dark – with the real weather, seasons and holidays on the energy picture.
- **A calm front page**: the energy flow, what the battery does now and what comes next, the savings and the car – the
  rest one tap away under *Show more*.
- **Pick a look** – Standard, or a holographic, realistic or nature scene where the power flows as soft light through
  the cables, coloured by where it comes from (sun, grid or battery). It follows the real sky and weather, and the whole
  app takes on its colours. Under Settings.
- **My electricity bill** – paid so far this month and the whole month expected (from your last 14 days, with a rough
  range): the power with the supplier's part,
  and the subscriptions (supplier, grid company, Energinet), with the savings folded in below. In Denmark the grid
  company is found by itself from your price, matched against every grid company's tariff in Energinet's open price
  list – no address, no settings.
- **A picture to share** – one tap makes a tall card with the month's saving, the saving day by day and what Energy
  Pilot has learned about your home (only what it really knows). No names, no address.

![Holographic, realistic and nature](docs/designs_en.png)

<p align="center"><img src="docs/bill_en.png" width="380" alt="My electricity bill"> <img src="docs/share_en.png" width="300" alt="The picture to share"></p>

- **What it did today** – a thin strip under the plan shows hour by hour what the battery did, with a mark where it
  didn't follow.
- **Dashboard cards** for the energy flow, battery, car and plan.
- **On your phone** – links that open Energy Pilot straight from the phone's home screen, like an app, without the Home
  Assistant login. Give each link a name ("My iPhone"), let it only view or also change things, and delete any link on
  its own. Works away from home through Nabu Casa or your own remote access (needs the companion integration).
- **Quarter-hour prices** – planned and drawn in 15 or 30 minute slots when your price comes like that, not as the hour's average.
- **Sensors** for your own automations: the decision now, next battery charge, next car charge, next sale, **cheapest
  hour** (start the dishwasher then), what the battery saved and what the power in it cost, **price level** (cheap /
  normal / dear), **battery health** (what it holds against its label) and **Problem** (on when something needs a look).
- **Buttons and switches:** *Charge now*, *Ready at*, *Charge to*, *100 % for next trip* and *Battery/Car control*
  (Shadow / Control / Off) – and the same for every extra car, plus *Car in charger* when you have more cars than chargers.
- **An action for your automations:** `energy_pilot.charge_to` fills the battery to a level by a time (and a date) – in
  the cheapest hours before it, once, then back to normal. Handy before a planned power cut:
  ```yaml
  action: energy_pilot.charge_to
  data:
    soc: 95
    time: "06:00"
    date: "2026-12-14"   # optional – without it, the next time it's 06:00
  ```
  `energy_pilot.cancel_charge_to` drops it again. It shows under *Battery targets* in the panel, where ✕ removes it.
- **Ask for the best start time:** `energy_pilot.best_start` answers with the cheapest time to start an appliance from
  the plan, your own spare sun counted – for your own buttons and scripts. It starts nothing itself:
  ```yaml
  action: energy_pilot.best_start
  data:
    run_hours: 3
    kwh: 1.2                         # optional
    finish_by: "2026-12-14 07:00:00" # optional
  response_variable: best            # best.start_time, best.avg_price, best.saving_per_kwh
  ```
- **Tell it what Home Assistant starts itself:** when your own script starts the dishwasher at that time (Home Connect,
  Miele …), `energy_pilot.planned_run` lets Energy Pilot show the run on the Now page and count its power in the plan,
  so the battery and the car plan around it. It starts nothing; the same name again replaces it, and it clears itself
  when the run is over:
  ```yaml
  action: energy_pilot.planned_run
  data:
    name: Dishwasher
    start: "{{ best.start_time }}"
    minutes: 120
    kwh: 1.1          # optional – else what it learned for a machine of that name, or about 1 kW
  ```
  `cancel: true` with the name removes it.
- **A settings check** that explains in plain words when a setting spoils the plan, with a one-tap fix.
- **Ask your AI in your own words** – "can I start the dishwasher now?", "why isn't the battery charging?", "how much did we save this month?". The integration gives Home Assistant's AI assistants (Google, ChatGPT, Claude or a local one) tools to look it up. Turn on **Energy Pilot** once in the assistant's settings. Only reads – without an AI nothing changes.
- **Ask Energy Pilot** right on the front page – the answer comes from an AI Task you already have in Home Assistant
  (Google, OpenAI, a local one), from what Energy Pilot knows now. An AI Task only writes text: it can't switch anything.
  No AI Task, no box.

### 🧩 More setups – several batteries and chargers, off-grid, power tariffs

- **Other generation** – a small wind turbine or hydro: counted in the energy balance, the car's surplus and the
  savings, but kept out of the solar forecast.
- **Several home batteries** – a SolarEdge and a Victron, say: planned as one, each controlled through its own inverter
  and put in control on its own. One never charges from the other.
- **A battery another system runs** – a Homevolt steered by Tibber, say: set it to *Watch only*. It is shown and counted
  in the house's balance, never controlled, and your other batteries never charge from it.
- **The car not from the home battery** – one switch: while the car charges the battery holds, so the car takes power
  from the grid and the sun.
- **Several chargers** – each car has its own *charge now*, *ready at* and *at most*, and all stay under the main fuse.

  ![Two batteries and two chargers](docs/multi_en.png)
- **More cars than chargers** – add your cars, each with its own name, size, target and ready time (a car outside Home
  Assistant needs only a name and a size). Each charger finds the car in it by itself: from the car's own sensor, else
  by the power it charges with once it knows the cars, else the same car as last time. Pick it with one tap when it
  guesses wrong.

  ![Two chargers, three cars](docs/cars_en.png)

- **No house sensor needed** – it works the house out from your grid, solar, battery and car meters.
- **Any solar forecast** – Solcast, Open-Meteo, Forecast.Solar … or its own from the weather and your panels' history.
- **Odd setups** – several solar arrays are added up, the battery's and grid's sign is found by itself (for each battery
  when you have several), and a changing feed-in price can come from a sensor, your own tariff plan (with a daily cap)
  or follow the market price plus your supplier's own extra – or a percentage bonus in the hours you set or from
  sunrise to sunset (the
  Netherlands from 2027). Your own price helper works too (in kr, øre, €, £ …), even one that writes its price as
  text ("6.72 p"). And it tells you when a battery sensor only shows charging or only discharging.
- **Your own deal** – in Denmark pick your buying and sale deal (from Strømligning), in Belgium your feed-in deal
  (from the Flemish regulator's list): the plan then uses their real prices. Belgium's dynamic deals can also set a
  factor on the market price for buying and selling, and VAT on selling. The Belgian price integration
  (be_electricity_prices) can be picked directly: its all-in price and injection price, with the coming hours.
- **15-minute or hourly billing** – plans in quarters where the market sets them, or in whole hours with *My supplier
  bills per hour*.
- **Day and night transfer** (outside Denmark) – your grid company's day and night price on top of spot, with your
  country's usual night hours filled in (Finland 22–07, Sweden and Norway 22–06).
- **Power tariffs** (Belgium, Norway, Sweden) – keeps track of the month's peak and shaves it with the battery, with a
  reserve kept for peaks. The month's peak is shown on the energy flow and the dashboard card.
- **Off-grid** – the generator becomes the "grid": it starts before the battery reaches your reserve, runs in long runs
  and always at the emergency level.
- **Octopus Agile** – the coming prices come from Agile Predict until the real ones are out.
- **Your own AppDaemon in shadow** – runs your existing setup unchanged next to its own engine and shows how often they agree.


## Dashboard cards

Add them from the card picker – search for *Energipilot* – and pick a view: Everything, Energy flow, **Status** (small, for a
phone: what it does now, why and what comes next), Battery (with its level the next 24 hours), Today's plan, The car or
Savings. The plan shows tomorrow's cheapest hours with their prices and the power price now – tap an hour for its price
and what the plan does. They follow your Home Assistant theme. The card comes with the integration.

![Dashboard cards](docs/cards.png)

## What you need

| | |
|---|---|
| **Required** | Home Assistant, and a house power sensor (W) – or grid and solar sensors, it works the house out from them |
| **Prices** | Nothing – spot prices for 26 European countries are built in. Strømligning, Nord Pool, Tibber, Octopus, Amber, Ecosmart, EDF Tempo and many more are used if you have them. No spot price (USA, UK …)? Enter your tariff plan or start from a template. |
| **Optional** | Solar panels, a home battery, an EV charger – any of them, all of them, or none |

## Brands

Everything goes through the device's own Home Assistant integration. No profile for yours? Pick its controls yourself –
or your own scripts – for each step under Settings → House battery → Inverter control → Chosen by you. When it passes the
self-test, one tap shares it, so the next version finds that inverter by itself for everyone (only the controls – no names).<br>
✅ runs in real use · 🧪 built from the integration's own code, waiting for someone with the hardware to try it<br>
Every inverter profile with what it can do and what to know: [the inverter catalogue](docs/compatibility.md).

| | |
|---|---|
| **Inverter / battery** | ✅ Growatt SPH (SPA) · ✅ Victron (ESS) · ✅ Deye (Solarman) · 🧪 Deye / Sunsynk (Sunsynk add-on) · 🧪 Luxpower (LuxPython) · 🧪 Solis (SolaX Modbus, FB00+ and older) · ✅ Victron (Home Assistant's Victron GX) · 🧪 SolaX Gen4+ (remote control) · 🧪 Canadian Solar EP Cube · ✅ GoodWe (ET/EH/BT/BH) · ✅ Alpha ESS · ✅ SolaX (SolaX Modbus) · ✅ Deye (ESPHome) · ✅ EcoFlow PowerStream · ✅ Kostal (Modbus control) · 🧪 GoodWe EMS · 🧪 Growatt MIN/MOD TL-XH · 🧪 Growatt (cloud) · ✅ Sofar (Solarman) · 🧪 Sofar (SolaX Modbus) · ✅ SolPlanet / AISWEI · 🧪 Sigenergy (local Modbus or sigenergy2mqtt) · 🧪 Tesla Powerwall · 🧪 Enphase IQ Battery · 🧪 Megarevo · ✅ Huawei SUN2000/LUNA2000 · 🧪 Sungrow · 🧪 Fronius (GEN24) · 🧪 SolarEdge · ✅ Fox ESS (Modbus) · 🧪 Fox ESS (cloud) · 🧪 GivEnergy · 🧪 Solis · 🧪 myenergi libbi · ✅ Marstek Venus · 🧪 Luxpower · 🧪 E3DC · 🧪 GivEnergy (GivTCP) · 🧪 Anker SOLIX (also Anker's own integration) · 🧪 Kostal Plenticore · 🧪 SolaX Gen2/Gen3 · 🧪 Growatt (SolaX Modbus) · 🧪 Solinteg (SolaX Modbus) · 🧪 Off-grid via ESPHome (Growatt SPF, SRNE, Voltronic/MPP) · 🧪 Luxpower/EG4 (MonitorMySolar) · 🧪 Zendure SolarFlow/Hyper · 🧪 EcoFlow PowerOcean (local Modbus) · 🧪 EcoFlow PowerOcean (ef_powerocean_tcpmodbus) · 🧪 EcoFlow STREAM (EcoFlow's local integration) · 🧪 Marstek Venus (local API) · 🧪 EG4 (EG4 Web Monitor) · 🧪 HomeWizard Plug-In Battery · 🧪 Alpha ESS (ha-alphaess-modbus) · 🧪 Voltronic/Axpert (MQTT, chosen by hand) · any other with a guide: search its controls and pick an option with one tap |
| **EV charger** | ✅ KEBA · ✅ Easee · 🧪 Zaptec · 🧪 go-e · 🧪 Wallbox · 🧪 Peblar · 🧪 OCPP · 🧪 Alfen · 🧪 Ohme · 🧪 myenergi zappi · 🧪 Hypervolt · 🧪 evcc · 🧪 DEFA Power · 🧪 Evnex · 🧪 Tuya EV charger · 🧪 Sigenergy AC charger · 🧪 Deye SUN-EVSE (ha-solarman) · any with a switch and a current setting |
| **Prices** | ✅ Strømligning · ✅ built-in spot prices · ✅ Octopus Energy (Intelligent Go, Agile Outgoing) · 🧪 Octopus Agile import · 🧪 Nord Pool · 🧪 Tibber · 🧪 Energi Data Service · 🧪 ENTSO-E · 🧪 Amber · 🧪 EDF Tempo · 🧪 EnergyZero · 🧪 easyEnergy · 🧪 Frank Energie · 🧪 Zonneplan · 🧪 Ecosmart and Warden (New Zealand) · tariff plans |

**SolarEdge (Modbus Multi):** turn on *Power Control Options → Storage Control* in the integration's options – its battery controls only show then.<br>
**GoodWe BP (older, e.g. GW5000S-BP):** holding and covering the house work, but charging from the grid doesn't yet – the GoodWe library can't set it on this family. Energy Pilot then plans without grid charging.<br>
**Luxpower/EG4 through MonitorMySolar:** set AC charge and forced discharge window 1 to 00:00–23:59 once – they only run inside their windows.<br>
**Zendure:** set your P1 meter in the Zendure integration – it only steers when the meter updates.<br>
**Alpha ESS:** in the AlphaESS app, add one short charge and one short discharge period (e.g. 00:00–00:15) on all weekdays and turn on time-based control. Its integration can only change periods that already exist – Energy Pilot then takes them over and sets the times itself.

## FAQ

**Can it run next to the system I use today?**

Yes – that's what shadow is for. It never controls a part another system controls, unless you tell it to.

**Does it send any data?**

Only to the developer, and only what is listed here. Each install has a random id the app makes itself.

- **Learning together** (on unless you turn it off under *Settings*): once a day a small line – version,
  country, which inverter/charger/price source, what your house has, Shadow or Control, savings this month (rounded)
  – plus self-test results, what it mended by itself, and errors in the app. It also sends **how it is set up**, so
  the brand profiles can be fixed: for the inverter, battery and charger the integration, maker and model, which
  entities are used and what for (with your own device name taken out – `select.<device>_export_limiter`), their
  values, and what failed. Never names of people, address, area or your use hour by hour.
- **Share hour by hour and area** (off until you say yes – the front page asks once, and it's under *Settings*):
  yesterday's use, sun, battery level and price hour by hour, and every quarter hour your sun against its forecast and
  whether the grid is down, for an area of about 10 km. In return the sun forecast is corrected by your neighbours'
  sun, you're told when the power is out nearby, and the forecasts get better for everyone. Use hour by hour can tell
  when someone is home – that's why it's your choice.
- **Shared fixes**: when three homes with the same inverter find the same fix in their self-test, it goes to the
  developer first. Only once approved does everyone with that inverter get it – and a shared fix can never turn
  charging into selling or the other way round, or pick a mode that could take the house off the grid.
- **Share my setup** (off unless you turn it on, under *Settings*): the full entity names of the inverter, battery and
  charger are sent too.
- **Get help** – only when you press it, and you see exactly what is sent first: the test result, your settings (no
  passwords), the readings and the plan, plus your note and pictures.

Everything else stays in your home – the ML models run there too. It fetches public data: weather (Open-Meteo), spot
prices (Energi Data Service, energy-charts.info) and exchange rates (ECB).

**What if the internet goes down?**

It keeps planning with the prices and weather it already has, and it tells you in the app that it's offline. Inverters
and chargers on your own network (Modbus, ESPHome, SolarAssistant …) are still controlled; one controlled through its
maker's cloud waits until the internet is back – the app says so.

**Do I need a battery?**

No. With just solar it plans and shows your day. With just a charger it charges the car in the cheapest slots.

**Something looks wrong – what do I do?**

Run **Test your system** (under Control), then open the **Help** tab – write what's wrong and attach a picture if you
like. No GitHub account needed. You can also *Download diagnostics* there and attach the file to an
[issue](https://github.com/Clahen86/Energy-pilot/issues).

## Privacy – what leaves your home

Energy Pilot runs on your own machine. What leaves it:

**To the developer – only if you said yes** (asked once; *Settings → Share anonymously, help each other*, off at any
time). A new installation sends nothing before you answer. An installation from before 1.57.0 that never chose keeps
sharing as before until it answers the question on the front page. With sharing on:

- *Once a day:* the app and Home Assistant version, country, language, price source, which features are on, Shadow or
  Control per part, rounded savings and battery size, how well yesterday's forecasts hit, and what it learned (the
  battery's efficiency, capacity and type, the sun's bias, reaction times, and your car's make, model and learned
  battery size – never its name).
- *How it is set up:* your inverter's and charger's make, model, integration and profile, the battery integration,
  and the controls used – their ids with your own names taken out (people, rooms, floors, zones, your home and device
  names) and their unit, range and options – plus what failed. "Share my setup" (off by default) sends the ids as they
  are and the controls' current states.
- *After a self-test:* the result per step and what it fixed. *When something fixed itself:* only which kind.
  *When the app fails:* the kind of error and where in the code, once a day per error.
- Everything carries a random **installation id** that only ties one installation's lines together.

**Only with a second yes** ("share hour by hour"): yesterday hour by hour (use, sun, battery, price) and an area of
about 10 km – for the neighbours' sun and power-cut network.

**Never sent:** your name, address or exact location, names you gave things, other devices in Home Assistant.

**Other services** get only what they need: the weather (Open-Meteo) your location rounded to about 100 m; grid tariff
and plan lookups (Strømligning, NVE, OpenStreetMap Nominatim, OpenEI) rounded to about 1 km; price services only your
price area.

**Get help** sends a report only when you tap it: a diagnosis of your setup (like the one you can download) and what you
write. Answers are fetched with the installation id – with sharing off only while that report is open, at most 14 days
after the last report or answer. "Share it" on a profile of your own that passed the self-test also sends only on tap: the
profile's patterns, the model and the test results – no diagnosis, no installation id.

**Downloaded whatever you choose:** once a day the shared fixes and the shared house model. Nothing about your home is
sent for these.

**The integration** only talks to the app on your own machine.

## Good to know

- The 🧪 profiles are not yet tried on real systems – run **Test your system** first, and press *Get help* to send me the result.
- Languages: English, Danish, German, French, Dutch, Swedish, Norwegian, Italian and Polish – it follows Home Assistant's language.
  Corrections from native speakers are very welcome.

MIT licence.

