# Changelog – Energy Pilot

[![Buy me a coffee at ko-fi.com](https://storage.ko-fi.com/cdn/kofi3.png?v=6)](https://ko-fi.com/clahen86)

Like it? A coffee helps me keep making it – thank you! ☕

Newest first. Each version lists what changed since the one before.

## 1.74.0 – 2027-01-02
- Settings tidied up: "What you have" is gone. Each part – solar, house battery, grid and car – now has its own sensors at the top. Everything you already picked is kept (#217)
- Electricity price in one place, with one choice: your own sensor, a contract, or prices you type in. What you get for selling is there too (#217)
- Charger: pick what sets it to 1 or 3 phases yourself, when Energy Pilot doesn't find it on the charger, e.g. an Alfen with your own entities. Not tried on a real charger yet (#233)
- The plug now belongs to the charger and the battery level to the car. The charger only asks for the car's level when it knows it itself, like evcc (#233)

## 1.73.0 – 2027-01-02
- The car is no longer counted twice when the house sensor already includes it. Energy Pilot now sees it while the car charges, so the battery isn't stopped by an import limit that was never reached (#465)
- "Car first" with a Zappi on Eco+: the battery now leaves room for the car from its real minimum (about 1.4 kW on one phase), not from full power (#468)
- Zappi: its own power sensor and plug status are now found by themselves, and the myenergi hub's export is no longer taken for the car (#461)
- A car that is asleep: its last known battery level is used, plus what was charged since, also after a restart. First car only for now (#466)
- Fronius with "the car doesn't charge from the home battery": the battery can now keep covering the house while the car charges, instead of stopping completely. Needs the inverter's power limit reference sensor (#462)
- Easee and other chargers controlled by an action: the last command shows as confirmed when the car's power matches it (#463)
- The car's charging loss now follows the power: about 13 % at 2.3 kW and 6 % at 11 kW, instead of always 10 % (#467)

## 1.72.0 – 2027-01-01
- **Important:** "Hold" can never become grid charging any more. On a Fox ESS the self-test could save "Force Charge" as the way to hold, and the battery then bought power at the day's price. A fix like that saved by an older version is no longer used (#459)
- "Charge now" with "the car doesn't charge from the home battery": the battery now holds as soon as Energy Pilot starts the car, instead of up to a few minutes later (#462)
- Self-test: a battery sensor that counts the wrong way round is now found while the battery charges (#461)
- Fox ESS cloud: your own Mode Scheduler times are saved first and put back after the self-test, and when Energy Pilot lets go of the battery (#461)
- Self-test on Growatt and others that hold a little under the current level: the battery gets time to reach it. If it doesn't, the test says so and doesn't call it a fault. The text when nothing was sold now also says the inverter may not have followed the command (#460)
- Zonneplan: the feed-in price now follows each quarter-hour, instead of using the price right now for the whole day (#457)
- A new plan is no longer made every minute while a car and the battery charge at the same time (#244)

## 1.71.1 – 2027-01-01
- Car "Ready by": tomorrow is on the day list when the chosen time is still to come today, and "Next time" shows which day it means, like "Next time (today)" (#243)

## 1.71.0 – 2027-01-01
- Tibber Prices (HACS): your own quarter-hour prices are now read straight from the sensor, in cents too. Before, Energy Pilot used market prices plus your surcharge, which could be a few cents off (#455)
- Growatt over SolaX Modbus (VPP): "VPP Status" is turned on when it is off or unknown, for example after a restart. Before, commands looked confirmed but the battery didn't follow (#455)
- When Energy Pilot lets go of the battery, it no longer writes over a setting you change yourself meanwhile, such as a charge time. On SolaX Gen2/Gen3 it kept doing that again and again (#454)
- Extra batteries: the device you pick for battery 2 and 3 on the Control tab is now saved on the right battery, and you are not asked when it was found by itself (#242)
- Self-test: a command that is refused never shows as working any more. With "Off-grid" turned on the battery test says why it can't run, and you get a warning if the house is buying from the grid (#456)

## 1.70.0 – 2027-01-01
- "Runs cheaply" devices can wait while the car charges: Auto, Wait or Keep going per device. Auto pauses a device only when a phase gets close to the main fuse. A water heater still heats when the water gets too cold, and a device that must be done by a set time still runs (#453)
- Main fuse per phase: the phase currents are now taken from your grid meter's own device, and you can pick the three sensors yourself. The fuse field is always shown (#453)
- The price tile and the price in the picture now show the same number when prices change every 15 minutes (#442)
- Intelligent Octopus Go: only the charger Octopus runs counts as its cheap slot. A second charger charging a car no longer makes the home battery charge from the grid at the peak rate (#383)

## 1.69.0 – 2026-12-31
- Cold batteries: Energy Pilot learned its own slow charging as "the battery is cold" and then planned only a fifth of the charge power, so a battery could run empty in the evening. It now only learns from charges at full power, and the wrong values are cleared (#452)
- Guest car: when none of your registered cars is in the charger, it counts as a guest, so "Charge now" works. You can also pick "Guest" yourself. It charges to the charger's "at most", or until full (#352)
- Fronius GEN24: the charge and discharge limits are now worked out from the inverter's own reference power, so the battery charges at the planned power instead of flat out (#450)
- The first charger shows its "at most" kWh field even when it was never set (#451)
- Comparison with your own system's plan: both sides now pay the same battery wear (#237)
- New profile for SolisCloud - not yet tested on a real inverter (#240)

## 1.68.0 – 2026-12-31
- A charger that starts by itself when the car is plugged in (like Easee) is stopped at once when the plan says wait, and pressing stop sends it straight away. About a minute after a stop Energy Pilot checks the charger really stopped, tries once more, and warns you if it keeps charging (#447)
- One inverter that its integration splits into several devices (Growatt Modbus: inverter, battery, grid) is no longer asked about as several inverters, and its commands go to the inverter itself (#444)
- Extra chargers keep their kWh field and ready time when "Show car" is set to one of them and it isn't plugged in (#448)
- The export limit can't be set above your grid connection, and the import limit shows what it is in amps (#446)
- Tariff comparison: where no deals are known, you can enter your own fixed price and monthly fee and see it against hourly prices with and without Energy Pilot, per month and per year (#236)

## 1.67.0 – 2026-12-30
- Growatt WIT via the Growatt Modbus integration (0xAHA) is now supported: hold, charge from the grid, sell and back to normal – not yet tested on a real inverter (#444)
- A chosen offer is used as the buy price when no price sensor is picked (Italy, Australia, USA). For Italy, grid fees and taxes are estimated (#439)

## 1.66.0 – 2026-12-30
- The car's "at most … kWh per charge" field is back on cars without a battery level – it was gone since 1.61.0 (#445)
- "Automatic" now says what it uses: the inverter found, or a warning that nothing was found and the battery isn't controlled; the sell price says whether it uses the market price or the fixed one (#444)
- Self-test: a battery power sensor counting the other way is turned round, also when the direction was chosen by hand – kept only if the step then passes (#441)
- Extra battery: its controls are also found on a device beside it under the same inverter, and you can pick the device yourself; the main battery no longer takes another inverter's controls (#442)
- Battery power from two sensors: choose separate charge and discharge sensors, for the main or an extra battery (#442)
- Sungrow: a hold uses Forced + Stop until the sun gives more than the house uses, not just while it's dark (#434)

## 1.65.0 – 2026-12-30
- Sungrow: hold without sun (night) uses Forced + Stop, so the battery doesn't slide; with sun it lets the sun charge as before (#434)
- Growatt through SolaX Modbus VPP: the self-test waits up to 5 minutes for the battery to react (#435)
- Grid meter and car: a wrong guess that the meter doesn't see the car now corrects itself, and you can choose "Grid meter sees the car: Auto / Yes / No" – a false import peak is cleared with it (#437)
- "The car doesn't charge from the home battery" no longer lets the battery feed the car when the house sensor still has the car in it (#437)
- Away: the days you're away are left out of the learning and shown as "Away" in the accuracy instead of 0 % (#438)
- With no buy price chosen, it says so – it said the price integration wasn't answering (#439)

## 1.64.0 – 2026-12-30
- Growatt MIN/MOD TL-XH through Home Assistant's Growatt Server (API token): charging and selling now work through Energy Pilot's own time slot 9 – your own slots 1-8 are left alone (#429)
- The panel answers much faster, also on a Home Assistant Green, and buttons show your tap at once (#430)
- Home Assistant's own power supply sensor is never taken as the house's consumption (#431)
- Telestats, thermostats and valves are no longer suggested under Things, and a thing you remove isn't suggested again (#432)

## 1.63.0 – 2026-12-30
- An extra battery only uses controls from its own inverter – a Growatt on the cloud could get another inverter's controls (#428)
- The card sees a car as plugged in the same way the app does – a Zappi's "EV Connected" showed as not plugged in (#425)
- The panel's car circle now shows the plugged-in car's level like the card: green with ✓ when done, orange while it waits – also in the designs (#427)
- Control: "Controlling nothing right now" is shown when everything is in shadow

## 1.62.0 – 2026-12-30
- Sungrow: the export limit is now found with mkaiser's older input_number/input_select helpers too (#416)
- Peblar: the charger's own state sensor is used as "plugged in", never its "limit source", so the garage shows the car again. It fixes itself, nothing to change (#423)
- Tempo: reports now include all Tempo sensors, so a missing red day can be found (#424)

## 1.61.0 – 2026-12-29
- "Full" on chargers that can't see the car's battery: tap it next to the kWh field, and Energy Pilot learns how much the cars usually take, charges in the cheapest hours before the ready time, and frees the rest of the hours when the car is full
- The card's car circle shows the plugged-in car's level when it isn't charging: green with ✓ when it is done, orange while it waits for its planned hours (#402)
- Sungrow (mkaiser's older package): its input_number and input_select helpers are found by the normal Sungrow profile (#418)
- Zaptec: "Authorize charging" is pressed before charging starts, for chargers that need it (#416)
- Self-test: batteries steered by a percentage (Growatt VPP and others) are now asked for the test's own 1 kW – a quiet hour's small setting asked for ~250 W, too little to see, and the charge step said "no reaction" (#419)

## 1.60.1 – 2026-12-29
- A Zappi's grid meter is always read the right way round – buying could show as selling, and the car as charging from the sun (#413)
- The grid direction is now also learnt while the battery is busy, so a wrong guess doesn't stick
- Cars that aren't plugged in show their own battery level in the garage and on the car card (#412, #352)

## 1.60.0 – 2026-12-28
- Car control: pick the charger's current yourself under Control → Current, for chargers whose current Energy Pilot couldn't find (Alfen and others, #233)
- Today's plan on the card: every car charging shows with its name and its own colour (#274)
- Free power: "Repeat every week" keeps the same day and time each week (#248)
- Each car can have its own max charging speed: Energy Pilot plans and charges with whichever is lower, the car or the charger (#248)

## 1.59.0 – 2026-12-28
- Self-test: when the chosen profile misses controls but another one fits, it says "Your controls fit the profile X", with a button to use it. A cloud integration with nothing to set (Deye Cloud) is said to be read only (#232)
- The car's fuse guard turned off now also turns off the per-phase fuse check – it stopped a Zappi again and again all night while the battery charged (#406)
- A charger switch you disabled is forgotten like a deleted one, so the charger's own buttons are used (#402)
- The charger switch list no longer hides a charger whose own name has a word like "Solar" in it (Monta Ratio Solar Mid, #370)
- The "Energy Pilot has moved" repair: staying on the old repository is fine, and switching is delete the integration, remove the old repository, download Energy-pilot, add the integration again (#231)
- Fixed a rare error in the price model while it learned and new prices came in

## 1.58.1 – 2026-12-28
- Car control: a charger steered by its own start and stop buttons (NexBlue on Modbus and others) now says so under Control – it said "none found", so it looked as if Energy Pilot couldn't steer it (#402)

## 1.58.0 – 2026-12-28
- SolPlanet charging at the planned power: the power is kept for its 2-hour block unless it changes a lot – each small change rewrote the schedule, and the battery discharged for a few minutes in between (#399)
- A ready time for the car now gets about an hour of spare charging, in the cheapest hours – a charge planned to the minute was left short by a late start (#395)
- The car card and ring show the kWh charged even without a charged-energy sensor, counted from the charger's power (#342)
- Cars: a search field for the car's level and plug sensor – the list showed at most 150, so on systems with many % sensors the car's could not be found (#355)
- Prices: the price sensor you picked is shown at the top of Prices, with a link to change it (#217)
- The price box in the energy designs puts kr/kWh on its own line instead of over the edge
- A price written as "7.5e-05" (a near-zero price from Strømligning) is read as a price, not reported as unreadable (#402)
- The "Energy Pilot has moved" repair gives the steps in the right order: download from the Energy-pilot repository first – removing the old one first uninstalls the integration

## 1.57.0 – 2026-12-28
- Energy Pilot is now one package: install it from HACS (`https://github.com/Clahen86/Energy-pilot`, type Integration) and the app comes with it – adding the integration installs, starts and connects the app for you. The app store way works as before (integration 1.17.0)
- Privacy: a new installation shares nothing with the developer until you answer a one-time question ("Help each other?"). If you never chose before, the question shows once on the front page – until then it works as before. A choice you already made is kept
- "What is shared?" under the question and in Settings, and a new Privacy section in the README – exactly what leaves your home, to whom, and what never does
- Less is shared: room and floor names are taken out of the setup info, and the controls' current states are only sent with "Share my setup" on
- With sharing off, answers to a "Get help" report are only fetched while that report is open, at most 14 days after the last word
- The grid company lookup (Strømligning) gets your location rounded to about 1 km, like the other services

## 1.56.0 – 2026-12-28
- New action `energy_pilot.planned_run` (companion 1.16.0): tell Energy Pilot that Home Assistant will start a machine itself – for example the dishwasher at the time `best_start` gave. It shows on the Now page as "planned by Home Assistant" and its power counts in the plan, so the battery and the car don't pile onto it under the main fuse. Energy Pilot starts nothing; the same name again replaces the run, `cancel` removes it, and it clears itself when it is over (#228)
- A watched battery that gives a fixed power (Tibber's Grid Reward) no longer keeps your batteries waiting while the house buys: after 90 seconds they cover the rest (#227)
- Car first with a charger that waits for surplus itself (e.g. a Zappi on Eco+): the house battery no longer soaks up the sun the car needs – its charging is capped while there's enough sun for the car (report)
- Self-test: when Octopus Intelligent's smart charge runs the charger, a car start that doesn't take now says so, with the two ways out (report)
- Huawei: a Batteries device you picked yourself is used for charging, also when its controls sit partly on the inverter – thanks @Keen4e (#229)
- Intelligent Octopus Go: a car charging mostly on the sun (a zappi's Eco/Eco+ in summer) is no longer taken as Octopus' cheap slot (report)
- GoodWe EMS: while a car charges on the sun the battery rests (Battery standby), so the sun goes to the car – Conserve filled the battery first and the car took from the grid (report)

## 1.55.0 – 2026-12-27
- "Start now" next to "Ready" on washing machines, dryers and dishwashers: starts at once whatever the price, replaces a planned start, still counts in the plan, and goes back to normal planning after the run. Only on machines Energy Pilot can start remotely (#226)
- Quick taps on the car colours could wipe the whole car list – a queued save now sends nothing when there is nothing new, and an empty car list is never saved (#225)
- Self-test on a Marstek with "Energy Pilot covers the house" in shadow: the "normal" step now uses the forced discharge the follow needs, instead of standby (#396)

## 1.54.0 – 2026-12-27
- Guessed prices: before tomorrow's prices are out, a dearer guess now counts with 60 % of the difference instead of being capped – a cheap weekend no longer hides a dearer Monday. At its minimum the app says when tomorrow is still a guess (#223)
- Light sensor (Settings → Solar, optional): while export is limited, Energy Pilot estimates the sun held back and lets the car and the water heater use it. The flow shows "X kW possible · Y kW used" (#221)
- Car on the sun is calmer: at least 10 minutes on and 10 off, and the current changes at most every 2 minutes (#392)
- Car colours: yellow and lime
- SolaX Gen3: holding the battery no longer sends the inverter to "Idle" (#384)
- SolPlanet: holding a full battery no longer fails and lets it charge the car (#391)
- Fixed: the price model could stop learning now and then (#389)

## 1.53.0 – 2026-12-27
- Car card: "Show car" – a card can show one car only, so two cards side by side each follow their own car. Pick it at the top of the card, or in the card's settings on a dashboard
- Garage: a car's colour now goes on the car only – never the charger, cable or carport – in every design. The cars no longer overlap in their bays
- Car charging: a phase change is only sent when the phases really change, and a charger that refuses one (NexBlue allows 6 per session) no longer stops the car from charging (#378, #377, #381)

## 1.52.2 – 2026-12-27
- SolPlanet (new charging, test): the charge slot no longer clashes with the one before, which was refused and let the battery discharge (#376, #373)
- Sigenergy (sigenergy2mqtt): holding the battery no longer exports it to the grid (#372)
- GoodWe EMS: while the battery is held, the sun still charges it – no more surplus sold instead (#371)
- Fixed: a crazy "worth" per kWh (like 20 000) could show next to the battery's minimum

## 1.52.1 – 2026-12-27
- The car card's look (Standard / Garage) and each car's colour are now under Settings → Design, next to the energy picture's design
- Fixed: in languages other than Danish and English the car settings could stop working (missing texts)

## 1.52.0 – 2026-12-27
- New car card: all cars as small cards, a softer ring, the charge time, and the plan in a box with its average price
- Garage look (Settings → Car): your cars in a carport matching the energy picture's design, day and night - plugged in at their chargers, the charging light running along the cable, a car at home in the parking bay, and a colour per car
- SolPlanet: new charging in test that keeps your power limit ("New charging for SolPlanet (test)" under Battery) (#369)
- SolPlanet: the battery's 97 % charge target is no longer offered as your own minimum after a restart (#369)
- When you take control back, Home Assistant shows what Energy Pilot put back (#358)

## 1.51.1 – 2026-12-26
- Self-test: a step that finds no controls now names what is missing in Home Assistant, and whether to enable it or update the integration (#219)

## 1.51.0 – 2026-12-26
- Belgian prices from the be_electricity_prices integration: its all-in price and injection price, with today's and tomorrow's hours, can be picked (#217)
- Capacity tariff: after a peak the battery goes back to holding as soon as the house is under the peak again - it kept giving 500 W for minutes from the peak reserve (#360)
- New check: a battery power sensor that only shows charging (or only discharging) is pointed out - the plan and the self-test couldn't see what the battery did (#359)
- A sell price written as text ("6.72 p", "12,5 ct") is read, and one that can't be read is pointed out - it counted as 0, so nothing was ever sold (#358)
- Your own price helpers (a unit like kr, øre, € or £, or "price" in the name) can be picked as the sell price (#352)

## 1.50.4 – 2026-12-26
- Battery minimum can be set all the way to 0 % for a battery with its own reserve (e.g. EcoFlow) - with a short note under 5 % (#356)

## 1.50.3 – 2026-12-25
- Dashboard card plan: "Cheapest tomorrow: 21 · 22 · 23" with their prices, the power price now as a number, tap or hover an hour for its time, price and what the plan does, and the car's name (#274)

## 1.50.2 – 2026-12-25
- Two chargers: each car's charges are counted on their own, with its name - the second car's power ran into the first's charge, and it ended only when the first was unplugged. "What it cost" shows each car's month, and the plan names the car also when only one charges (#274)

## 1.50.1 – 2026-12-25
- Emaldo: when the plan uses the battery, Energy Pilot sets "discharge-low" so it covers the house (the sun still charges it) - Emaldo's AI kept the power while the house bought from the grid. Switched to shadow, the AI takes over at once (#352)

## 1.50.0 – 2026-12-25
- Prices: tomorrow's guess can also use the wind and sun where your bidding zone makes its power (21 zones) - tested on 120 days it missed 14 % less in DK1 and 17 % less in Germany. It only gets a say where it hits better than the guess before, so it never makes it worse
- Huawei behind an EMMA: Energy Pilot clears its own TOU charge period when a charge ends, and the self-test never puts the EMMA back on Time of use - a period left behind charged from the grid at full power, also after a restart (#278)
- Energy flow: a capacity tariff shows this month's peak as a box like the price, in the app and on the dashboard card - in the designs as a line in the price box (#350)
- Energy flow: no empty band below it when there's no car, extra load or other battery (#350)

## 1.49.1 – 2026-12-25
- App: the designs' drawing code is fetched again when it changes - phones kept an old one, without the new clouds, fog and price box

## 1.49.0 – 2026-12-25
- Battery: in an hour planned to charge from the sun, the battery holds when the sun doesn't come and the plan uses it later at a higher price - it gave the house its power instead (#350)
- Prices: the week of remembered prices and the price history no longer share a file - a restart could wipe the history behind tomorrow's estimates (#350)
- Designs: clouds and fog are soft painted layers drifting slowly - more real, and lighter for the device than before
- Designs: the heat pump (extra load) shows as a label by the house while it runs (#341)
- App: the power price now shows in the energy flow, as on the dashboard card

## 1.48.2 – 2026-12-25
- Car: Energy Pilot's own "Charge now" switch can no longer be chosen as the charger's switch - it only switched itself. A charger with Start/Stop buttons (Growatt THOR) is now started and stopped by them (#348)
- Self-test: a battery that always gives a little (an Emaldo at 0.1-0.2 kW) passes "hold" when it gives the same as before the step (#349)

## 1.48.1 – 2026-12-25
- Octopus Energy: the standing charge a day is read from the integration for "My bill" when none is typed in - a new one counts by itself (#347)

## 1.48.0 – 2026-12-25
- Energy Pilot never steps aside by itself any more when it thinks something else steers the battery - a wrong sign cost a night's charge. It keeps control and warns, with exactly what it saw: which setting changed to what, or when the battery charged or sold on its own. Also as a Home Assistant notification and on the phones you picked (#215)
- Card: the power price is shown by default. In the Future, Realistic and Nature designs it is a box of its own like the sun's and the grid's, in green, yellow or red with today's level - turn it off with `price: false`
- Free power you pick in the supplier's app (Eneco's free half hour): Settings → Prices shows the best time to pick tomorrow and about what it saves - one tap puts it in (#248)
- Fox ESS, Solis and SolaX: "hold" sets the battery's minimum 2 points under the level now. At the level itself (rounded up) the Fox charged from the grid at full power, and Energy Pilot took that for another system steering it (#347)
- The battery's measured size is more precise: only long runs count, those starting or ending full the most, with the battery's own kWh counters where it has them. It is only suggested when the battery has been full within two weeks, and "Keep my size" puts the suggestion away for good (#214)
- Billed per hour ("My supplier bills per hour"): "Price now" and the savings use the hour's average, like the plan - not the quarter's price

## 1.47.0 – 2026-12-25
- The main fuse when the grid meter doesn't see the car: some chargers are wired before the inverter's own meter, so it showed 0.5 kW while the car took 6 kW - the car was given full power over the import limit. Energy Pilot now notices by itself, adds the car to the grid and tells you under the setup checks (#346)
- A house main meter (Linky through Teleinfo or a ZLinky) is found by itself and used to keep the main fuse - it sees the whole house, the car included
- The car and the battery share the night as planned: when the plan charges both under the import limit, the car leaves the battery its planned share instead of taking it all. "Car first" and on/off chargers still go first (#346)
- A battery below its minimum: the plan now starts from its real level (8 %, not the 20 % minimum), so it buys enough to bring it up (#346)
- When the price integration is gone (after a power cut Home Assistant can start before the router, and Octopus Energy never comes back), the last days' prices are used until it's back - the battery keeps following a plan. The plan says which integration isn't answering and how to reload it (#344)
- The heat pump's circle in the energy flow, in the app and on the dashboard card, also shows when its power meter was picked under "Extra load (forecast)" instead of "Extra load's power" - the two fields sit one above the other (#341)
- Two cars on one charger without its own "plugged in" sensor (an Emaldo box): a car's own cable, taken as the charger's, can now be picked for that car, and the charger counts as plugged in when any of the cars' cables says so (#321)
- The extra load's own meter (a heat pump) is only taken out of the learned house use when its forecast is chosen too - with only the meter, the plan counted the heat pump nowhere (#119)
- Savings: a range like "€-2–0" now reads "€-2 – €0" (#334)
- The card's price corner shows the price of the quarter hour now, like the app - not the hour's average (#339)
- Intelligent Octopus Go with the car only in Octopus' app (no charger in Home Assistant): Octopus' cheap car slot in the day (9:00-9:30) is now used to charge the battery while it runs - Octopus' own dispatching sensor tells it is on. Before, the slot was always counted at the peak price (#345)

## 1.46.0 – 2026-12-24
- Away is now really saved: in 1.45.0 and 1.45.1 turning it on was forgotten at once, so the switch stayed off and the "Home again" date never showed
- A heat pump (or other big load) with its own power meter now shows as its own circle in the energy flow, in the app and on the dashboard card: choose its meter under Settings → The grid → "Extra load's power" (#341)
- Enphase: the self-test waits up to 5 minutes for each step, since the battery's reserve goes through Enphase's cloud
- Dashboard card: a new option "Show the power price in the picture" puts the price now in the corner of the energy flow, green, yellow or red (#339)
- With more than one inverter, the one you chose is shown as a plain line instead of a yellow question (#339)
- SolPlanet is now marked as tested on a real system (#339)
- The savings as a spreadsheet: "Download for Excel (CSV)" at the bottom of the Saved card, a row per day (from the start, up to two years) or per hour (kept from now on, the last 90 days) (#337)
- Huawei: the stop-selling test left the inverter at 0 W to the grid afterwards. It now puts it back, and an inverter an earlier test left like that is put back by itself after the update (#338)

## 1.45.1 – 2026-12-24
- The Away card is tidier: every date box has its label ("From", "Home again"), and the boxes fit the card on a phone

## 1.45.0 – 2026-12-24
- Away: a new "Away" card on the front page (under "Show more" until you use it). Tap "Away now", or pick the day you're home again or a later holiday, and the plan counts on standby use only while you're away. The day you come home is planned as normal
- The same Away switch and "Home again" date are on the dashboard card (status and overview) and in Home Assistant with the companion 1.14.0
- The away calendar and the "nobody home for 24 hours" guess from phones are gone: the Away button replaces both

## 1.44.1 – 2026-12-24
- UK: the "Free power" field under Settings → Prices is now shown, so free hours you earned (e.g. Octopus saving sessions) can be entered

## 1.44.0 – 2026-12-24
- Emaldo batteries (Emaldo Battery integration): Energy Pilot can now steer them - charging in the cheap hours, holding, and handing back to Emaldo's own AI otherwise. Should Energy Pilot stop, its overrides run out by themselves
- Charging switches named in Danish, Norwegian or Swedish ("opladning", "lading", "laddning") are now offered under Car → Switch
- Finland, Helen: a "3rd highest hour" switch for the power charge - the plan stays under the month's third highest hour, and night hours (22-07) count at 80 %

## 1.43.1 – 2026-12-24
- Charging from the grid over several quarter-hours in a row now uses one steady power to the end level, instead of jumping between 0.5 and 2.5 kW quarter by quarter
- A battery a point or two short of its target isn't charged again - no more switching between charging and holding for 1 % (which gave a little discharge each time)

## 1.43.0 – 2026-12-24
- Free power at a time you picked in your supplier's app (like Eneco's free half hour): enter it under Settings → Prices, and the battery and the car charge as much as they can then. Shown for the Netherlands, or once a time is entered
- Growatt TL-XH (SolaX Modbus): when the inverter refuses "max charge power from grid", it is left out from then on and the rest of the charge still goes

## 1.42.5 – 2026-12-24
- Tomorrow's estimated prices (before they are out) are guessed in one go and kept for 10 minutes, instead of hour by hour on every answer to the app - it held the app up about 4 s at night

## 1.42.4 – 2026-12-24
- No more standing still while it learns: the house, sun and price models train in a thread of their own (it held the whole app up 7 s, longer on a slow machine)
- One control round at a time: two at once wrote nearly the same charge power twice within seconds, and the inverter's late reading looked like something else steering (Huawei)
- Deye self-test: the owner's "Limit control mode" is remembered before the sale, so the normal step sets it back at once
- The diagnostics keep what a "set back" value showed against what was written, and when

## 1.42.3 – 2026-12-24
- Fronius in German: a battery power of "Entladeleistung" (0 while charging) is paired with "Ladeleistung" by itself, so charging is seen
- The setup check says when the battery power shows one direction only, and names the sensor that shows both
- The self-test says when the battery probably charged but its sensor read 0 (the grid gave more than the house used)
- The nightly test of its own settings no longer stops when the balancing charge is due (a time zone mix-up)
- A watch notes where the app stands still when it does (more than 2 s), in the diagnostics, so a slow app can be fixed where it is slow

## 1.42.2 – 2026-12-23
- The rain in the energy flow looks exactly like the dashboard's: soft, with a faint bluish tail, fading out from a third of the way down

## 1.42.1 – 2026-12-23
- Belgium: with an injection contract picked, its own formula is shown (e.g. "EPEX × 1 − 0.012 €/kWh") in place of the market price, bonus and surcharge fields it makes unneeded - they looked counted, but weren't (#320)

## 1.42.0 – 2026-12-23
- Australia: deals that pay for (almost) no import in some hours, like GloBird's ZEROHERO, are read from the plan itself. Pick it as your own deal and the battery is kept for those hours, gives a small learned margin more than the house uses so the meter never tips into importing, and the export bonus in those hours is counted (#208)
- Anker SOLIX (official): after switching to third-party control, Energy Pilot waits for the direction and power controls to appear before sending them - the charge in the self-test did nothing before (#211)
- Belgium: a warning when your supply contract's own surcharge is typed again in transport or surcharge, so it isn't counted twice - with a button to remove it (#320)

## 1.41.0 – 2026-12-23
- Year change 2027: Flanders' network kWh price is now read from the regulator's own workbook, like the capacity tariff - each year's price is used from 1 January by itself (2027 is already out)
- Year change 2027: the Netherlands gets a reminder in "Check settings" that net metering ends and the energy tax changes on 1 January - check your surcharge and feed-in price
- Romania's VAT corrected to 21 %
- Live energy flow: this month's capacity peak is shown under the flow when you have a capacity tariff (#320)
- Flanders: the capacity tariff text now says you always pay for at least 2.5 kW, instead of "under 2.5 kW is free" (#320)
- "Your plan vs Energy Pilot": after a price change the card stays and says when the comparison starts again, instead of disappearing (#306)
- Battery balancing: when the battery hasn't been full for 14 days, the plan now charges it to 100 % by morning instead of only allowing it (#324)
- Fronius: grid, house, battery, solar and battery level are found by their own sensor names first, power factor is never taken for a power, and the setup check flags sensors that look swapped (#323)
- Weather in the energy flow: the same soft rain and snow as the dashboard, drawn on one canvas, smooth while scrolling

## 1.40.0 – 2026-12-23
- Self-test: when the battery power sensor stands completely still the whole test, it says so - it is a limit or a reference value, not a measurement - instead of only "no reaction" (#322)
- Setup check: a battery power that stays on the same value (not 0) for hours is flagged, with a button to fix it (#322)
- Sensors: limits, references and setpoints (Referenz, Grenzwert, Begrenzung, Limit …) are no longer offered as a power (#322)
- Denmark: the tariff fields show the grid company's own tariffs that Energy Pilot fetches (summer and winter by date), and say so. Typed your own? One tap goes back to the grid company's (#318)

## 1.39.0 – 2026-12-23
- Plan: energy kept in the battery for after the plan counts a little less than energy used now - on flat prices a full battery was held all evening while the house bought at the day's top price (#319, #223)
- Sofar ME / ZCS: while holding, the parked time windows stay put for hours instead of moving every quarter - the inverter no longer flicks between Time and Auto (#319)
- Cheapest hours: also the cheapest hour within the next 12 hours, when the three cheapest are further off (#319)
- Car: a charger with start and stop buttons but no switch (NexBlue Modbus TCP and others) is started and stopped by its buttons - no template switch needed (#318)
- Car: a chosen charger switch that no longer exists in Home Assistant is forgotten, and the charger's own controls are found again (#318)
- Self-test: a forced charge or sale is never "fixed" into the inverter's everyday mode - a Sigenergy only looked charged because the sun did it (#316)
- Get help: the button now says "Send to the developer" and what it does; saving the diagnostics file is a small link that says it is only saved on your device
- Diagnostics: the battery's own controls (modes, limits, switches) are included

## 1.38.0 – 2026-12-23
- Sofar (Solarman): Passive is set first, with a moment to settle, before the power block - a G3 in Self Use refused the block and the battery didn't charge. The block is never split into single writes anymore, which a G3 refuses too (#298)
- Car: a cable lock chosen as the plug (NexBlue's "Cable lock state") is read right - a locked cable means the car is plugged in (#314)
- Car: a charger's lifetime meter chosen as the session no longer shows as one charge - only what was charged since the car was plugged in (#314)

## 1.37.0 – 2026-12-22
- Zendure RestAPI: its own profile, found by itself - normal is smart matching, hold is standby, charge and sell use manual power. Batteries in a cluster are steered through the cluster, once (#312, #146)
- Plan: with two cars or more, each car has its own colour and name in the plan graph (#274)
- Self-test: a car without any power sensor is judged on your meters, so a start covered by the home battery is still seen (#313)
- Get help: waits longer and tries once more on a slow line, and the diagnostics now show charger 2 and 3 and each car's own sensors

## 1.36.0 – 2026-12-22
- Battery: a "Round-trip efficiency" field - your own number wins over the learned one - and "Measure again" to forget the learned one, for example after fixing a sensor's sign (#207)
- Flanders: once your Fluvius area is known, the grid's kWh price and the federal excise are filled in by themselves (official 2026 numbers), so you only type your supplier's part (#306)
- Prices: a switch for when you typed the surcharge and the transport with VAT included, as on your bill - Energy Pilot takes the VAT out (#306)
- "Next car charge" in Home Assistant shows the first car's own next charge, not charger 2's (#274) - with companion 1.13.0

## 1.35.0 – 2026-12-22
- Self-test: a charger whose power a relay cuts (go-e behind a contactor) counts as stopped when its power sensor goes away or freezes, and a second charger without a power sensor is judged by the jump on the grid meter (#308)
- Power tariff: rules that count only on weekdays now leave out public holidays and holiday eves (julafton, nyårsafton, midsommarafton in Sweden), worked out offline for your country (#307)
- Price settings: "Taxes and surcharge per kWh" in Dutch, French, German, Swedish and Norwegian, and the hints say to write whole euros or kroner, not cents - with how a factor per MWh in cents is written (#306)
- Arrange cards: large screens keep their own order and hidden cards, phones theirs (#296)
- Learning: the days of house and sun data count from the first day, instead of showing 0 until a full week was in (#279)
- Phone app: when Energy Pilot's integration isn't set up in Home Assistant yet, the card says so and how, instead of making links that can't open (#309)
- Card: switches, choices and bars follow the Dash Pilot design or your Home Assistant theme

## 1.34.0 – 2026-12-22
- Card, "My bill": with more than one battery, the battery tile shows all of them together, weighted by size like the plan, instead of only the first (#119)
- Card, "My bill": "Sun today" and "Use today" now say "(expected)" - they are the whole day, so far plus the forecast (#119)
- Card: a saving just below zero shows as 0,00, never -0,00 (#119)

## 1.33.0 – 2026-12-22
- Calm charging: a battery whose charge power Energy Pilot sets now shares a charge from the grid over the cheap quarters at a low, steady power, instead of a few quarters at full power - easier on the battery and costs next to nothing; a clearly cheaper quarter still gets the most, and a battery that can only be switched on and off charges as before (#279)
- Card: new view "My bill" - the price now in green, yellow or red, the cheapest time, the sun today, the battery and the house's use today, with what the house has cost today, this month so far and the whole month expected (#300)
- "Your plan vs Energy Pilot" explains how each day is counted: the grid bill plus the battery's change over the day, so it can differ from your meter (#223)

## 1.32.0 – 2026-12-22
- Quarter-hour prices: Energy Pilot asks once on the Now page whether your supplier bills per quarter hour or per hour, so the plan weighs the price you really pay - a home billed by the hour saw the battery held in a quarter that was worth using (#297)
- "Sun only" with a myenergi Zappi: the charger is put on Eco+ and charges on the surplus alone - it was switched to Fast, which took the full power and bought the rest or emptied the house battery (#268)
- "Sun only": the plan counts only the sun's surplus for the car, never a purchase (#268)

## 1.31.1 – 2026-12-22
- Sofar (Solarman): the grid power and the battery's minimum and maximum are written together in one Modbus block - a Sofar G3 refuses them one by one and fell back to Self Use (#298)
- Own profile: an input_number or input_select is set to its value - it was sent "turn on", which does nothing (#298)
- "Would charge - compared" is worked out again when the charger's power is changed while the car is plugged in - it kept the old power (#274)

## 1.31.0 – 2026-12-21
- Wide screens: the cards on the Now page flow into the free space like a dashboard, each only as tall as it needs - no more big gaps under the house picture, and the Support button stays with the bill card (#119, #296)
- A car without a level sensor: "At most per charge" is never more than the car's battery - a 60 kWh car with the slider at 100 waited for 100 kWh and wasn't ready in time (#297)
- Extra chargers learn what they really give from their power meter, like the first one - a 3.7 kW car behind a charger with no power set was planned at 7.4 kW and got too few quarters (#274)

## 1.30.0 – 2026-12-21
- Wide screens: on the Now page the house spans two columns with the first cards beside it, and the rest continue underneath over the whole width - no more one narrow column of cards next to an empty one (#119, #296)

## 1.29.1 – 2026-12-21
- Huawei: the power meter counts selling as plus - without a house sensor, buying showed as selling (#203)
- SolPlanet: selling sets the lowest level down to what may be sold first - after a hold or a charge the battery wasn't allowed to discharge at all (#293)

## 1.29.0 – 2026-12-21
- Hanchu ESS (hanchuess): new profile - Self-consumption for normal and hold, User-defined with a charge or discharge slot from now for charging and selling, and "Confirm write" after each change (#286)
- Capacity tariff: when the house suddenly uses far more than planned (a sauna) while the battery covers it, the battery gives what the plan meant, or what keeps the grid under the month's peak - so it isn't emptied in an hour (#279)
- Self-test: every charger is tested, each result with its car's name (#274)
- Self-test on SolPlanet: selling works out the output from the house as it is right then and tries no other modes - about 5 minutes instead of 30, and no charging during the selling test (#283, #289)
- Sigenergy: starts with the battery power counting charging as minus, as three homes found (#290)
- Phone link: when Home Assistant has no address from outside, the copied link starts with its own address, so it opens at home (#279)

## 1.28.0 – 2026-12-21
- Faster on small machines: the plan is worked out in the background, so Settings, the companion and the controls answer at once. Saving a setting answers straight away, and Settings opens faster (#216)
- Two cars: every car gets the same big card - its level in the ring, today's charging and price, "Ready at" and the "Charge now" button. Without a car picked, the main card takes its name from the car its level comes from (#274)
- SolPlanet: selling sets Schedule Output Power to the house's use plus the sale, so the sale reaches the grid (#287)
- Self-test: when the battery discharges but the inverter sells nothing, the selling step stops after one try instead of trying five other modes for half an hour (#287)

## 1.27.0 – 2026-12-21
- Two cars: each car's card has its own name (the car's, e.g. "Polestar 4") and its own charging graph with only its own quarters, and the Plan shows which car charges in each hour and when (#274)
- Capacity tariff: a grid charge is turned down to stay just under the month's peak - it no longer goes over it and gets answered by discharging, so the charge is steady. After a peak the battery stops covering the house as soon as it is clearly back under (#279)
- SolPlanet: selling in the owner's own working order - the schedule cleared, Schedule Output Power set, the discharge slot, then Custom mode (#277)
- Self-test: says so when "Sell from the battery" is off instead of leaving the step out, and NexBlue gets the longer wait also when its switch is chosen by hand (#277)

## 1.26.0 – 2026-12-21
- Car and charger: "Relay in front of the charger" - a charger powered through a relay or contactor (a Shelly) gets its power first; Energy Pilot waits until the charger is online, then sets the current and starts it. When it stops, the charger is stopped and then the relay turned off (#274)
- Growatt TL-XH (SolaX Modbus): its "Allow Grid Charge" is found under its newer name, and a "charge stop SOC" the inverter refuses is left out - Energy Pilot ends the charge at the target itself. The time slot profile is now picked over VPP controls that don't answer (#282)
- SolPlanet: selling is sent to the schedule sensor, the way the integration's own guide does it (#277)
- Settings open at once and read everything side by side - on a small machine it took 4-5 seconds before anything happened. Saving shows at once that it is working (#216)

## 1.25.6 – 2026-12-20
- Self-test: never tries other modes behind a Huawei EMMA, and never "third party dispatch", "fully fed to grid" or the like for any brand - a test had cut the battery off and stored a fix that would send everything to the grid; such a stored fix is never used (#278, #280)
- Capacity tariff: over a peak the battery only covers what goes over it - the grid stays just under the month's peak, and the rest of the battery is kept for later (#279)
- Two cars, one at a time: the faster charger gets the cheapest quarters in "Would charge", the slower car around it - whichever was plugged in first (#274)
- Self-test: chargers read from a cloud (NexBlue, Easee, Zaptec …) get more time to show that they started (#277)

## 1.25.5 – 2026-12-20
- SolPlanet: selling from the battery through calvinbui's Solplanet integration - one discharge slot from now at the planned power in "Custom mode", ending by itself after 2 hours (#277)

## 1.25.4 – 2026-12-20
- Capacity tariff: the peak is looked at every 10 seconds, not only at the plan's round every 5 minutes - a short peak (a sauna) is met by the battery at once (#275)

## 1.25.3 – 2026-12-20
- Huawei behind an EMMA: charged and held by the EMMA's own TOU plan, as the Huawei integration says to - one charge period for the plan's charging block (today only, it ends by itself), hold with no period now, normal on "Maximum self consumption". The owner's own limits (the grid-charge cap, the cut-off) are kept and the sun may charge on top (#278). Should the integration refuse the TOU, a timed charge is used instead

## 1.25.2 – 2026-12-20
- Huawei behind an EMMA: the battery charges for 20 minutes at a time, renewed while the plan charges - the inverter's own timer ends it, also when the EMMA doesn't take "stop" (#278). Should a newer Huawei integration refuse it, Energy Pilot charges by the EMMA's own TOU periods instead. The self-test charges for 3 minutes and waits for it to end

## 1.25.1 – 2026-12-20
- SolPlanet: charging by "Reserve power mode" with the battery's SOC min at the target, using only the battery's own settings - the schedule services aren't in every version of the integration, and the self-test went looking on the inverter's device (#277)

## 1.25.0 – 2026-12-20
- Capacity tariff: when the house nears the month's peak (a sauna, an oven), the battery steps in at once and covers the house, also while the plan holds or charges it - and for a few minutes after (#275)
- New "Reserve for peaks": the plan never uses the battery below it, so there is always power left to shave a peak (#275)
- Huawei behind an EMMA: the EMMA's "Maximum self consumption" is recognised, so the self-test charges from the grid again (#273)
- Stop selling at negative prices: a Huawei inverter is found also with entity names in another language (#275)
- Holidays: days when the house used almost nothing are left out of what the house forecast learns, so the first week back isn't planned too low
- Sigenergy: the DC charger is supported, and the AC charger works whatever the device is called
- Self-test: a car's door lock is no longer taken for a locked charger (#274), and SolPlanet gets more time per step (#277)
- A battery at its minimum says so, instead of "Saving the power for later" (#119)

## 1.24.0 – 2026-12-20
- Belgium: pick your dynamic supply deal from the VREG list - Energy Pilot uses its own formula on the market price, with your transport and levies on top (#275)
- An EPEX Spot price sensor is taken as the bare market price: transport, levies, VAT and the market price factor are now added to it, as with Energy Pilot's own spot prices - before, the buy price looked too cheap (#275)
- New: SolPlanet / AISWEI through the Solplanet integration - charging and selling by the battery's own schedule, hold by its minimum level (#198)
- Zendure and SolPlanet homes are no longer given the off-grid inverter profile by mistake (#200)

## 1.23.0 – 2026-12-20
- Huawei behind an EMMA: only "charge to a level" and "stop" are sent, as the Huawei integration supports - no working mode, limits or grid-charge settings beside the EMMA, which could leave the inverter stuck in a forced charge (#269, #271, #273). Hold is the EMMA's own self-consumption, selling from the battery is off, and the battery isn't charged unless the EMMA is on "Maximum self-consumption"
- Feed-in price: the sensor list shows price sensors (also ENTSO-e/EPEX) and no longer power sensors (#275)
- Two cars, one at a time: "Would charge" shows how long each car charges inside its window, so overlapping windows don't look like charging together (#274)

## 1.22.1 – 2026-12-20
- New: Charge Amps chargers (Halo, Aura) through the Charge Amps integration - start, stop and set the current

## 1.22.0 – 2026-12-20
- New: Ferroamp EnergyHub (through the ha-ferroamp integration) - charge, discharge, hold and back to normal
- Huawei: the battery commands always go to the Batteries device, also when another device (the EMMA) is picked as the control device (#270)
- The headline says "The car charges from the sun" when the sun covers the car, not "from the grid" (#268)
- Settings check: no "no sale price" note when your sale deal brings its own prices (Strømligning, the Belgian deals, your own tariff plan)

## 1.21.3 – 2026-12-20
- Fix: a charger or inverter set up and tested right away failed with "no controls" - the self-test now looks for the controls first (#267)

## 1.21.2 – 2026-12-20
- Fix: when several profiles fit the same integration, the one that has the most of its controls now wins - a Growatt with VPP controls on SolaX Modbus got the time-slot profile and missed "allow grid charge" (#266)

## 1.21.1 – 2026-12-20
- Fix: the inverter's own charge and discharge limits (a Sungrow at 10600 W) were never remembered, so "back to normal" and the self-test still wrote the 3 kW guess. Now they're kept, and the self-test puts back exactly what the inverter had before it started (#265)

## 1.21.0 – 2026-12-20
- Two cars that charge alike are told apart: the car whose own battery level starts to rise after it's plugged in is the one in the charger - not a car that was already charging somewhere else, and only as much as the charger really gave
- While it isn't sure which car is plugged in, it asks the cars' integrations for a fresh level after 5 and 15 minutes (it never wakes a car)
- New profile: Zendure SolarFlow (2400 AC, 4000 Mix Pro …) with local force-mode controls (#146)
- A profile Energy Pilot picked itself that misses some controls is swapped for one that has them all, and the app says so; a profile you chose yourself is left, with the better one suggested

## 1.20.0 – 2026-12-19
- When the battery's power isn't filled in, "back to normal" writes the inverter's own charge and discharge limits as you had them (a Sungrow at 10600 W) instead of a guess of 3 kW - Sungrow, Victron, Huawei, Sigen, GivEnergy, EcoFlow, Sofar and SolarEdge (#263)
- Intelligent Octopus Go: a car charging is counted as Octopus' cheap slot even when its sensors in Home Assistant hear of it late - only a bump charge, smart charging turned off or the charger's own max charge is the peak rate (#259)
- Tesla Powerwall: when the self-test moves the hold to Time-Based Control, it says the Tesla app's "can't get tariff" warning is expected (#261)

## 1.19.1 – 2026-12-19
- After an update or restart in the middle of a charge, a setting changed just as Energy Pilot started (Growatt's grid charge switched off) is seen and written again - the battery no longer stays uncharged

## 1.19.0 – 2026-12-19
- Tomorrow's prices outside Denmark: when energy-charts.info has no prices for tomorrow after 13:00, they are fetched from Nord Pool - so tomorrow isn't planned on estimates
- A power tariff: a small reserve stays in the battery until the last of the hours it covers, so a house that uses a little more than forecast doesn't push the peak up
- A car charged from the grid while the battery stays out of it (Victron, Huawei and others with one battery): the battery keeps covering the house, it no longer stands still while the car charges
- Solinteg: the inverter's lowest level is read from its on-grid minimum, the peak shaving settings are no longer taken for it

## 1.18.0 – 2026-12-18
- Chargers with a status list instead of a plug sensor are found and work: "free" means no car (TOPAC EVE01 via Shelly), OCPP's "Status Connector" can be picked as the plug, and a short "unavailable" keeps the last state for up to 15 minutes
- "Charge now" is no longer blocked by a plug no sensor tells about, and "Things to check" says so when the car is in control without a plug sensor
- A car charged by its own timer (BYD): the start time is written once, a couple of minutes ahead, instead of being moved to "now" every minute - so the car really starts
- A car with no charger power sensor: its own "charging" sensor and the charger's set power keep the car out of the house's use, so the battery doesn't feed it
- A battery level of 0 % read while the inverter's connection comes back is no longer taken as real
- An early warning when the car charges slower than planned and won't be ready - not only at the end
- Settings show what each chosen sensor reads right now, and a car's own charging power is offered first
- Marstek Venus on the Local API without a Marstek meter: "Energy Pilot covers the house" runs it in passive mode with the power Energy Pilot works out
- The plan sensor has a forecast attribute: level, battery, grid, house, sun and price for the next 24 hours, slot by slot
- "Last full" shows each battery on its own
- The self-test no longer reports SolaX Gen3's export amount as a setting it couldn't put back

## 1.17.22 – 2026-12-18
- "Stop charging" on the car card while the car charges by plan: it stays stopped until the car is unplugged, or until "Resume the plan"
- "Charge once" for the home battery (Settings → battery targets): a % and a time, filled in the cheapest hours before then

## 1.17.21 – 2026-12-17
- Only what your home has: sensors that aren't found or chosen are folded under "More sensors (optional)", the negative-price stop is hidden without solar, the power tariff row only shows where there is one (or once filled in)
- Never hidden by mistake: battery settings stay with only a power sensor, and battery, car and solar settings stay while a chosen sensor is away
- A small "Support" button under the savings once Energy Pilot has saved you something this month

## 1.17.20 – 2026-12-17
- Stop selling at negative prices: the owner's own setting is kept until the inverter shows it again - only rounds where it answers count, so a lost connection no longer leaves selling off (#190)
- Deye (Solarman): the battery's selling power is set in the Time of Use programmes, the export limit stays open - selling from the battery no longer caps the sun's surplus (#190)
- Intelligent Octopus Go: a second car that isn't Octopus' is charged by Energy Pilot again; only Octopus' own car is left to Octopus (#252)

## 1.17.19 – 2026-12-17
- Zonneplan: its newer price format ("start_date", the price inside "amount") is read again - the coming prices were flat at the current one (#253)

## 1.17.18 – 2026-12-17
- Spot prices: when energy-charts.info doesn't answer, they come from Nord Pool's own data (Nordic, Baltic, DE, NL, BE, AT, FR, PL) - no more empty prices after a restart while it's down (#251)

## 1.17.17 – 2026-12-17
- Self-test: each setting is put back on its own and within its control's limits - one the control won't take (SolaX' 6553.5, the register's "not set") no longer keeps the rest from going back (#249)

## 1.17.16 – 2026-12-17
- Monta: its start/stop switch is offered under Settings → Car - its name has no charging word, so it wasn't listed (#248)

## 1.17.15 – 2026-12-17
- Settings check: the import limit that stops cheap charging has an "It's on purpose" button - for a limit from the contract, not the main fuse. Hidden until the limit is changed (#247)
- Fox ESS cloud: the grid's "feedin_power" (no underscore) is found next to "grid_consumption_power", so selling is seen without a template of one's own (#246)
- A charger without a plug sensor of its own, where every car has the same one (SmartEVSE's "Car connected"): that one tells for the charger - it no longer counts as always plugged in, planning and starting the charger with no car (#245)
- A select whose options are shorter than the profile's ("stop"/"charge"/"discharge" for "Stop (default)"/"Forced discharge", a Sungrow integration): the option inside the profile's one is used, so the inverter no longer refuses it (#244)
- EDF Tempo: taken by itself when the Tarif EDF integration is there, and a Tempo price sensor picked wins over "Spot" - it was passed over, and the current price was the market's (#228)
- The price forecast's history is started again when the price scale changes: hours saved in cents before the scale was put right showed "± 6.34 €/kWh" for weeks (#223)
- The end value the nightly tuning learns can lower what a kWh left at the plan's end is worth, never lift it above refilling it - the plan bought from the grid only to keep it until the end (#223)

## 1.17.14 – 2026-12-17
- "Something else is steering the battery" is only counted when a value Energy Pilot wrote first held and was then changed. A value the inverter never took (rounded, refused, its own limit) made it step aside on a Huawei that nothing else steered (#243)
- When it steps aside, it notes which setting changed, what it wrote and what the setting showed - it's in the report (#243)
- A charger's power meter that lags behind (a myenergi Zappi read through its cloud) showing 0 while the car still charges: the car's power is taken from the grid meter instead. The fuse guard took the car's own power for the house's and stopped it (#241)

## 1.17.13 – 2026-12-17
- "Last full (100 %)" with more than one battery: each battery counts on its own, and it resets when every one of them has been at 99 % or more. Only their level together was seen, so one battery full and the other lower never counted (#192)
- Settings: a hint under the battery's power: use its AC power (at the socket), not the DC value from its BMS - or the efficiency looks too good and the house's use too high (#192)

## 1.17.12 – 2026-12-17
- Car and house battery charging from the grid in the same hours: the battery now gives way to the car under the fuse. A car that can only be switched on or off (a Zappi) was stopped by the fuse guard, the battery took the room, and the car stopped and started all night (#241)
- A car just told to charge gets its room kept for up to 3 minutes, so the battery doesn't fill the fuse before the car starts drawing (#241)
- "No internet" is only said when the connection itself fails for more than one source. One site that was down or busy for a moment (weather or spot prices) was enough before (#242)

## 1.17.11 – 2026-12-16
- Sigenergy: the battery's charge and discharge limits are found by their newer names too ("Plant Max Charging/Discharging Limit", without "ESS"). They weren't found, so hold didn't set discharging to 0 (#239)
- Self-test: a control that is unavailable for a moment (Sigenergy's Remote EMS after a mode change) is waited for, up to a minute, before the step is sent. It was called "offline" (#239)

## 1.17.10 – 2026-12-16
- "Your plan vs Energy Pilot": each day has a ✕ to leave it out, for a setup day with wrong settings. It's shown crossed out and not counted, ↺ counts it again, and nothing learned is lost (#191)
- The battery's starting round trip is now from the socket and back: LFP 88 % (was the cells' 95 %), NMC 86 %, sodium 85 %, lead 78 %. Starting too high made buying and selling look profitable when it loses money. Once the real value is measured, that one is used as before (#191)

## 1.17.9 – 2026-12-16
- Deye SUN-EVSE11K01/22K01 charger: started, set and stopped through ha-solarman's own charger profile (deye_evse.yaml). Its charging power limit is set in watts for the current on three phases, and 0 stops it. Only that limit on the charger is touched, and a charger without it works as before (#190)

## 1.17.8 – 2026-12-16
- Growatt MIN/MOD TL-XH through SolaX Modbus without VPP: a new profile that runs the battery through time slot 1 – Battery First holds (the sun still charges) and charges from the grid to the target, Load First is normal. Choose "Growatt TL-XH (SolaX Modbus)" under Inverter control (#234, #236)

## 1.17.7 – 2026-12-16
- OCPP chargers: the car's power is now the power the car takes. It could pick "Power Active Export", which is always 0, so the car's charging looked like the house using it, and the main fuse guard stopped the charge early (#235)
- "The meters don't add up" now shows which sensors it means – sun, grid, house and battery – and a dash for one that isn't chosen (#235)
- README: Fronius added to the brands

## 1.17.6 – 2026-12-16
- Sungrow: hold now lets the sun charge the battery. It used Forced mode + Stop, which froze the battery, so the sun's surplus was sold. Hold is now self-consumption with the discharge limit at its minimum, as mkaiser's own "no battery discharge" scene. Forced mode + Stop is only used when you choose to sell the sun (#230)
- Fronius GEN24/Tauro/Verto: a new profile for Home Assistant's own Fronius integration with "Inverter control via Modbus" turned on. Charges, holds, sells and runs normally through the battery charge and discharge limits and grid charging, in English and German (#186)
- Sigenergy: the control mode is written once Remote EMS has made it appear. It was written straight after turning Remote EMS on, while still unavailable, and the self-test said "offline" (#189)
- Victron: a Home Assistant restart no longer looks like something else steering the battery. Controls that are unavailable or unknown for a moment don't count as changed (#145)
- Huawei: the battery's energy counters come from one device. The SCharger's own "total charged energy" was taken as the battery's, so the efficiency was never verified (#223)
- Dashboard card: the House bubble shows the house's use when there is no house sensor, worked out as the app does, leaving a watched battery's charging out (#119)

## 1.17.5 – 2026-12-16
- Battery: a new line "Last full (100 %)" under what Energy Pilot has learned shows how many days since the battery was last full, and when the next full charge to balance the cells is due (#229)
- Price: a ready-made "EDF HP/HC (FR)" template under Own tariff, with the off-peak hours at 22:00–06:00 and EDF's regulated prices. Check the hours and prices on your bill (#228)

## 1.17.4 – 2026-12-15
- Huawei: the battery is controlled again when its settings sit on the Inverter device. The forcible charge and discharge went to the Inverter and were refused ("Could not retrieve Huawei Solar device"); they now always go to the Batteries device (#225)

## 1.17.3 – 2026-12-15
- A car with its own charge timer and no charger to control (a BYD with "schedule on", a start and an end time): Energy Pilot picks the cheapest unbroken window that fills the car before you need it, writes its start and end time and keeps the schedule on. It never turns the schedule off (the car would charge at once), moves the times at most every 30 minutes and never just before or during the charge, and puts your own times back when it lets go (#145)
- Dashboard card: a car counted in the house's own meter (a Clever charger) is taken out of the house, as in the app – the grid now flows to the car there too (#224)

## 1.17.2 – 2026-12-15
- A watched battery charging (a Homevolt run by Tibber) is no longer covered by your own batteries: its charging showed on the meter like house use, so they discharged into it – battery to battery, with losses on both sides. Following the house, they now leave its charging out; a battery that follows the meter by itself holds while it would feed it (#119)

## 1.17.1 – 2026-12-15
- SolaX Gen3: "Test your system" puts all your settings back again. It set the inverter's lock back to "Locked" first, so the inverter ignored the rest (charge times, mode, grid charge). Now it unlocks first and leaves the lock to the inverter, which locks again by itself (#173)

## 1.17.0 – 2026-12-15
- The battery is used in the dear hours again: energy left at the end of the plan was valued at what refilling it costs – with a battery that loses a lot (~85 % round trip) that came out above what a kWh saves when used, so the plan held all day and even charged at night just to keep it full. Now it's never valued above what it saves in a dear hour, after losses and wear (#184, #222, #119)
- Huawei: the efficiency is measured again – a daily "charged today" paired with a lifetime "total discharged" in the Energy dashboard never verified; the integration's own total counters are now used, also when they sit on the EMMA and the level on the Batteries device. The forcible charge and discharge always go to the Batteries device, whichever sensor gives the level (#223)
- Car charges from plug-in to unplug: "What it cost – 30 days" keeps a smart charge's pauses as one charge, shows each one's start and end time and average price per kWh, the car's total this month, and everything can be downloaded as CSV. About a year is kept (#183)
- "Car first" now also counts at the import limit and the main fuse per phase: the house battery's grid charging gives way to the car instead of holding it back (#171)
- Sigenergy: the battery minimum can be set down to 0 % (full depth of discharge). A minimum of 0 % was also read as "not set" (#220)

## 1.16.9 – 2026-12-15
- EDF Tempo: the night keeps its price over midnight – a Tempo colour once announced is remembered, so the hours until 06:00 aren't left without a price when the integration moves its days on (or has no "yesterday"). The car no longer stops charging at midnight for want of a plan (#215)

## 1.16.8 – 2026-12-14
- Polish: the app, the dashboard cards, the Home Assistant integration and the messages are now in Polish too – it follows Home Assistant's (or the browser's) language
- Stop selling at a negative price now works on Huawei too: it has no export-limit setting in Home Assistant, so Energy Pilot uses the Huawei Solar integration's own active power control (0 W to the grid, and back after) on the inverter. Found by itself (#219)

## 1.16.7 – 2026-12-14
- Smoother scenes on slower phones, looking and moving the same: the lines that show are kept instead of looked up every frame, a scene out of sight (scrolled away) rests, the lines pause while you type and go on where they were, the scene is painted on its own, and a new decision no longer restarts it (#216)

## 1.16.6 – 2026-12-14
- Adding a car: what you type or pick is kept at once – before, a second field changed while the first was still saving was lost, so it could take several tries on a slower computer (#216)
- Faster on small computers: outside the front page (and a running test) the app asks for news every 12 s instead of every 4 s, and the bigger answers are sent compressed (#216)
- Opening the app: the page (about 1 MB) is compressed once and only sent again when it has changed, and the scene pictures are kept by the browser (#216)
- The diagnostics show how long the heavy parts take on your computer, so a slow app can be fixed where it really is slow (#216)

## 1.16.5 – 2026-12-14
- SolaX Gen2/Gen3: holding sets the battery's minimum at its level, not 1 % above it – a G3 under its own minimum goes idle and runs the house from the grid (#214)

## 1.16.4 – 2026-12-14
- The car's own charge limit: a car that stops at its own limit (a Škoda at 80 %) is raised to Energy Pilot's target while it's plugged in, and your own limit is put back when it's unplugged. Found by itself on the car's device (#171)

## 1.16.3 – 2026-12-14
- SolaX Gen2/Gen3: Energy Pilot unlocks the inverter before each change – a locked one ignored every setting, so the self-test failed and couldn't put your own settings back (#214)

## 1.16.2 – 2026-12-14
- Safety: a battery that falls below its minimum is now charged back from the grid to just above it, and the app warns while it does – before, it was held as if at the minimum and could run empty (#179)
- The self-test never keeps a day-of-the-week option as a fix (Deye time-of-use "Week" → "Week -Wednesday"), and one already kept is no longer used (#179)
- Intelligent Octopus Go: while the car charges in an Octopus slot, "Price now", the plan and your savings use the cheap rate for the whole house, also when the price sensor still shows the peak (#204, #196)
- A car Energy Pilot doesn't control (Octopus' car) now also holds the battery when there's no plan, e.g. when the battery level sensor is unavailable (#213)
- Solinteg: the power target is sent in 0.1 kW steps, as the inverter keeps it, so no more "something else changes the battery settings" warning (#207)
- Another battery planner steering too is now warned about in Shadow as well, and named in the self-test when a battery step fails (#212)
- FoxESS H3 Pro/Smart: the self-test's explanation of the known force-charge bug in the FoxESS integration is corrected – it happens day and night (#208)
- Battery minimum: − and + buttons beside the slider, to set it to the exact percent on a phone (#206)
- No "can't see the battery level" warning when you've said you have no battery (#180)
- "Your plan vs Energy Pilot" counts again from the next day after you change the battery, prices or selling – the setup days no longer count (#178)

## 1.16.1 – 2026-12-13

- Nature: the picture is now as tall as Future and Realistic, so "Price now" and "Home today" fit below it on a phone (#202)

## 1.16.0 – 2026-12-13

- New profile: Indevolt (Home Assistant's own Indevolt integration, BK1600/SolidFlex) – self-consumption, standby, charging and discharging at a set power, also with localized entity names (#176)
- Sungrow (mkaiser's Modbus package): the battery's direction is right from the start (discharging is positive there), so the self-test no longer reads a discharge as charging; an empty battery in low-SoC standby is reported as skipped, not failed (#177)
- HomeWizard: a P1 meter's or an Energy Socket's switches are no longer taken as battery controls; a Plug-In Battery whose mode select is switched off in Home Assistant gets a message saying which entity to enable (#174)
- Sigenergy: the message about Remote EMS also knows the newer ESS limit names

## 1.15.2 – 2026-12-13

- Nature: the light in the battery's cable now runs the right way – from the battery to the inverter and on into the house while it discharges, the other way while it charges

## 1.15.1 – 2026-12-13

- Intelligent Octopus Go: Energy Pilot no longer makes its own charging plan for a car Octopus runs – that plan made the battery hold through the evening peak although the car drew nothing. The battery now only holds while the car really charges (#200)
- A power meter on the car's circuit (a Shelly EM) is no longer taken for the charger: the charger's own integration is used for its controls, so they aren't lost

## 1.15.0 – 2026-12-13

- Pick the battery's own temperature and the temperature where it stands (a cabinet, a garage) under What you have → Battery; both show on the battery card and the plan uses them for slower charging in the cold (#198)
- New: battery heater. Add the heater of a battery that stands in the cold: Energy Pilot warms the battery in the cheapest time just before a planned charge when it is below 5 °C, learns how long that takes, and switches it off when the charge starts. It never switches off a heater your own thermostat turned on
- GivEnergy Local with the battery read through another integration (Predbat's sensors): the timed charge is sent to the inverter's device – it was sent without one and never charged (#197)

## 1.14.0 – 2026-12-13

- Impossible battery readings are ignored: a level that jumps further than the battery could move, a sudden 0 % or a wild power reading no longer reaches the plan – the last good value stands in for a while
- Energy Pilot notices when something else steers a battery it controls (an automation, the inverter's own schedule or another app): it puts the battery back to your own settings once, then only follows it so the two don't fight, and tells you – with a button to take control back. It takes over again by itself 48 hours after the last sign
- Safer sell stop at negative prices: at most 6 starts a day, short gaps are bridged, and the first time it checks that export really stops – if this inverter doesn't, it puts the setting back and tells you

## 1.13.4 – 2026-12-13

- A battery whose level can't be read is held (or given 0 W when following the house) instead of keeping its last order – a forced discharge could stay on for minutes (#119)
- After a Home Assistant restart, every controlled battery gets its planned mode written again as soon as it is back; a failed write is retried after 5 minutes instead of 30
- With several batteries, one dropping out for a moment no longer makes the level unknown: its last level counts for up to 10 minutes
- A follow-only battery is counted in the balance check, so it no longer raises a warning or a sensor "fix"

## 1.13.3 – 2026-12-13

- Intelligent Octopus Go is recognised by its newer tariff codes too ("IOG"): Energy Pilot leaves the car to Octopus and the charger, instead of setting the charger to charge at once (#194)

## 1.13.2 – 2026-12-13

- The 1.13.1 scene fixes now reach every browser and the dashboard card – before, a stored copy of the old scenes could stay in use

## 1.13.1 – 2026-12-13

- Holographic: the cables are bright again, as before 1.13.0 – the battery level and the flow animation stay
- Nature: power from the grid now runs straight into the house; the cable down to the inverter only lights when the grid charges the battery or the car, or when you sell, and the house cable only shows sun and battery

## 1.13.0 – 2026-12-13

- Realistic and Nature now show real cables – a service line, conduits on the wall, the charger's feed and the charge cable – with a soft light gliding inside them when power flows, coloured by where it comes from. Idle cables are just cables
- Holographic: the battery in the picture shows its real level, with a light wave moving up while it charges and down while it discharges; the flows show more clearly how much power runs and which way
- Calmer flow animation in all designs
- Works on every screen: on tablets, laptops and desktops the scene is wide and sits beside the other cards, and the dashboard card picks a tall or wide scene by itself (wide needs companion 1.10.1)

## 1.12.1 – 2026-12-13

- Intelligent Octopus Go: found by itself from your Octopus tariff. Octopus and the charger charge the car in their own cheap slots, so Energy Pilot no longer pauses or forces the charger – a charger it had paused is put back on smart charging. The battery holds while the car charges. You can still let Energy Pilot control the car on purpose

## 1.12.0 – 2026-12-12

- The dashboard card can show the new designs too: Holographic, Realistic or Nature, with the power flowing as soft light through the cables, the real sky and weather, and live numbers. Pick the design in the card's settings – Standard stays the default
- Needs companion 1.10.0 – with an older one the card simply shows Standard

## 1.11.3 – 2026-12-12

- "The car doesn't charge from the home battery" now says when it can't work yet: with the battery still in Shadow, Energy Pilot steers nothing – the setting shows a warning until the battery is set to Control

## 1.11.2 – 2026-12-12

- "Car not from the battery" (and a car on a charger Energy Pilot doesn't control): the battery holds within a minute of the car starting to charge – before, it could take up to 5 minutes, and the battery gave its power to the car meanwhile

## 1.11.1 – 2026-12-12

- Car: a leaving time Energy Pilot only learned (like "Saturdays about 16:20") no longer makes it charge in peak hours – it could charge at full power in expensive hours to be ready by a time you never set. Only a time you set yourself can do that

## 1.11.0 – 2026-12-12

- New look for the live view: pick Holographic, Realistic or Nature in Settings (Standard stays the default). Power flows as soft light through the cables painted into the scene – right through the charge cable into the car
- The light is coloured by where the power comes from: warm amber for the sun, blue for the grid, lilac for the battery – mixed power gets a mixed colour
- The scenes follow the real sky and weather (sun, moon, clouds, rain, snow, fog), show what is running in the house, and fit homes without a car or a battery
- The whole app takes on the colours of the chosen design
- A watched battery's circle gets a grey ring showing its level

## 1.10.6 – 2026-12-12

- A watched battery's circle shows its power big, like the other circles, with its level next to its name – in the app and the dashboard card
- Battery health with more batteries: the learned capacity is compared with all their sizes added up – it could show 304 %

## 1.10.5 – 2026-12-12

- System test: "Hold" passes when the battery gives only a trickle (under a tenth of what the house uses) – a Deye at its level gives about 160 W, and the test failed it

## 1.10.4 – 2026-12-12

- One charger at a time: "Would charge – compared" now keeps the second charger off the hours the first one has, like the plan itself – it could show both charging at once

## 1.10.3 – 2026-12-11

- Companion 1.9.1: the once-a-minute Repairs check runs where Home Assistant expects it – 1.9.0 could warn about it in the log, and in rare cases make Home Assistant unstable. Please update the companion

## 1.10.2 – 2026-12-11

- Two cars on one charger: when neither car's own sensor can tell which one is plugged in (one asleep), the car card asks "Which car is plugged in?" instead of quietly taking the last one

## 1.10.1 – 2026-12-11

- An ⓘ next to the most important settings: what each one does, its default, and what it changes in the plan (8 languages)
- A watched battery (run by another system) gets its own circle on the energy picture, with its name, level and power – in the app and the dashboard card. The steered battery's label is short again

## 1.10.0 – 2026-12-11

- Why, in numbers: under what the battery does now, and on any hour of the plan – "Used now, 1 kWh saves 2.16 kr – kept, it is worth 2.31 kr to the plan"
- Proof that control works: tap a bar in "Today" to see whether the order was sent and confirmed by the inverter, and what the battery really did
- Setup check under Control: the power adds up, fresh sensors, battery level, price, solar forecast, each sensor used once – with a Fix button where something is off
- What it cost: each car charge and machine run over 30 days, with the share from the sun and the battery (under the plan)
- Charging in the plan's cheapest hours needs a smaller margin (3 % instead of 7 %): thin but sure savings are now taken; dear-hour buys still need the full margin. Tested on a month of real prices: 1–2 % more saved
- The nightly learning no longer moves its setting for a few øre's difference
- Tomorrow's forecast is kept once a day (30 days), so its accuracy can be measured later
- New inverter catalogue: every profile, what it can do and what to know (docs/compatibility.md)
- Companion 1.9.0: warnings show in Home Assistant's Repairs, a diagnostics download, and the address can be changed with Reconfigure

## 1.9.10 – 2026-12-11

- The companion integration (1.8.1) shows Energy Pilot's icon on its page in Home Assistant

## 1.9.9 – 2026-12-11

- New action energy_pilot.best_start (companion 1.8.0): give how long an appliance runs (and its kWh or when it must be done), and it answers with the cheapest start time from the plan, your own sun counted - for your own buttons and scripts. It starts nothing itself

## 1.9.8 – 2026-12-11

- New: "Your plan vs Energy Pilot" – in shadow, each whole day's real bill beside what Energy Pilot's plan would have paid on the same day (same house, sun and prices)
- New profiles: EG4 (EG4 Web Monitor), HomeWizard Plug-In Battery, and Alpha ESS through ha-alphaess-modbus
- Sungrow: the forced power is set to 0 before going back to self-consumption – an SH-RT kept discharging at the last forced power and sold the battery. An old learned fix that swapped self-consumption for "External EMS" is never used again
- Deye (ESPHome): a profile picked by hand finds the device that has its controls (not the one the level sensor sits on), and "Time Of Use Enable" without a grid charge switch works
- Luxpower and EG4: hold never sets the on-grid cut-off above 90 % – the inverter refused 97 %; the test skips hold above that
- A second battery's controls are found as soon as it's saved – not up to an hour later
- Belgium: a factor on the market price for buying and selling, and VAT on selling, as the dynamic deals write it
- The watched battery shows its power and level by the battery circle, and batteries show your own device names
- Detailed plan: each day has its own heading, and the hour under way stands out

## 1.9.7 – 2026-12-10

- The car's level is never taken from a threshold sensor (Renault's "seuil du SoC pour le CVC" is the climate control's limit) – the car looked almost empty and charging kept starting and stopping

## 1.9.6 – 2026-12-10

- Sigenergy (MQTT): normal puts the charge and discharge limits back to full, so the battery covers the house again after a hold
- SolarEdge: hold puts the charge limit back, so the sun can fill the battery
- Solis (FB00): hold uses "Backup/Reserve - No Grid Charging", so the battery isn't charged from the grid
- Tesla Powerwall: the backup reserve stays within 0-80 % or 100 %, which newer firmware needs
- Sunsynk: normal and hold keep the generator allowed
- go-e over MQTT: the load balancer's current is never written by mistake
- Easee: at least 7 A, so the charger doesn't wait before starting

## 1.9.5 – 2026-12-10

- Tibber: with more than one home on the account, the prices of the home your Tibber sensor belongs to are used
- When Tibber, Nord Pool or another integration gives no prices, a note under the price chart says Energy Pilot's own spot prices are used meanwhile

## 1.9.4 – 2026-12-10

- Luxpower: the on-grid cut-off is never set below the off-grid cut-off, as Luxpower asks – a lower value didn't take, so selling never started

## 1.9.3 – 2026-12-10

- Zaptec: the current changes at most once every 15 minutes, as Zaptec asks – start and stop still go at once, and the self-test skips the low step with a note
- A charger current waiting or refused is never sent again too early, and the self-test no longer raises the car's minimum because of it
- DSMR's P1 meter: its two grid sensors (consumption and production) are found as one grid power

## 1.9.2 – 2026-12-10

- Marstek Venus through jaapp's local API integration (marstek_local_api): its own profile, found by itself – hold, charge and sell through its passive mode, normal through its Auto mode button

## 1.9.1 – 2026-12-10

- Zaptec: the charging current is changed at most every 5 minutes, and a refused current is tried again after 15 minutes instead of being given up – starting and stopping always work
- A house sensor that always shows 0 (Luxpower's "Load Power" is the backup output) no longer teaches the grid's direction the wrong way round

## 1.9.0 – 2026-12-10

- New switch under Settings → Car: "The car doesn't charge from the home battery" – the battery holds while the car charges, and the plan counts on it
- Extra batteries can be set to "Watch only" for a battery another system controls: never controlled or planned, counted in the house balance, and your other batteries don't charge from it
- Battery minimum in 1 % steps
- Luxpower: charging and selling set the inverter's own time window, so forced discharge really starts
- Chargers that refuse the current limit (seen on Zaptec) are started and stopped anyway
- A self-test fix the inverter keeps undoing is dropped, "External EMS" is never used as one, and a setting set back over and over is no longer rewritten every minute (Sungrow)
- No more "something else changes the battery settings" warning when a cloud reading briefly shows an older value Energy Pilot wrote itself (Tesla)
- Car card: day and time for "Ready at" in one box, and the day list is readable on a PC
- Overview: the battery circle shows its power like the others, with the level underneath

## 1.8.9 – 2026-12-10

- Car self-test: when the charger's session energy goes up, the start counts as working, even if a cloud power sensor still shows 0 W

## 1.8.8 – 2026-12-10

- Luxpower holding the battery: the on-grid cut-off goes 1 % above the level, so the battery stops at once instead of discharging on

## 1.8.7 – 2026-12-09

- The car card on a phone: the day for "Ready at" has its own line, so the text no longer runs into the time

## 1.8.6 – 2026-12-09

- Two equal batteries side by side are no longer taken for one battery seen twice – the check is stricter, and the warning has a button "These are two batteries"
- Luxpower gets up to 5 minutes a step in the self-test – it reads its settings back slowly, and normal was failed while it still worked

## 1.8.5 – 2026-12-09

- New: Alpha ESS through Modbus TCP (the hillviewlodge package) – found by its helpers and steered through Force Charging and Force Discharging
- Luxpower: selling now lowers the on-grid cut-off first – hold had left it at the level then, and it stopped the forced discharge
- Tibber's own integration is found by itself, whatever language its price sensor is named in
- New: "Octopus doesn't run my battery" – on Intelligent Flux with the battery not linked in the Octopus app, Energy Pilot can test and control it
- The self-test no longer reports the discharge power that "Energy Pilot covers the house" sets as a setting left behind
- The log names the right spot price source outside Denmark (energy-charts.info)

## 1.8.4 – 2026-12-09

- Marstek Venus: hold and normal now also stop a battery whose stop mode is called "standby" – before, the stop was skipped and the battery kept discharging (and two batteries could send power to the grid)
- New: "Only one charger at a time" under the chargers – planned without overlap, charger 1 gets the cheapest hours first, and on the sun charger 2 waits while charger 1 charges
- New: the car can be ready on a later day – pick the day next to "Ready at"; it waits for that day's prices and only the sun charges it until then
- Every battery shows the same way under "What you have → Battery": its name, level and power
- A tiny grid top-up next to the sun (less than one plan step) now shows as charging from the sun, and nothing is bought
- A sensor picked where a switch belongs is never switched any more, and the check tells you which one

## 1.8.3 – 2026-12-09

- "What you have → Battery" now lists every battery: battery 2, 3 … each get a line with a link to their own settings further down

## 1.8.2 – 2026-12-09

- Self-test with more than one battery: only battery 1 is tested, so it now reads battery 1's own power - a second battery that kept discharging made "hold" fail
- A battery's health ("batterijconditie", "condition", "health") is never taken as its level, and an extra battery set to one gets a warning in the checks

## 1.8.1 – 2026-12-09

- "My electricity bill": a small "+ Fixed costs" link for your own fixed costs per day (standing charges, grid fees, a tax rebate - may be negative), added to the bill. Not shown in Denmark, where they are fetched by themselves

## 1.8.0 – 2026-12-09

- New icon and logo for the add-on
- Tesla Powerwall read through the local Powerwall integration and steered through Teslemetry (or Tesla Fleet, Tessie): its controls are found by themselves
- Deye (ESPHome and Solarman): "Grid Peak Shaving" is turned off while selling - it stopped the selling - and the owner's own setting put back after
- Fox ESS cloud: its "bat_charge_power" and "bat_discharge_power" are read together - charging looked like 0 W
- A P1 meter is never taken for the sun, and one sensor is never both the sun and the grid
- Extra chargers: a search over every sensor under power, plug, charged and car battery, like charger 1
- A charger with only a power meter (no plug sensor): charging over 1 kW counts as "the car is in", so its charges are learned
- An extra battery whose power is the grid's, the house's or the sun's meter: not read as the battery, and a warning in the checks
- No house battery ("don't have"): its card is no longer shown on the Control tab

## 1.7.3 – 2026-12-09

- Battery 1 that is the other batteries added up (a helper summing them, left as battery 1 after they were added one by one): a warning in the checks, as every battery is then counted twice

## 1.7.2 – 2026-12-09

- A power sensor that says "kW" but sends watts (SmartEVSE): Energy Pilot sees it by itself - the car's charged kWh and cost were 1000× too high
- "Energy Pilot covers the house itself": the self-test's "normal" step now lets the battery follow the house, as it does after the test - it stood at 0 W and the step failed

## 1.7.1 – 2026-12-08

- A battery that can cover the house itself (Marstek) and stands still while the house buys from the grid: Energy Pilot asks whether it has a meter of its own, with a button to turn on "Energy Pilot covers the house itself" - in the checks and in the self-test's "normal" step. Asked, not claimed

## 1.7.0 – 2026-12-08

- New choice "Energy Pilot covers the house itself" (off by default), for batteries without a meter of their own (Marstek Venus without CT or P1 reader): in the plan's normal hours Energy Pilot gives the battery what the house buys from the grid as its discharge, at most every 10 seconds and gently - only the power is written, and it goes to 0 W when the grid meter falls quiet

## 1.6.2 – 2026-12-08

- Battery 1 can have a name too, like the extra batteries - shown in the flow, the battery list and under Control

## 1.6.1 – 2026-12-08

- Marstek Venus: new homes start with the battery power counted the right way round (charging as minus), as three homes found by themselves - the home's own learning and your choice still come first

## 1.6.0 – 2026-12-08

- evcc: a new choice "Let evcc follow the sun itself" (off by default). Between Energy Pilot's own charging hours evcc stays on "smart" and gives the car the sun's surplus by its own limits; Energy Pilot charges in the planned hours and on "Charge now", and turns it off when selling the sun pays more. The battery plan counts what evcc gives the car. Thanks to mbuhansen for this contribution
- "Charge now" switched on without a car plugged in now says it charges when the car is plugged in
- Denmark: a failed price fetch from Strømligning is tried again at once, not after half an hour

## 1.5.1 – 2026-12-08

- "Hide small grid flows" has an Off choice: the grid's direction and moving flow then show even at a few watts
- The dashboard card follows that setting too (it hid everything under 100 W)

## 1.5.0 – 2026-12-08

- My electricity bill: the month's expected total now uses the last 14 days' rate for the days left (bought and sold kWh at their prices) instead of multiplying the month so far - far steadier early in the month - and shows a rough range. Each home's own tie to the cold or the sun is learned and used only when its days show one

## 1.4.1 – 2026-12-08

- The flow diagram (app and card) draws the sun straight into the battery when the battery takes what the sun gives while the grid covers the house – it looked as if the grid charged the battery

## 1.4.0 – 2026-12-08

- Denmark: pick your own electricity deal (buying, e.g. Vindstød Elforbundet 2026) and your sale deal under Price – the plan then uses their real prices with the company's surcharge or fee, grid tariffs, taxes and VAT. The grid company is found by itself. Not listed: the market price and a fee, as before
- Belgium: pick your feed-in deal from the Flemish regulator's list – the sell price follows its formula on the market price
- A battery measured at about 80 % round trip is no longer taken for lead-acid – its wear was counted six times over, so the battery was never used
- Danfoss TLX: the inverter's "Grid Power Total" counts as solar, not as the grid meter
- The dashboard card shows the battery's power under its state word in the flow
- US deals: a place with no tariffs listed is no longer reported as an error

## 1.3.3 – 2026-12-08

- Octopus Intelligent Go: once the car has charged in a planned half hour, even for a few minutes, the rest of that half hour stays cheap for the house battery – as Octopus prices it

## 1.3.2 – 2026-12-08

- Export bonus: a new "Sunrise to sunset" choice – the bonus then follows daylight at your home through the year, instead of fixed hours

## 1.3.1 – 2026-12-08

- Octopus Intelligent Go: a cheap daytime slot planned for the car only counts as cheap for the house battery when the car really charges in it – the battery is no longer charged at the peak price when Octopus drops the slot. The overnight cheap period is unchanged

## 1.3.0 – 2026-12-08

- Battery targets can be "sun only" (☀️): filled with surplus sun as far as it reaches – never bought from the grid for
- The plan fills the battery with sun first and sells afterwards, unless selling first clearly pays – no more swapping between storing and selling every half hour, and safer when clouds come
- A car whose level stands still while charging (Renault Zoe): the charged kWh are added on, so it stops at its target instead of going to 100 %
- The same battery added twice through two integrations is spotted, with a button to remove the extra one; a solar string ("Input 1 wattage") can no longer be picked as battery power
- Growatt (cloud): holds the battery by setting the discharge power to 0 %, as the cloud refused the on-grid discharge limit on one
- Cars: the "plugged in" list also offers plug sensors from other integrations and templates

## 1.2.1 – 2026-12-08

- The selling test no longer fails when the battery discharges but the house uses it all (the grid at about zero, no sun) - also when the inverter shows the battery's power with the wrong sign while forced to discharge (Solis)

## 1.2.0 – 2026-12-07

- Away calendar: pick any calendar in Home Assistant (Google, CalDAV, local …) and every event in it counts as nobody home - the plan expects only the house's standby use for that time, known before you leave. No calendar or no events: the learned use, as before

## 1.1.9 – 2026-12-07

- The battery test charges at 1 kW (or less, if the battery can't take that) instead of the plan's own rate, which could be as low as 250 W and too small to see

## 1.1.8 – 2026-12-07

- myenergi: the zappi's "Lock when plugged in" setting is no longer taken for the plug, nor a grid CT or an Eddi's load for the car's power
- A sensor picked by hand that can't be that part (a power in W as the feed-in price, a session's kWh as the car's power, the battery's health as its level, Sonnen's consumption as battery power) is passed over, and Energy Pilot says which one to change
- Octopus Energy (and Octopus Germany): the import rate is found by itself, with the coming rates from its events
- New chargers: Sigenergy's AC charger, DEFA Power, Evnex and the Tuya EV charger integration
- MG: the "0A (Ignore)" current option is no longer taken as a charging current
- The "stop selling" test tells "no grid meter reading" apart from "nothing sold right now"
- Self-test and error reports carry a little more for the developer (how a write went, how many controls didn't take, the kind of Home Assistant refusal - never names), so failures can be traced

## 1.1.7 – 2026-12-07

- Fixed: with "My supplier bills per hour" on, Energy Pilot couldn't make a plan (new in 1.1.6)
- Outside Denmark: a transfer price by day and by night on top of spot, with the country's usual night hours filled in (Finland 22-07, Sweden and Norway 22-06) and changeable - for Energy Pilot's own spot prices and a spot sensor (Nord Pool) alike
- Feed-in that follows the market price: a supplier's bonus as a percentage on top, in the hours set and only above 0 - ready for the Netherlands from 2027
- Octopus Power Down sessions are only joined while Energy Pilot controls the battery - in shadow it touches nothing
- A battery whose level is read but not its power (a Powerwall): the grid's direction is no longer guessed from the balance, and a wrong one found before is dropped (#121)
- EcoFlow PowerOcean through ef_powerocean_tcpmodbus: a profile of its own, found by itself

## 1.1.6 – 2026-12-07

- "My supplier bills per hour" under Prices: where the market sets a price each quarter but the supplier bills the hour's average (Budget Energie), Energy Pilot averages the quarters and plans in whole hours - buying and a market feed-in price alike (#118)
- EcoFlow STREAM through EcoFlow's own local integration (ha_ecoflow_official): a profile of its own, found by itself - holding limits discharging to 0 so the sun still fills it, charging and selling by the battery's target power
- Deye via ESPHome: the controls are also found when the battery level comes from another board (the battery's BMS) - through the battery power sensor's device. The Lewa-Reka names (time_of_use_N_soc, system_work_mode, max_sell_power) are known too, and a time point's own grid charge switch is no longer taken for the global one
- Older GoodWe BP inverters (e.g. GW5000S-BP): the GoodWe library can't set their grid charging yet - the plan leaves it out and the self-test says so instead of failing (#120)
- Runs cheaply: machines dismissed at the start can be offered again - "Show dismissed suggestions again" (#119)

## 1.1.5 – 2026-12-07

- Several batteries: each extra battery has its own power direction ("Find out", "+ is charging", "+ is discharging") and finds it by itself from its own level - before, only battery 1 could be turned. Battery 1's direction is now found from its own level, not all the batteries' together (#117)
- Detailed plan: the sun and house columns show what the plan really counts on (the forecasts after its own corrections), so each row adds up. A new Battery column shows kWh in and out each hour, an hour whose quarters do different things says "Mixed", and the hour under way says "rest of the hour"
- A car measured through its maker's cloud (MySkoda …): a reading higher than the whole house takes from the grid is taken as stale - the car is shown stopped, the house keeps its own number, and the self-test sees the stop. "Unplugged" or "full" for a moment no longer stops a charging car: it has to hold a few minutes (the fuse still stops at once). Each start and stop now keeps its reason (#107)
- Wallbox: the self-test waits for Wallbox's slower cloud, sends the resume though the switch says "on" (it also says so while the charger waits for the car), and says so when the charger is locked
- Growatt SPH through SolarAssistant's own integration: the profile is found by itself
- Battery level read through evcc: the inverter's controls are found on the inverter, not on evcc's device
- Dashboard card, status view: "Selling from the battery" no longer shows "undefined" under the title (#119)

## 1.1.4 – 2026-12-07

- A car charging on a charger Energy Pilot doesn't control (only a meter, e.g. Clever): the battery holds while the car charges and the sun doesn't cover it, so it isn't emptied into the car but kept for the house (#114)
- Self-test with a car measured through its maker's cloud: the stop is judged by the grid meter also when the cloud saw the start in time (#107)

## 1.1.3 – 2026-12-07

- go-e over MQTT (go-e MQTT integration): start, stop and the charging current by its "Force state" and "Requested current" - no buttons or template switch needed (#113)
- Solis before firmware FB00 through SolaX Modbus: a profile of its own, picked by itself - charging and selling by the inverter's battery override at the planned power, holding by the reserve at the level now (#113)
- A built-in profile none of whose controls are there (the wrong one picked by hand): Energy Pilot names the one that fits, with a button to switch (#113)
- Australia: no plans at your postcode (WA and the NT aren't in the national data), no postcode found or no network is no longer reported as an error - only a source that answers but can't be read is (#112)

## 1.1.1 – 2026-12-06

- Phone links: Energy Pilot now offers to go on your home screen, like an app - an "Install" button where the browser has one, a short tip on iPhone/iPad. "Not now" waits a week

## 1.1.0 – 2026-12-06

- **Phone links**: under Settings → "On your phone", make links that open Energy Pilot straight from your phone's home screen, without the Home Assistant login. Each link has a name, may only view or also change things, and can be deleted on its own. Add it to the home screen for an Energy Pilot icon without the browser bar. Works away from home through Nabu Casa or your own remote access. Needs the companion 1.7.0 (#111)
- Australia: only your network's plans, identical plans shown once, same-named plans told apart by their daily charge, and the list grouped by retailer - it used to stop at around 400 plans (#112)
- An unavailable grid sensor is replaced by a working one from the same integration after half an hour, as for the battery and solar - the grid was worked out from the others and showed the inverter's losses as selling (SolaX/Solis)
- "Stop selling at negative prices" also finds a control Home Assistant named with "_2" (an integration added twice) (#109)

## 1.0.5 – 2026-12-06

- Self-test: when the battery does the opposite of what was asked, at about the asked power, its power sensor counts the other way - the test turns the sign round by itself and checks again (Marstek, #110)

## 1.0.4 – 2026-12-06

- Cars measured through the car maker's cloud: the self-test's stop is judged by the grid meter alone - the cloud's reading can still say "charging" minutes after the car stopped (#107)

## 1.0.3 – 2026-12-06

- Deye via ESPHome: "Stop selling at negative prices" can now use the inverter's "Solar sell" switch, and suggests it by itself - the sun still covers the house and the battery, only the grid gets none (#109)

## 1.0.2 – 2026-12-06

- Sigenergy: the right "Remote EMS" switch is used (not the power limit switch beside it), the battery limits are found under their old and new names, and Remote EMS is turned on before the limits are set
- Sigenergy through sigenergy2mqtt: its own profile - the mode is set before the limits, which it refuses otherwise
- New Zealand: ecosmart's spot price forecasts (a week, every half hour) and Warden's forecasts are picked up by themselves; prices in c/kWh are scaled by themselves
- Amber Electric (Australia) is found by itself

## 1.0.1 – 2026-12-06

- Cars measured only through the car maker's cloud (Skoda, Tesla, VW, Kia, BMW …): the self-test now sees the start and stop on your grid meter when the car's own reading lags, and the Now view keeps the car in its own bubble while its charging state says "charging", instead of counting it as house use (#107)

## 1.0.0 – 2026-12-06

- Energy Pilot is out of beta. It has run real homes every day for a month - battery, solar, EV and the rest of the house - with no serious faults. Inverters not yet tried on real hardware stay marked 🧪, and the self-test still checks every setup before it takes control
- The same as 0.150.1 otherwise

## 0.150.1 – 2026-12-06

- Sofar ME 3000-SP / HYD-ES / ZCS: while the sun is sold, the battery now holds in Passive mode (register 4608 = 3), where it truly stays idle - in Timed at 0 W the sun still charged it. Turn on "Sell the sun instead of storing it" to use it (#85)

## 0.150.0 – 2026-12-06

- Power tariff with the three highest days (Sweden, Norway): the plan now prices a day that would push into the top three, not only one above the average, so it uses the battery in the day when that pays. Quarter-hour prices are added up to the metered hour
- New, opt-in: "Cover the house from the battery in the high-tariff hours". The plan doesn't keep the battery waiting or charge it from the grid in those hours; the sun may still charge it, and if the battery is empty the house buys
- Sweden: pick your grid company and fuse, and the price, peaks, hours and seasons are filled in. Companies that publish their tariffs in the national standard (Göteborg, Linköping, Katrineholm, Mjölby, Falun, and any that join) are fetched daily and kept current by themselves; the rest come from a checked list. Five peaks and a lower summer price are now understood
- Norway: one tap finds your grid company and its capacity steps from NVE's open list (only when you ask), and the plan prices the steps; the prices stay current while you use them
- Flanders: pick your Fluvius area and the capacity tariff is filled in, with the 2.5 kW minimum. The official rates are read from the regulator's yearly workbook, so the new year's prices come by themselves
- Denmark: the electricity duty and Energinet's tariffs and subscription are fetched from Energinet's price list, so new rates come by themselves. Energy Pilot's own price (without Strømligning or similar) now includes Energinet's transmission tariff too, and uses your grid company's hourly tariff once it is known
- A price nothing keeps current says so after 13 months: "The price is from 2026 – check it on your bill"
- "100 % for the next trip" switches off once the car has been unplugged for 10 minutes, also when it left before it was full. A short unplug to move the car doesn't count

## 0.149.1 – 2026-12-06

- The status card no longer says the battery is covering the house when it is at its minimum: it now says the battery is at its minimum and the house takes power from the grid until the battery is charged again, the same words as the battery card

## 0.149.0 – 2026-12-06

- New "My electricity bill" at the top of the savings card: paid so far this month and the whole month expected, the power with the supplier's part, and the subscriptions (supplier, grid company, Energinet). The savings are folded in below it, and each figure is shown in one place only
- Denmark: Energy Pilot finds your grid company by itself from the price, by matching it against every grid company's tariff in Energinet's open price list, and reads its subscription from there (self-producer with panels). When two fit about as well, it asks once with one tap, and you can always pick it yourself
- The share picture is new: one tall card with this month's saving as a receipt, the saving day by day, what Energy Pilot has learned about the house (only what it really knows) and a QR code, in 8 languages
- The settings page no longer blinks: one status call failed over and over after a battery command had been refused for safety, and the page kept redrawing itself
- Bought and sold power are now kept apart in the ledger, so the bill can show sold power as its own line

## 0.148.2 – 2026-12-05

- Solinteg: the working mode is set first and the power after, since switching the mode resets the power
- On phones, the notes under "What it learned" now wrap onto their own line, so the whole text shows
- The whole-charge efficiency measure shows the days it has measured, instead of "0 of 30 points" while it is still collecting

## 0.148.1 – 2026-12-05

- Heat pumps: a pause is held at least 10 minutes before it's let go as usual (the SG Ready rule). Cold, faults and Stop still end it at once
- Heat pumps: if the heat pump's own SG Ready state shows forced run, the boost stops at once and asks you to check the wiring. "Recommended" (3) is now recognised
- Heat pumps: a drop in the house's use is only taken as the wrong contact after three boosts in a row, so a dryer finishing doesn't count
- The heat pump guide now explains that SG Ready must be switched on in the heat pump, and what a Vitocal 250-A heats extra by default

## 0.148.0 – 2026-12-05

- Solinteg (SolaX Modbus): a built-in profile, no scripts needed. Normal is EMS General, Hold is EMS BattCtrl at 0 kW, and charging and selling use EMS BattCtrl at the planned power
- On Solinteg, sun the plan didn't foresee is let into the battery while it holds, and Hold comes back as soon as the battery starts covering the house
- New guides in the documentation: Solinteg (including how to keep the house on the battery in high tariff) and heat pumps (SG Ready)

## 0.147.0 – 2026-12-05

- Heat pumps (SG Ready): Energy Pilot tells your heat pump to run more when the sun would otherwise be sold. Pick the "run more" contact under Things (or say yes when Energy Pilot finds it), confirm it once, and it starts in shadow mode
- Each boost runs 15–60 minutes, never in the cold, and a Shelly is told to switch itself off after an hour, so it ends even if Home Assistant is down (Home Assistant 2026.12 or newer)
- Energy Pilot measures what the boosts really save by now and then skipping one and comparing. Once that shows it pays, it also uses cheap hours and shows the savings
- A pause in the dearest hours is offered only when the measurements show the house holds its heat, and only runs if you say yes
- A hot water boost button (e.g. one-time charge) can be used the same way

## 0.146.1 – 2026-12-05

- With an own inverter profile, Energy Pilot now tells you when a built-in profile fits your inverter in full (it also sets the battery power and is tested in other homes), with one button to switch

## 0.146.0 – 2026-12-05

- On inverters where "hold" still lets the sun charge the battery, the plan used to count on selling that sun. Energy Pilot now notices this by itself after about 15 minutes, and plans those hours as charging from the sun, so the plan matches what the inverter really does
- Sigenergy: when its controls are switched off in Home Assistant, Energy Pilot says which ones to switch on
- A warning when the battery power sensor is the whole plant's power (sun, battery and grid together)

## 0.145.0 – 2026-12-05

- Energy Pilot measures how long your inverter and charger take to react, and learns from homes with the same equipment. The self-test and the "car isn't charging" check wait long enough for slow equipment before they call it a failure (never shorter than before, at most 15 minutes)
- A new car starts with the battery size other homes have learned for the same make and model, instead of a 60 kWh guess, until it has learned its own. Only the make and model are shared, never the name you gave the car
- The training upload of the shared house model now shows why it fails, and tries 3 times

## 0.144.0 – 2026-12-05

- "Charge now" charges to 100 %, past the everyday target, and switches off when the car is unplugged. The plan and the sun still stop at the target
- On/off chargers (a smart plug or a switch): once started they stay on for at least 15 minutes, and once stopped they stay off for at least 10, so the relay and the car aren't switched every few minutes. Unplugging, the fuse limit, a full car and "Charge now" still act at once
- The car card shows today's charging: energy, cost and the share from the sun, across all of today's charges

## 0.143.1 – 2026-12-04

- The battery's "lasts until" sensor no longer updates every few seconds: while the battery is empty it keeps the time it became empty, otherwise it moves in 10-minute steps

## 0.143.0 – 2026-12-04

- No extra margin on the house in the expensive hours any more. Replaying 341 real days from over 100 homes, it cost 3.6 % more: the battery kept power for use that didn't come and lost some of it in the round trip. The plan is redone every few minutes, so use above the forecast is met as it comes. The nightly test can still add a margin for a home where it clearly pays. Minimum level, storm and outage reserves are unchanged
- Each battery and charger shows its last command as confirmed ✓✓ (read back with its value) or only sent ✓ (can't be read back), or not taken
- A write that fails stops the rest of that round, so a mode is never switched on after a limit that didn't take. Everything goes again in order. On SolarEdge the command isn't sent when its prerequisite failed
- The saving card splits this month into sun, battery and Energy Pilot's own share
- What if over a whole year, once about 300 days are in (calculated weekly): a bigger battery or more panels, winter and summer both counted
- Octopus Intelligent: the supplier's planned car charging is in the battery plan before it starts, so the battery isn't planned to cover the car, and a new window replans at once
- Dynamic export limits from the grid company (Australia's CSIP-AUS), read from the inverter's sensor, are kept to – also late in a slot
- Self-fixes are stricter: a meter counts as stuck only when it stops reporting, not when it reports the same number. A stand-in sensor comes from the same integration, and a reading is only taken as kW when the meters add up that way
- The nightly replay counts what selling paid each hour (it counted 0)
- Fixes: the autumn night's repeated hour gets its own quarter-hour prices, and a slot left out of the plan no longer shifts the plan shown after it

## 0.142.3 – 2026-12-04

- The battery shows charging or discharging from 30 W instead of 100 W, so a small off-grid house at night is shown as discharging.
- Off-grid: a grid sensor that measures something else, such as the rest of the house on the grid, is switched off by itself. This happens when house = sun + battery adds up without it for two hours. It's shown in the list of fixes and can be undone. A generator read on the grid sensor adds up and stays.
- Plan graph: the hour you tap is highlighted. Tap it again to clear it.

## 0.142.2 – 2026-12-04

- Two batteries: if one keeps charging a minute after being told not to while the other empties, the one emptying is held for 15 minutes instead. The grid covers the rest of the house meanwhile. This only happens while Energy Pilot controls the batteries and the grid is measured.
- The shared house model is now a small correction of the home's own forecast, never a replacement. It guesses each hour relative to the home's own level, moves the home's forecast at most 30 % towards it, and only after it has hit better in that home for three weeks. It drops back to nothing by itself if it stops helping.
- The home's own forecast without the shared model is sent with the hourly numbers, so the shared model is measured fairly.

## 0.142.1 – 2026-12-04

- A battery target with a time but no time zone, such as from a storm warning, no longer stops the plan. It's taken as the home's own time.

## 0.142.0 – 2026-12-04

- The battery's round trip is now measured on whole charges and discharges, percent by percent, with the house's own use taken out. It's used once 30 points are seen both ways on 5 days, and only if it passes its self-checks: a realistic number, measurements that agree, steady over time, and close to the grid-jump measurement. Otherwise the plan keeps its current number. You can follow it under Learning → Battery efficiency.
- Grid charging needs to save about 7 % after the loss, down from 10 %. Small real savings are no longer held back, and tiny ones still are.
- Power left in the battery at the end of the plan now counts the wear of filling it again.
- Selling from the battery counts the wear per kWh delivered.
- Two batteries with a SolarEdge: while the other battery discharges, the SolarEdge can no longer charge from it. It runs self-consumption with charging at 0 for at least 15 minutes at a time, so the inverter's memory isn't worn by switching.

## 0.141.9 – 2026-12-03

- Hours where the sun covers the house are now shown as "Normal", not "Hold". The battery already ran normally in those hours, but the plan made it look like it was saving power in a dear hour.
- Answers from the developer: every report now has its own "Reply" button, so you can answer more than one at a time.

## 0.141.8 – 2026-12-03

- Charging from the grid now has to save a real share, about 10 % after the battery's loss. No more buying at a high price in the middle of the day to save a few cents in the evening. Big gaps, like cheap nights before a dear evening, charge as before.
- "The house has bought more than the import limit" can now be put aside with "Not now". It only comes back if a higher peak is seen.

## 0.141.7 – 2026-12-03

- The inverter's "charge cutoff" level (where charging stops) is no longer mistaken for the lowest level it discharges to, so the warning about it is gone. A "min SoC on grid" setting is now recognized as that lowest level.

## 0.141.6 – 2026-12-02

- Feed-in can follow the market price: the raw price of each hour or quarter, plus your supplier's own extra (it can be below 0). It's shown by the feed-in price when Energy Pilot fetches the prices itself, and "Things to check" suggests it when no feed-in price is set.
- Detailed plan: an hour held at the minimum also shows "Battery empty" (thanks, mbuhansen).

## 0.141.5 – 2026-12-02

- Half-hourly prices: tapping an hour in the plan now offers "Whole hour" or either half of it, so your own charge/sell/keep choice can cover just 30 minutes. (0.141.2 meant to do this, but the plan only shows whole hours.)

## 0.141.4 – 2026-12-02

- Two or more batteries: in normal mode, none of them charges while another discharges more than 300 W, so power doesn't go round in a circle between them – whatever the solar sensor shows.
- The battery card only says power is dear when the price tile says so too. Otherwise: "The battery covers the house as planned".
- Detailed plan: "Sun covers the house" and "Battery empty" instead of "Holding" where the battery isn't really held (thanks, mbuhansen).

## 0.141.3 – 2026-12-02

- Own tariff: a period can now be set for one day of the week, like a free Sunday afternoon.
- The fixed feed-in price now sits right below the feed-in sensor when no sensor is chosen, instead of under Advanced. "No hour pays to sell" takes you to it when it's empty.

## 0.141.2 – 2026-12-02

- With half-hourly prices, your own charge/sell/hold choice in the plan applies to just the half hour you pick, not the whole hour. Choices already made for a whole hour still work.

## 0.141.1 – 2026-12-02

- Plan vs real: a tapped hour now shows as a span ("22–23") – the battery level is the one at the end of the hour, so it lines up with Home Assistant's history.

## 0.141.0 – 2026-12-02

- Every card has a small ⓘ: tap it to see what the card shows, where its numbers come from and what they do to the plan. In all 8 languages, and the same guide is in the Documentation tab.

## 0.140.7 – 2026-12-02

- Prices kept as one attribute per hour, named by the time (like Italy's PUN sensor), are read – the coming hours follow the real prices instead of the price right now all day.

## 0.140.6 – 2026-12-02

- The savings card now says Energy Pilot's share is "against the same battery without Energy Pilot" – the old wording could be read as if the inverter couldn't be controlled.

## 0.140.5 – 2026-12-02

- The hint under your own control steps now lists every value a step can use: {power_kw} (kW) and {charge_a} (A) as well as {power_w}.

## 0.140.4 – 2026-12-01

- A power far outside what the inverter's control allows (3152 W asked of one that goes to 200) is no longer cut to the limit, which could mean full power. The battery runs as normal instead, and "Things to check" says the control probably uses another unit.
- The car's own "plugged in" sensor is found in any language (Renault's "Prise", a German "Stecker" …) and by what Home Assistant calls it, not only by English names.

## 0.140.3 – 2026-12-01

- A feed-in price as high as the buy price is flagged under "Things to check" – it's nearly always the buy price chosen by mistake – with one tap to remove it.
- A feed-in price sensor that only shows the price right now no longer counts as the same price all day: once Energy Pilot has seen it for 12 hours, the coming hours use its own value from the same hour the day before.

## 0.140.2 – 2026-12-01

- Arrange cards by dragging: hold a card and drag it where you want it, or grab the ⠿ handle. The arrows still work.
- When you arranged the cards yourself, the front page shows exactly your first five in your order, and a line shows which ones go under "Show more".

## 0.140.1 – 2026-12-01

- Chargers that stop at the lowest current: when charging stops at 6 A in the self-test, Energy Pilot remembers 1 A more and never goes below it again, in the test and in daily control (some cars stop at 6 A, and the charger then won't start until it's plugged in again).

## 0.140.0 – 2026-12-01

- Extra load: a heat pump (or anything else) with its own forecast can be added under Settings → Grid and home. Its forecast is put on top of the house in the battery plan, and its own power meter is taken out of the house before the house is learned, so it isn't counted twice. Reads Predbat's load forecast format and hourly kWh. Thanks to mbuhansen.

## 0.139.0 – 2026-12-01

- Safe if Energy Pilot stops: with the companion integration, Home Assistant puts the battery back to normal by itself after 10 minutes without an answer – now for most inverters (those whose normal is a few plain settings), not only Powerwall and Enphase.
- Messages only when something needs you: the car won't be ready, the battery wasn't handed back, no prices for two hours, or the battery did the opposite of what it was told. Pick your phones under Settings → Messages (none until you pick).
- Octopus Intelligent Flux runs the battery itself: Energy Pilot finds it and only plans and shows, so the two never fight.
- "Tested" counts only tests made with the profile as it is now, and a brand is marked tested by itself once it has passed in three homes.
- No battery yet? "Would a battery pay?" shows what a 5 and a 10 kWh battery would have saved, worked out on your own home's last days.

## 0.138.3 – 2026-12-01

- OCPP chargers: a switch already on is no longer turned on again, which the charger took as a new start and refused (the self-test's "low" step failed).
- A charger's session time in minutes is no longer read as the energy charged this session.

## 0.138.2 – 2026-12-01

- The front page picks what matters now: the energy flow and what the battery does always, the car when it's plugged in or charging, an appliance waiting or running, the battery when it runs short – filled up to five cards in your own order. The rest is under "Show more".

## 0.138.1 – 2026-12-01

- "Show more" also when you arranged the cards yourself: your first four cards in your own order, the rest one tap away.

## 0.138.0 – 2026-12-01

- A calmer front page: the energy flow, what the battery does now, the savings and the car. The rest is one tap away under "Show more", and the page remembers your choice. Cards you arranged yourself stay as you set them.
- "Today" moved to the Plan tab as a thin strip under the plan: what the battery did hour by hour, with a dot where it didn't follow. Tap a bar for the details.

## 0.137.1 – 2026-12-01

- Letting go never sells or stops charging: a grid setpoint below zero or a charge limit of 0 left from an earlier order is no longer taken for your own setting and put back (Victron).
- Picking which inverter to steer no longer jumps back to "All" while Energy Pilot controls.
- The self-test's normal step after selling sets Victron's grid setpoint back to 0, so it no longer fails with "no reaction".

## 0.137.0 – 2026-12-01

- "Next" under what the battery does now: the plan's next change, for example "Next: charge from the grid 02:00–04:00".
- A small "Today" card: what Energy Pilot did with the battery today, with the level before and after, the price, and a ✓ when the battery really followed (⚠ when it didn't). In shadow it shows what it would have done. Shown only when something happened, and it can be hidden like the other cards.

## 0.136.0 – 2026-12-01

- The page never hangs: when Energy Pilot is restarting or updating, it says it can't reach it, keeps trying and comes back by itself.
- Old numbers are marked with "Last updated" when Energy Pilot hasn't answered for a while.
- Every save says "Saved ✓" or "Couldn't save – try again", the car's buttons too.
- What the battery does now updates as soon as it changes, not up to 5 minutes later.
- Changing the inverter tells you when the old one is still being let go.

## 0.135.0 – 2026-12-01

- Prices: a feed-in price typed with a comma in your own tariff plan no longer stops the plan, a real negative feed-in rate is no longer turned into a reward, and Octopus and Axle bonuses are no longer saved as normal prices in the history.
- Savings: the live saving counts what the battery holds at the end, Octopus free power counts as free, Axle export pays its reward, and the car is no longer counted twice for the fuse and the appliances.
- Clock changes: the two 02:00 hours in autumn stay apart, the savings keep counting across the change, and daily battery targets stay on the home's clock.
- Car: a slot already half gone only counts for what still fits before the ready time. A ready time can be set even when the charger's own plan time is chosen.
- Auto-fixes: a car's battery is never taken for the house battery, your own sensor is used again when it's back, and a found scale belongs to its sensor. The meter's sign is remembered over a restart.
- More robust: settings are checked before they're saved, the companion's battery health and problem sensors work again, a charger session in Wh is read right, and errors in the shared setup line no longer name your devices.

## 0.134.0 – 2026-12-01

- Safer control when something fails: a failing price source or forecast no longer skips the battery's own round, and an order the plan hasn't confirmed for 15 minutes isn't kept alive.
- Shadow always lets go: also right after a restart before the first plan, and during an Axle event (then the battery is handed back when the event ends). Stopping the add-on waits for a write in progress, so normal is the last word.
- Axle events: Energy Pilot's own order is put back to normal when an event starts, and only real export counts as Axle at work.
- Fixes: a small kW power change on Fox ESS was skipped, the car's charging was left out of the import limit, extra batteries now get the same safety rules, the self-test puts charge time windows back, the owner's settings are put back when a control returns, and a water heater isn't left off or boosted when Energy Pilot lets go.

## 0.133.0 – 2026-12-01

- Energy Pilot in Italian: the whole app, the plan's notes and the answers to your questions. It's picked by itself when your phone or browser is set to Italian. Corrections are welcome.

## 0.132.1 – 2026-12-01

- Clearer front page: the cheapest hours show the day and the price per kWh, prices in the battery's reason show /kWh, and the battery's "usable" now says "above the reserve".
- The self-check's "Use hit" is now "Use forecast, off by".
- The electricity deals card in French, Swedish and Norwegian. Durations over an hour use each language's own unit, and a few translations that said the wrong thing are fixed.

## 0.132.0 – 2026-12-01

- Axle Energy grid events (UK): found by itself through Home Assistant's Axle Energy integration. The battery is filled before an export event, and Energy Pilot leaves the battery to Axle while the event runs, then takes over again at once when it ends. If Axle doesn't run the battery within 10 minutes, Energy Pilot runs the event itself. Import events are planned as free power.
- Safer self-test fixes: a fix the test found earlier is only used for the setting it was found for, and the test never "fixes" hold or normal into discharging (or selling into charging). On one Fox ESS, old fixes had made normal Force Discharge.

## 0.131.0 – 2026-11-30
- Front page: "Arrange cards" at the bottom lets you put the cards in your own order with arrows, and hide the ones you don't need with the eye. The order is kept in Energy Pilot, so it's the same on every phone. "Reset" brings the usual order back, and new cards from updates take their usual place

## 0.130.8 – 2026-11-30
- Car: the "Ready at" field is always on the car card, also without a helper or a list of cars – before, it only showed once a time was saved, and a time could only be saved in that field. Energy Pilot keeps the time itself

## 0.130.7 – 2026-11-30
- Sofar ME 3000-SP / ZCS 3000SP: a time window not in use is now a valid minute at 0 W, not 00:00–00:00, which the inverter refused together with the whole write. If the inverter still won't take its timed settings in one write, they are written one at a time (Auto first, the mode last), and that is remembered for this inverter
- Test your system: a step fails at once when the inverter refuses a register write – before, a battery that was resting anyway could pass "hold". Settings written straight to the inverter's registers are saved before the test and put back after it

## 0.130.6 – 2026-11-30
- Electricity deals (Denmark): deals with a fixed monthly sum and nothing per kWh are no longer compared – their use limit isn't in the public data, so they always looked cheapest for a house. Intro prices that only last a few months are left out too. Your own deal is still shown, whatever it is
- The sensor "House use today" (used so far plus the rest of today's forecast) no longer counts as a meter in Home Assistant's statistics, which took every small dip for a new meter. Old wrong totals can be removed under Developer tools → Statistics
- Companion 1.6.1

## 0.130.5 – 2026-11-30
- Battery plan: when the battery covers the house, the plan now counts that it covers all of it, the way the inverter really does. Before, it planned to use a little in many cheaper day hours, while the battery really covered everything then and ran empty before the dearest evening hours. Now the dearest hours get the battery first, and what is left goes to the next dearest

## 0.130.4 – 2026-11-30
- Sofar ME 3000-SP / ZCS 3000SP: Work Mode and the timed charge and discharge settings are written together in one go – one by one, the inverter refused them
- Self-test: when a step fails, a real "Send report" button now sits right under the message

## 0.130.3 – 2026-11-30
- Stop selling: a value is kept inside what the setting allows. An export limit that can't go down to 0 is no longer written again and again – it is shown as not possible here, and selling isn't shown as stopped
- Chargers: a switch for a mode, a lock, a light or a schedule is never picked to start and stop charging
- Self-test: a charger that was slow to confirm no longer counts as "refused", "offline" only when it was offline before the test step, and a charger that only switches on and off skips the slow-charging step

## 0.130.2 – 2026-11-30
- A car on "Sun" no longer waits for a battery that is full in practice: when the house sells sun while the battery takes almost nothing (many stop near 98 %, or slow down near full), the car gets that sun. The battery keeps what it takes and gets the sun first again when it takes more
- Uses the battery's own charge limit when the inverter reports it
- On "Sun", a car below its lowest charging step keeps going through a cloud for up to 5 minutes, then stops – it no longer goes on taking a little from the battery or the grid
- Extra chargers keep the same sun for the house battery as charger 1

## 0.130.1 – 2026-11-29
- "Saved yesterday" now counts what is left in the battery at the end of the day, at what refilling it costs. A day that ended with more in the battery than it started (power bought for the next day) could show a loss

## 0.130.0 – 2026-11-29
- Guard: with a Tesla Powerwall or an Enphase battery, the Energy Pilot integration in Home Assistant puts the battery back to normal by itself if Energy Pilot hasn't answered for 10 minutes – once, only plain settings, and kept over a restart of Home Assistant. Shown under Control (needs integration 1.6.0)
- A guessed price (tomorrow's, before the market publishes it) never counts dearer than the dearest known price, so a guess alone never keeps the battery from covering this evening
- Cars: when the car won't be ready by its time, its card says how many kWh it will be short. With several chargers, the car with the least time to spare gets the main fuse's room first
- Water heater with its tank temperature measured: learns how fast the tank cools and rests in the dear hours as long as it holds the heat (1–8 h), never lets the water fall below 45 °C, and – where its target can be set – heats 8 °C extra in the cheap hours just before a rest. The temperature is shown on its card
- Self-test: a full car (or one at its own charge limit) is skipped as full instead of failed, and a charger that doesn't start is explained as such

## 0.129.2 – 2026-11-29
- Dashboard card: on meters that count buying as minus (SolaX/Solis PCC …), the grid now shows buying as buying – turned the same way as in the app
- Ask Energy Pilot has a new look: a chat with bubbles, a round send button and three questions to tap

## 0.129.1 – 2026-11-29
- Sofar ME 3000-SP / HYD-ES / ZCS 3000SP: the serial number is now read from the inverter's input registers, where it is. It was read as holding registers, which the inverter refused, so the controls written by register were never used ("they couldn't be read")

## 0.129.0 – 2026-11-29
- Ask Energy Pilot in your own words on the front page – "why isn't the battery charging?" – answered by an AI Task you already have in Home Assistant (Google, OpenAI, a local one), from what Energy Pilot knows now. An AI Task only writes text, so it can't switch anything. No AI Task, no box – no API key in Energy Pilot
- Share your own profile: when "Chosen by you" passes the self-test (normal, hold and charge), one tap sends it to the developer as ready code – only the controls as patterns and the test, no names – so the next version finds that inverter by itself for everyone

## 0.128.3 – 2026-11-29
- "Saving the power for later" now names the next hours the battery is kept for (e.g. "today 16–21"), not the dearest hour anywhere in the plan, which could be tomorrow after a night's charge

## 0.128.2 – 2026-11-29
- SolaX G4 (SolaX Modbus): while Energy Pilot holds the battery, the inverter stays in Self Use with its discharge floor raised to the level now – the battery doesn't discharge, but the sun keeps charging it instead of going to the grid. Your own floor is put back when Energy Pilot lets go. Before, the hold stopped solar charging too
- That floor is kept in the inverter's permanent memory, so it is only rewritten when the battery has moved 3 %

## 0.128.1 – 2026-11-29
- Solarman inverters with a personal definition file (ZCS 3000SP / Sofar ME 3000-SP): the logger's serial number, which Home Assistant shows when the file has no serial-number sensor, is no longer compared with the inverter's own – so its registers can be used for the missing controls
- When the registers still can't be used, the app says why: they couldn't be read, the serial number doesn't match, or a value doesn't fit (and which)

## 0.128.0 – 2026-11-29
- New action for automations: `energy_pilot.charge_to` fills the battery to a level by a time, with an optional date – in the cheapest hours before it, once, then back to normal. Energy Pilot keeps control, so you don't have to turn it off before a planned power cut. `energy_pilot.cancel_charge_to` drops it; it shows under Battery targets, where ✕ removes it. Companion 1.5.0
- A battery target is reached by its time, not a slot later, and one between two steps of the plan (95 %) is reached exactly
- A target just past the known prices is planned for already, so it isn't left too late when the next prices come

## 0.127.1 – 2026-11-29
- Learning shows only what is used: the battery's efficiency is the one the plan works with (with where it comes from), and "Amount in the battery" says whether the inverter's counters or the battery's power is used
- Rows in Learning wrap neatly on a phone instead of squeezing long names

## 0.127.0 – 2026-11-29
- What the power in your battery cost is now worked out from your inverter's own kWh counters when it has them – found by themselves (the Energy dashboard's battery first, then your inverter's own), and only used after they have shown they agree with the battery's power both ways. A counter that stops, jumps or no longer agrees is let go, and the battery's power is used as before
- The cost price follows the battery's level: power in the battery the ledger couldn't follow (from before it started, or a missed charge) is taken in when the battery has stood still for half an hour, and shown as estimated
- The battery's round trip measured on the grid is now used by the plan, a little more with each measurement (between 75 % and 97 %), and only with a real grid meter
- "Cheapest hour" shows the cheapest coming hour – before, it could show the first of the cheapest hours. Companion 1.4.1
- Registers written straight to a Solarman inverter are read back to check they took; a hint for GoodWe ET without its EMS controls

## 0.126.0 – 2026-11-28
- Your own settings come back: when Energy Pilot takes over the battery (or the car's charger), it writes down how your inverter was set – modes, time slots, programmes, limits, also the registers it writes itself – and puts it all back when you turn control off or a trial ends. Shown under the part in Control. (Not when Energy Pilot only restarts: it takes over again when it's back)
- Two or more inverters with controls (two Deye in parallel, a Huawei cascade …): the app shows them and you pick which one Energy Pilot steers. With one inverter nothing changes
- Plain hints for pitfalls found in users' own reports: SolarAssistant's renamed Growatt mode, Home Assistant's built-in GoodWe without Eco control, SolaX remote control entities that are off by default, a new libbi without a charge target, Venus E mini firmware 301
- Sofar G3 (Solarman): the mode is set before the powers – an ESI only takes them in Passive. Solis (Solis Modbus): the remote control is written again every 4 minutes, as it was seen dropping out after 5
- Your settings and savings survive a power cut in the middle of saving: files are written whole or not at all, and a broken settings file is read from the copy before – before, Energy Pilot could start from scratch
- Chargers checked against their integrations' own code: Wallbox no longer pauses when you picked its Pause/resume switch yourself; Hypervolt stops with the option its integration really has and never writes to a schedule session; Peblar is found in other languages and never takes the "always charge" switch; go-e never takes the load balancer's current
- Zaptec: the current is found on the installation (also with the older charger – circuit – installation), not only on the charger; OCPP with several connectors starts and stops the right connector. A charger with everything on itself works as before
- Two Easee chargers on the same circuit: the circuit's limit is left alone, so one car no longer slows the other down. One Easee works as before
- Ohme, evcc and zappi are planned as what they are: full power when on, nothing when off

## 0.125.0 – 2026-11-28
- Works even when your inverter's integration lacks some controls: with the Solarman integration (davidrapan), a Sofar ME 3000-SP / HYD-ES / ZCS 3000SP or a Deye hybrid whose definition file is older or hand-made gets the missing controls written straight to the inverter's registers – the same values the controls would write. Only after reading the registers and checking that they really are that inverter's (its type or serial number, and values that fit); run the test first
- When controls are missing, the app now says which inverter it looks like, which controls are missing in plain words, and on Solarman which definition file has them
- A profile picked by an older version that misses its controls is replaced by the one made for your inverter's model
- Every inverter profile checked against its integration's own code, and fixed where it was wrong:
  - Found also when Home Assistant runs in another language: Huawei (grid charging), Tesla Powerwall, Growatt (cloud), Anker SOLIX, Victron GX, EP Cube
  - E3DC: the mode is sent as text, as the integration wants – before, every command was refused
  - Solis (SolaX Modbus): a grid charge picks "Backup/Reserve", not the variant that blocks grid charging, and the times are always sent with their update button
  - Sofar (SolaX Modbus): the passive values are sent to the inverter with its update button – before, they stayed in Home Assistant
  - Sungrow (sungrow-hass): hold uses Stop where the version has it, which doesn't run out after 30 minutes
  - Sigenergy: hold needs the discharge limit (off by default in the integration) – the app says to turn it on, instead of holding without it
  - SolaX Gen2/Gen3: a sale's 60-minute timer is cancelled on hold and charge too
  - GivEnergy: selling at the planned power, not full power
  - LuxPython with serial numbers in the entity names, SolaX remote control's "(mode 1)" names, Sunsynk three-phase's timer, EcoFlow PowerStream with a name of its own, Victron GX with its newer names
  - Deye (ESPHome) holds 1 % above the level, like the other Deye profiles; MonitorMySolar puts your own feed-in setting back after selling

## 0.124.0 – 2026-11-28
- Ask your AI about Energy Pilot in your own words: "can I start the dishwasher now?", "why isn't the battery charging?", "when does the car charge?", "how much did we save this month?". The Energy Pilot integration (1.4.0) gives Home Assistant's AI assistants (Google, ChatGPT, Claude or a local one) tools to look it up – turn on "Energy Pilot" once in the assistant's settings. Only reads, never controls; without an AI nothing changes
- When is it cheapest to start an appliance: counted for the whole run, with the share your own spare sun covers, never across a gap in the prices

## 0.123.0 – 2026-11-28
- When Energy Pilot lets go of the battery and the inverter doesn't confirm it's back to normal, it tries again every minute - also after a restart - until it takes. You're told if it keeps failing
- While Energy Pilot controls the battery, a sensor you chose that disappears from Home Assistant is no longer swapped for a guess: the battery runs as normal and you're told which sensor is missing
- If the battery's level becomes unknown during a grid charge, the battery goes back to normal instead of keeping the last order
- New profile: Sofar ME 3000-SP / HYD-ES and ZCS Azzurro 3000SP through Solarman (davidrapan), using Work Mode and the timed charge window. Not yet tested on a real inverter - run the test under Control
- Setup no longer asks you to install Solarman when you already have it on one of these inverters

## 0.122.0 – 2026-11-28
- After a gap in the prices, the next step in the plan isn't followed before its time - the battery runs as normal until it begins
- Choosing shadow while a command to the car or the battery is being sent: the rest of that command is no longer written
- Stop-selling: the export limit only counts as put back once it really shows the old value (not just when Home Assistant says done), and it is also put back when stop-selling is turned off
- A battery is only counted as three-phase when the inverter shows both an L2 and an L3 - one alone isn't enough
- "nan" or infinite prices, use or sun never reach the plan
- The night update waits when Energy Pilot controls something but has no plan or no reading of the car
- The night the clocks go back: both prices for 02:00 are kept (one was lost)
- The ledger no longer stops on 29 February, and "Energy Pilot's own part" in all keeps the oldest days
## 0.121.0 – 2026-11-28
- A last check before every battery command: the power is kept within the battery and the export limit, and a command that breaks a rule (grid charging off, quiet hours, at the lowest or grid limit level, over the main fuse already, the level unknown) runs the battery as normal instead - whatever the plan says
- "Car first" with a charger Energy Pilot switches itself: the car now gets the sun while the battery is charging, instead of waiting until the battery is full
- A fixed price (an input_number or a sensor with one figure, no hourly list) is used for every hour, so there is a plan - before there were no prices and no plan at all
## 0.120.0 – 2026-11-28
- Safer control: a plan that has run out (no prices, or the planning stopped) is never followed on - the battery runs as normal until a new plan is there. Before, an old grid charge could go on at full power
- Choosing shadow (or the end of a 24-hour trial) while a command is being sent: Energy Pilot waits for it and then puts the inverter back to normal, so the old order is never written again afterwards
- Stop-selling: if the export limit can't be put back (the connection drops), it is tried again until it works - it no longer stays at 0. It is also put back when you switch to shadow while selling is stopped
- A fixed sell price is now used by stop-selling: paid to sell means selling goes on, a fee above the price means it stops
- Main fuse per phase: a sensor showing "nan" or "inf" is no longer read as a value, and a meter whose three phases have all stood still for 15 minutes (a P1 dongle gone) is no longer trusted
- A battery is only counted as three-phase when the inverter shows its own L2 and L3 - a big single-phase hybrid was counted as three-phase, so the fuse guard allowed too much on one phase
- Days when the clocks change: each price is on its own hour (Nord Pool lists of 23 or 25 prices were spread over 24 hours)
- Power tariff (Belgium, Norway, Sweden): the new peak is counted once, as on the bill, not for every hour over it - plans are less over-careful and never choose one big peak over a few small ones
- Car: an hour with some sun is priced as what it really costs (the sun's share plus the bought rest), so a cheaper grid hour is no longer passed over
- Small batteries and machines: each one takes its share of the sun and of the room under the main fuse before the next is planned
- The solar forecast no longer learns from hours where the sun was held back (selling stopped, or at the export limit) - those looked like cloudy hours and pulled the forecast down
- "Energy Pilot's own part" is shown as a range (e.g. 280–340), since what the power left in the battery is worth isn't certain
- New warning when the inverter refuses Energy Pilot's commands three times in a row
## 0.119.1 – 2026-11-27
- Faster updates: the large part of the add-on (the maths libraries) is kept between versions, so an update only downloads what changed. The first update after this one still downloads it all once
## 0.119.0 – 2026-11-27
- The car's own hours in the plan: tap an hour and choose "Charge the car here" (always used, the rest filled with the best hours) or "Not the car here" (never used). Each charger has its own choice, kept until the car is plugged in
## 0.118.3 – 2026-11-27
- "Charge now" is for one charge: it turns off by itself when the car is unplugged, so the next plug-in follows the plan again. For your own helper, the panel's button and extra chargers alike
## 0.118.2 – 2026-11-27
- GivEnergy (GivEnergy Local) without the battery pause mode (older firmware) is now controlled: keeping the power sets the discharge limit to 0 W, and normal and selling put it back to full (#92)
## 0.118.1 – 2026-11-27
- "Charge now" works again when it's tied to your own helper (an input_boolean): the charger now starts at once, not only the button in the panel
## 0.118.0 – 2026-11-27
- "Car first" with a charger that follows the sun by itself (a Zappi on Eco+ and the like): while the car is plugged in and short of its target, the battery keeps the sun's surplus out, so the charger gets it. If the car takes nothing for 15 minutes, the battery gets the sun again for an hour
## 0.117.0 – 2026-11-27
- Octopus free electricity (Power Up) sessions are found by itself through the Octopus Energy integration and planned as free power, so the battery and the car charge in them - the price sensor doesn't show them
- A car charged by something else (the charger's own app or schedule): the battery's grid charge no longer keeps room under the import limit for car slots Energy Pilot only guessed. Only what the car really draws counts, and the battery still turns down within a minute when the car starts
## 0.116.0 – 2026-11-27
- Main fuse per phase: a meter with a current per phase (SlimmeLezer, HomeWizard P1 and the like) is found by itself, and "Main fuse per phase (A)" shows under Grid. The battery's grid charge and the car turn down within a minute before the busiest phase reaches the fuse - the house can draw unevenly, under the kW limit as a whole but over the fuse on one phase
## 0.115.1 – 2026-11-27
- Battery charge power changed while it charges from the grid: the new power is sent to the inverter at once - before, a charge at full speed stayed at the old current until the next stop
## 0.115.0 – 2026-11-27
- Battery efficiency measured on the grid: each time the battery starts or stops, the jump on the grid meter shows what it really takes and gives, the inverter's own loss included. Shown under "What it has learned" - the plan doesn't use it yet
## 0.114.3 – 2026-11-27
- Car: "Ready at" is back for a car picked from the list that has no ready time yet - the field was hidden, so there was no way to set one
## 0.114.2 – 2026-11-26
- Import limit: the battery's grid charge gives way within a minute when the house suddenly uses more than expected (the oven, the kettle), so the house stays under the limit - the car already did this
## 0.114.1 – 2026-11-26
- Big batteries (over 25 kWh) plan in 1 % steps - a 2 % step was more than the house used in an hour, so the plan charged too little at night. Thanks to @mbuhansen
- The value of what the battery holds at the day's end is learned right: an empty battery no longer looks free (the learned value starts again from neutral, once). Thanks to @mbuhansen
- The sun is sold only when selling beats storing it; Kostal holds the battery with Block Charge while the sun is sold. Thanks to @mbuhansen
- Kostal hybrids: the sun and the battery share the inverter's AC power. Thanks to @mbuhansen
## 0.114.0 – 2026-11-26
- New install: "Would have saved a month" in the savings card the first two weeks - worked out on the home's own last 30 days, the battery on the inverter's own control against Energy Pilot's plan (taken down a little, as the plan knew each day in advance)
- "Ready to take over?" after three days in shadow with the self-test passed: "Try control for 24 hours" - it goes back to shadow by itself afterwards (also after a restart) and says what the day saved, with "Keep controlling"
- Share: a small icon on the savings makes a picture of the month's amount and its days, for Facebook and the like - no names, no address
## 0.113.2 – 2026-11-26
- Two or more batteries: with no spare sun, none of them may charge on "normal" - one can no longer fill itself from the other (each kept the grid at zero on its own, and power went round in a circle)
- The house meter is never swapped while a battery's power isn't read - with one battery missing the meters can't add up, and a right house meter was swapped for one that reads 0 W at night
## 0.113.1 – 2026-11-26
- Sell fee (Settings → Grid, when selling is on): what selling one kWh costs, such as your supplier's fee - taken off every sell price, so the plan only sells when it still pays. Thanks to @mbuhansen
- Kostal PLENTICORE L G3: "G3" is the generation, not 3 kW - the plan no longer holds grid charging to 3 kW. Thanks to @mbuhansen
## 0.113.0 – 2026-11-26
- Things that run cheaply: pool pump. Set its hours a day - it runs them every day, on the sun first and the rest in the cheapest hours before midnight. Turned on by hand it stays on and the time counts. A pool pump on a smart plug is found by itself
## 0.112.0 – 2026-11-26
- Power tariff: "Counts only in" - weekdays, from-to and months. Many grid companies count only daytime hours on weekdays in winter: the month's peak is then measured only in those hours, and the plan charges freely at night and on weekends (up to your import limit)
- Outside Denmark: one field for taxes and surcharge per kWh (energy tax plus your supplier's surcharge, excl. VAT) instead of the three grid tariff fields - VAT is added by itself. It also shows with Home Assistant's own Nord Pool, whose price is the bare spot price, and is added to it
- An "Own tariff" chosen but never filled in no longer hides your own price sensor (there were no prices, no plan, and the shadow days never started counting)
- A change to taxes, tariff or price area is used at once
## 0.111.3 – 2026-11-26
- Savings: today shows what you really paid - power bought for the battery counts when it's bought, and the saving comes when it's used
## 0.111.2 – 2026-11-26
- Cars: the "plugged in" sensor can be picked from the integration your car's battery level comes from, whatever the brand (Lynk & Co's charger connection status couldn't be picked). "Not plugged in" counts as not plugged in
- The inverter's own grid limit (peak shaving) set lower than your limit here is found in the settings check - the inverter turned the battery down by itself at that number. "Fix it" sets it to your limit
## 0.111.1 – 2026-11-25
- Setup: what was found is shown with its numbers live and in words ("discharging 3.0 kW", "buying 515 W"), with a green "The numbers add up" or a red line when a sensor looks wrong. "Fix" opens just that one choice; all sensors are behind "Show all sensors"
- No internet: after 15 minutes the app says so (and the Problem sensor turns on) - the plan runs on the last known prices and its own guesses, and everything at home is still controlled. With an inverter controlled through its maker's cloud it says the battery can't be steered until the internet is back
- Your own setup with scripts: a short example in the app, and a full guide with all four scripts in the Documentation tab
## 0.111.0 – 2026-11-25
- Sigenergy: hold no longer charges from the grid ("Command Charging (PV First)" is a grid charge) - it is self-consumption with discharging at 0
- Tesla Powerwall and Enphase: hold sets the reserve to the level rounded down and turns grid charging off - a reserve above the level made them charge from the grid
- Huawei: a forced charge is always ended with the integration's stop service - without the "Stop forcible charge" button it ran on into the dear hours
- SolarEdge: "Advanced Power Control" is turned on when there. GivTCP: "Enable charge target" is turned on to charge. Sunsynk add-on: the other entity names (Prog1 charge option, Set SoC timezone1) are found too
- Luxpower: the settings check no longer offers the level Energy Pilot holds at as your minimum (it could ratchet it up)
- Ohme and myenergi zappi are handed back to their own mode (smart charge / Eco+) when Energy Pilot lets go
- New profiles: Victron through Home Assistant's own Victron GX integration, Luxpower (LuxPython), Solis FB00+ (SolaX Modbus), SolaX Gen4+ by remote control (picked by hand) and Canadian Solar EP Cube
- Your own setup can run your own scripts for each step (normal, hold, charge, and an optional sell), with the plan's target, level and power as variables - for any inverter without a profile
- Self-test: cloud inverters (Fox cloud, Growatt cloud, Anker, EP Cube) get 10 minutes to react, and a nearly full or cold battery is judged more gently
- The plan knows the inverter's AC power (from its rated-power sensor or its model's name): it doesn't plan to charge from the grid or discharge faster than the inverter can
- Without Solcast, the plan learns the forecast's own poor days and counts on a little less sun when the forecast is unsure
- Water heaters with a temperature of their own heat 10 °C extra on sun that would otherwise be sold cheaply, and go back when it's gone
## 0.110.3 – 2026-11-25
- Savings: "Sun and battery" today now counts the power still in the battery at what it cost, like "Battery" does - it could show less saved today than the battery alone
## 0.110.2 – 2026-11-25
- Easee (and other known chargers) with your own start/stop switch chosen: the charger keeps its own control of the current, pause and resume, and your switch starts and stops it as well. Before, only the switch was used and the current was lost
- Sofar (ZCS Azzurro) on the new Solarman integration is no longer called the old, read-only one, and the hint says "Deye / Sofar" instead of "Deye"
- Self-test: a failed step says why without names (the kind of refusal, or where the controls came from) - so faults can be mended from the data
## 0.110.1 – 2026-11-25
- Cars: the "plugged in" sensor list shows only sensors from the car's own integration (Tesla, VW, Kia …), never the charger's - the charger already tells that a car is in it. A line under the field says to pick None when the car isn't in Home Assistant
## 0.110.0 – 2026-11-25
- More cars than chargers: a list of cars under Settings → Car, each with its own name, battery level and "plugged in" sensor (when the car is in Home Assistant) and battery size. A car without Home Assistant needs only a name and a size
- Each charger finds the car in it by itself: the car whose own sensor says it is plugged in; else, once each car has 3 charges behind it, by the power it takes (only when the cars charge clearly differently); else the same car as last time
- "Car in the charger" on the car card, the dashboard card and in the companion: pick it with one tap - it stays until the car is unplugged
- The charger uses the level, size, target, ready time, at most and 100 % for the trip of the car in it
- Under Settings each car shows what it takes ("Takes about 3.7 kW, 5 charges")
- Without a list of cars nothing changes
## 0.109.0 – 2026-11-25
- Extra cars like the first one: pick the car's battery level (and its size) under Settings → Car, and it charges to a target in % instead of a set number of kWh. Its card has the level, the target (60–100 %), 100 % for the next trip (off by itself when the car leaves full), Charge now and Ready at
- "Charge now" on an extra car acts at once, not at the next round
- The dashboard card shows every extra car under the first: level, planned hours and buttons
- Companion 1.2.0: each extra car gets its own entities - Charge now, Ready at, Charge to (or At most), 100 % for next trip and Next charge - named after the car
## 0.108.1 – 2026-11-25
- New profile "Deye / Sunsynk (Sunsynk add-on)": the kellerza Sunsynk add-on's six programmes (Prog1 capacity, Prog1 charge, Use timer). Found by itself - a Deye on the add-on no longer gets the Solarman profile, which has none of its controls
- Controls with Home Assistant's "_2" at the end (a re-added integration, e.g. select.rc_force_charge_discharge_2 on Solis) are now found by every profile
- Savings: a battery reading that can't be real (above 50 kW - a wrong unit, W taken as kW) is no longer counted. A day that was counted that way (thousands saved in one day) is set to nothing, once
- "Move the integration to the Marketplace": the address is on its own line again, not one letter per line
- The charging curve has names on its axes (battery level, charging speed), and the card is in French, Swedish and Norwegian too
- House model: learning with exactly one week of data no longer crashes (#59)
## 0.108.0 – 2026-11-25

- New optional role "Other generation (wind, hydro …)" under Sun: power made on the spot that can't be switched, such as a small wind turbine. It counts in the energy balance (house, surplus for the car, savings) and shows in the flow as "SUN · OTHER", but stays out of the solar forecast, solar learning and the shared hours. No forecast for it yet: the plan uses it as it comes
- English outside the app: the add-on's name, description, sidebar title and docs tab are now in English (Energy Pilot), and the texts on sensor.energipilot follow Home Assistant's language instead of falling back to Danish. The companion device is called Energy Pilot (existing entity ids stay)

## 0.107.8 – 2026-11-24

- Savings, "Energy Pilot's own part": power bought cheaply and still in the battery at the end of the day no longer counts as a loss. The comparison with the inverter's own control now counts what each battery holds more than the other at what that power cost. Earlier days keep their old figure

## 0.107.7 – 2026-11-24

- Home Assistant's Mac app: tapping a time field (battery targets, your own tariff, "ready by") no longer crashes the whole app. In the Mac app only, time fields are plain text (07:30); "730" or "7.30" is understood. Browsers and the phone apps keep the normal time picker

## 0.107.6 – 2026-11-24

- Wallbox: "Ready" means no car is plugged in (and "Locked" that it can't charge) - the self-test no longer runs without a car and calls the charger broken. The same for Peblar's "no EV connected"
- Self-test "normal": a battery resting at your own minimum is no longer a fault (it used a fixed 20 %, so a Sungrow at 30 % failed)

## 0.107.5 – 2026-11-24

- Battery tile on the front page and in the card: kWh in the battery is the big number, with the % and what can still be used down to your minimum below it. The whole tile now updates live, not just the % (#47)

## 0.107.4 – 2026-11-24

- A Deye whose model fits but that has none of Solarman's controls (through deye_modbus or Solar Assistant/MQTT) no longer gets the Solarman profile - the self-test found no controls there (#62, #63, #64)
- Self-test, selling from the battery: when the battery discharges but nothing is sold, it says "export limit, or the house used it" instead of a fault (#61)
- The shared house model can be fetched again (the report service answered every GET before reaching it)

## 0.107.3 – 2026-11-24

Thanks to mbuhansen for all four:

- After a start, the controls are looked up before the first plan - selling is no longer shown as blocked until the next round (#56)
- Fixed by itself: an OK button next to Undo hides the line and keeps the fix (#54)
- Detailed plan: a running total hour by hour, starting from what today really cost so far, and a sum for each day (#55)
- Detailed plan: an hour at the battery's floor says "Holding", not "Covers the house" (#57)

## 0.107.2 – 2026-11-24

- A profile chosen by hand that finds none of its controls, while another profile fits, is replaced by the one that fits (Fox ESS through Modbus with "Fox ESS (cloud)" chosen found no controls). The choice in Settings shows it, and the change log says Energy Pilot changed it

## 0.107.1 – 2026-11-24

- SolaX read through its own integration and controlled through SolaX Modbus (two devices): the SolaX Modbus controls are now found, instead of "7 controls missing" and a self-test that found no controls

## 0.107.0 – 2026-11-23

New brands:
- SolaX Gen2/Gen3 and Growatt through SolaX Modbus - picked by their own controls, Gen4 and later keep their profile
- Off-grid inverters through ESPHome (Growatt SPF, SRNE, Voltronic/MPP): grid or battery first, and charging from the grid
- Luxpower / EG4 through MonitorMySolar, Zendure SolarFlow/Hyper (Zendure-HA), EcoFlow PowerOcean (local Modbus), Marstek Venus (local API), and Voltronic/Axpert over MQTT (chosen by hand)
- Kostal (its own integration) and the old Solarman integration only read: a button now opens the integration that can control them

Fixes:
- Homes with Powerwall, Solis, GoodWe (SEMS) and a few others lost all their checks and warnings - two lists had the same name in the code
- Huawei: charging from the grid turns on "Charge from grid" (and its limits) while it charges, and puts your own values back after
- SolaX through Home Assistant's own integration (read only): says to install SolaX Modbus instead of failing
- Wallbox: starting a charge no longer pauses the charger ("pause/resume" is on while charging)
- A known charger (Wallbox, Zaptec, Peblar, Hypervolt …) keeps its own way to start and stop, also with its switch chosen by hand
- The car's self-test is skipped when the car isn't plugged in, instead of counting as a fault

Learning together:
- The shared house model trained every night on the homes that share their hours can now be used as a third forecast. It is sent out only when it clearly beats the homes' own forecasts on days it hasn't seen, is checked before use, gets no say in a home for three weeks, and loses it again by itself if it misses. Until there's enough data, nothing changes
- The shared start values for the nightly tuning now reach Energy Pilot (they were left out)

## 0.106.1 – 2026-11-23

From the nightly self-test reports:
- Anker SOLIX through Anker's own integration (Solarbank 4 E5000 Pro and others, local Modbus): its own profile - found and controlled by itself (#51)
- Deye single-phase (SG0*LP1) through Solarman: holding the battery sets the limit 1 % above the level now - it kept discharging at the level itself (#53)
- SolarEdge (Modbus Multi): holding stops discharging and lets the sun cover the house first; only the timer and the command are written again every 30 minutes, so the inverter's flash isn't worn; homes without battery control get a hint where to turn on Storage Control (#50)
- FoxESS H3 Pro / H3 Smart: the self-test says when charging fails because of a known bug in the FoxESS integration (#1244, fixed there but not released), and a sale the sun covered is tried again another time instead of failing (#52)

## 0.106.0 – 2026-11-23

- The companion integration can now come from the Marketplace (HACS): repository Clahen86/energy-pilot-companion. Then it serves the dashboard card itself and the app never touches it - the first step to the app needing no access to Home Assistant's folder. Have it from the app? The front page shows how to move it, in three steps
- The add-on only answers Home Assistant itself and its login (ingress): other containers on Home Assistant's network can't reach the panel
- Dashboard card: a new **Status** view (what it does now and why, what comes next, battery, house and price - small, for a phone), the battery's level the next 24 hours in the Battery view, and the car folded to one line when it isn't plugged in
- New entities: **Problem** (on when something needs a look), **Price level** (cheap / normal / dear) and **Battery health** (what it holds against its label)

## 0.105.0 – 2026-11-23

Safety and honesty - after a careful review of the code by a user:
- Yesterday's use hour by hour and your area (about 10 km) are sent only when you say yes. The front page asks once and tells you what you get for it (the sun forecast corrected by your neighbours' sun, a warning when the power is out nearby, better forecasts for everyone). It's under Settings too
- Shared fixes go out only once the developer has approved them, and a shared fix can never turn charging into selling or the other way round, or pick a mode that could take the house off the grid
- Changes are only taken as JSON from the panel itself, so another web page can't turn control on or change the settings
- Docker: the panel asks for a password (EP_PASSWORD, or one written to the log at the first start)
- The add-on no longer reads other add-ons' configuration
- The README says exactly what is sent, and what the add-on may reach

Plan:
- A big battery covers the whole house in the plan, not one 2 % step of it with the rest bought (#45, thanks @mbuhansen)
- No "tomorrow's prices are estimated" when all of tomorrow is known (#46, thanks @mbuhansen)
- Charging hours on the chart can be tapped again (#47, thanks @mbuhansen)
- Plan → "Detailed plan": hour by hour what the battery does, bought and sold, and the cost (#48, thanks @mbuhansen)

## 0.104.2 – 2026-11-23

- Sungrow (mkaiser Modbus): back to self-consumption, the forced charge/discharge command is set to "Stop (default)" too, as mkaiser's own scene does. Left on "Forced charge", the battery kept charging from the grid after a charge (#42)
- Car: a "ready at" from a timestamp sensor (evcc's departure time) shows as local time - it said "2026-" (#43, thanks @mbuhansen)
- Settings > Car: pick the charger once, and its power, plug, charged energy, car level and departure time are filled in from it. evcc's loadpoints are listed too (#44, thanks @mbuhansen)

## 0.104.1 – 2026-11-23

- Fox ESS through its cloud (the foxess integration) has its own profile: it was taken for Fox ESS Modbus by its names, so "Force Charge" was refused and charging and selling never worked. Charging and selling now go through Fox ESS's Mode Scheduler, and the scheduler is turned off before the work mode is changed
- The self-test says "found no controls" when a step had nothing to send, instead of "no reaction" from the inverter

## 0.104.0 – 2026-11-23

Finding your setup - learned from a Fox ESS house in the UK ("Export not shown") and the shared setups:
- The meters must add up: sun + grid = house + battery. When they don't for two hours, Energy Pilot finds the one sensor that makes them add up (or a battery or grid read the wrong way round) and uses it - shown with an undo. If nothing fits, it says so
- Grid power as two one-way sensors (Fox ESS "Grid Consumption" + "Feed-in", "import" + "export" power): buying less selling, so selling shows. Before, only buying was seen
- The grid's buying sensor was taken for the house's use (Fox ESS), so the house forecast learned the night charging as the house. Never again - and the inverter's plainest-named sensor wins, not the first one in the list
- Another sensor chosen: the house forecast learns from it within minutes, not after a day
- Never taken for the house battery: Hive, a car through EUDA or any sensor with a car's VIN, an energy meter's own battery, garden, leak, humidity or window sensors - and "battery level" alone only with a home battery's power found
- Never taken for the car charger: an e-bike, a scooter, a mower or a robot
- Never taken for another part: a generator or a solar string for the battery, "energy flow" or the grid for the sun, a "load" for the grid, "solar to house" or the battery's output for the house
- New profiles (being tested): GivEnergy through GivTCP, Anker SOLIX (Solarbank 2/3/4, Max AC)
- GoodWe through SEMS and Solis through its cloud: a button that opens the integration that can control them
- Undo now works for "a sensor stopped answering"
- Shared setups send up to 60 controls per device (the ones in use first) - a Fox ESS's switches were cut off

From @mbuhansen - thank you:
- New profile (being tested): Kostal Plenticore through Kostal Plenticore Battery Control (Modbus). The plan stays inside the inverter's own minimum and maximum SoC, its top battery power is used, the main fuse is read from the integration, and the self-test waits while the inverter wakes up at night
- Car: a field for the battery's size; a plug-in hybrid's small battery is learned; evcc's size is used until then; the plan counts on the power the car really takes (a car on one phase behind an 11 kW charger takes 3.7 kW)
- evcc gets its own planning ("smart") back when Energy Pilot lets go of the car - it stayed at "off" or "now"; and a hint when no charger controls are found

## 0.103.0 – 2026-11-22

Learned from what users' setups look like:
- Controls are also found by the integration's own key, so entity names in Swedish, Italian or any language work (a Swedish Wallbox wouldn't start)
- Sungrow with mkaiser's Modbus package: its battery controls have no device and were never found - now they are
- New profiles (being tested): Sungrow (sungrow-hass), myenergi libbi, Marstek Venus, Luxpower (lxp_modbus), E3DC
- Finding your setup: a door lock's or a tablet's battery is never taken for the house battery, a solar sensor (Kostal) or an energy sensor (kWh) never for the car charger's power, and a power sensor never for the feed-in price
- A battery integration that can only read says so - with the one that can control it (Powerwall → Teslemetry, Solis cloud → Solis Modbus, GoodWe SEMS → GoodWe local) - and a battery another system already runs (Zendure with omnibattery) is left to it

## 0.102.3 – 2026-11-22

- What if and Electricity deals: amounts in whole money ("61 kr" instead of "61,00 kr"), the cheapest deal stands out, and the deal links are easier to see
- The charging curve's "100 %" is no longer cut off
- README: the new features, with new pictures

## 0.102.2 – 2026-11-22

- Pick your own electricity deal right away: under Settings → Electricity price ("Your deal"), and on the deals card, which now shows from the start ("collecting data – the comparison comes in X days") instead of only after 7 days

## 0.102.1 – 2026-11-22

- "Plan vs. real" could stay empty: one broken line in the plan log (left by a power cut) stopped the reading, so every plan after it was missing - and the log was never trimmed. Broken lines are now skipped and the log cleans itself up. The chart is back the morning after updating

## 0.102.0 – 2026-11-22

Ideas many people know from other battery planners, made to work by themselves - no new settings to learn.

- The car and the house battery: the car's charging is now part of the battery plan. The battery only helps the car with what the house won't need before the sun or cheap power fills it again - never on a dear evening, and the morning is always kept for the house. "Right now" says which it does. Without grid charging, a charger that can be turned down (Keba, Easee …) gives the battery the sun first
- An unsure sun forecast (Solcast's poor day far below the expected) makes the plan count on a little less sun
- Gentle charging: when hours cost about the same, the battery charges calmly over them instead of at full power in one
- Nobody home for a day: the plan counts on the house's standby use until someone is back
- A cold battery charges slower - learned from its own temperature, and shown as a curve with the slowdown near full
- A limit on selling is found by itself, and the plan keeps room in the battery for sun that would otherwise be lost
- Your own hours: tap an hour in the plan and choose Charge here, Sell here or Keep the power
- A water heater on a switch is found by itself and rests in up to 4 dear hours a day - the water stays hot
- What if: a new card shows what a bigger battery, more panels or no battery would have meant on your last 30 days
- Electricity deals: which deal would have been cheapest for your use, each worked out with its own battery plan - all deals in Denmark (elpris.dk), Octopus in the UK, every retailer in Australia, Italy's open offers, US utility tariffs; elsewhere hourly against fixed. Pick your own deal to see what you'd save. Hide it with ✕
- Octopus Power Down (Saving) Sessions are joined by themselves and planned for
- Hypervolt chargers can be controlled
- A report now carries the last 48 hours, so a problem can be replayed

## 0.101.1 – 2026-11-22

- Fox ESS (Modbus): selling from the battery could do nothing - the hold step had set the on-grid minimum to the battery's level, and selling didn't put it back. Selling now sets your own minimum first
- A car's battery is no longer taken for the house battery when the car comes in through MQTT (TeslaMate) or a data service - any device a car maker made. Tesla Powerwall and BYD Battery-Box still count
- Another appliance's power (an aircon, a heat pump, a dryer …) is no longer taken for the car charger's
- Settings tell you when the car charger's power looks like another appliance, or when the house battery's level comes from a car or a phone - picked earlier, now pointed out (never changed by itself)

## 0.101.0 – 2026-11-22

- A better start for new homes: until its own nightly test has run on 5 of its own days, a new home starts from the settings that similar homes found for themselves - only homes with the same inverter brand, country, battery size and car or not, and only when at least three of them agree. Brands are never mixed. From then on the home's own test takes over as before, and homes that already found their own settings are left alone. The panel shows "starting from X similar homes" while it's in use

## 0.100.0 – 2026-11-22

- Update automatically: a card on the front page offers to turn on Home Assistant's own "Auto update" for Energy Pilot, so fixes come by themselves. Only when you press "Turn on" - "No thanks" keeps it away, and it can be turned off again under Settings → Add-ons

## 0.99.6 – 2026-11-21

- A phone's battery is never taken for the house battery, not even when it was picked by hand: Energy Pilot then finds the real battery by itself, and phones are no longer in the list. A picked phone had left the battery without a profile, so nothing was controlled (found in a tester's report)
- The test no longer fails "Charge from the grid" on a battery that can't charge from the grid (EcoFlow PowerStream, Megarevo): the step is skipped and says why - the station charges through its own AC charging, for example a smart plug under Things

## 0.99.5 – 2026-11-21

- The inverter's own time slot (Growatt, GivEnergy) now also starts 2 hours back, so a clock that runs slow - not only fast - can't keep the charging from starting. With a right clock nothing changes: the slot is only turned on when the plan's block begins and off again when it ends

## 0.99.4 – 2026-11-21

- An inverter clock that runs wrong no longer stops the charging early: the inverter's time slot now ends 2 hours after the plan's block (Energy Pilot still ends the block itself on time). A Growatt whose clock was 70 minutes ahead - never moved to winter time - left its slot early and covered the house from the battery instead
- Growatt: the work mode is written first and the time slot last, so SolarAssistant's all-day "Battery first" slot can't put itself over Energy Pilot's
- When the inverter leaves what it was told by itself, Energy Pilot notices within a minute instead of up to five
- In countries with summer time: for a week after the clocks change, a note asks you to check the inverter's own clock (only for inverters steered by time slots - Growatt, GivEnergy, Alpha ESS)

## 0.99.3 – 2026-11-21

- Charge windows follow the plan's whole block: the inverter's time slot runs from a little before the block began to where it ends, and is written once instead of being moved every quarter. A Growatt went back to Load first for minutes each time its slot was moved to start at the current quarter, so the battery stopped charging and covered the house instead. Also for GivEnergy and Alpha ESS. A window still never runs more than 3-4 hours ahead, so an order can't be left standing if Energy Pilot stops

## 0.99.2 – 2026-11-21

- Fewer writes to the inverter while the battery charges from the grid: small changes in the charge power (under 5 %) and the stop level (up to 3 %) are no longer sent, and the same values aren't written again just because the battery's level rises. Changes between charge, hold and normal still go at once, and inverters that forget their settings (Victron, Solis) still get everything written as before

## 0.99.1 – 2026-11-21

- Learns your panels: on clear days Energy Pilot sees how your production spreads over the day and bends the solar forecast hour by hour to match - which way the panels face, the tilt, and shade at certain hours are all included. Settings now show what it found (for example "facing south-west, shade 15–16"), and point it out if the solar forecast seems set up for another direction. Nothing is changed in your setup
- Tests its own settings every night: the last 14 days are replayed with slightly changed settings, and it moves one small step only when that would clearly have cost less - within fixed limits, and back to standard if that turns out best. Shown in the learning card; can be switched off under Battery → Advanced

## 0.99.0 – 2026-11-21

- Today's savings count the power in the battery at what it cost: charging overnight for the evening no longer looks like a loss in the morning (asked for by a tester)
- A car's battery level through Tibber, GWM Ora, MG (SAIC) or VW Connect is no longer taken for the house battery (found by the shared setups)
- Sensor finder: when Energy Pilot can't find a sensor by itself, it uses what other installations with the same integration use - learned every night from the shared setups, sent out without an app update. A home that works today isn't changed
- Daily control counts as a test: when the battery has done what it was told for a few minutes, that order counts as working for its profile - so profiles get confirmed without anyone pressing a button
- Test by itself at night (in the test card, off unless you turn it on): a new or mended profile is tested between 2 and 5 am while Energy Pilot isn't controlling the battery - the same test as the button, at most 1 kW
- When a test step fails because a control went offline, the report says which kind of control it was

## 0.98.0 – 2026-11-21

- Honest savings: the savings card now also shows Energy Pilot's own part - measured against the same battery left to the inverter's own control (the house first, charged by the sun only), with the same house and sun. Any battery saves something on its own; this is what the planning adds on top

## 0.97.0 – 2026-11-21

- Safer: an order to the inverter (charge from the grid, sell) now runs out by itself after about an hour and is moved on every quarter. Should Energy Pilot, Home Assistant or the network stop, the inverter goes back to normal on its own instead of charging or selling all day (Growatt, GivEnergy)
- Safer: when Energy Pilot is stopped or updated, it puts the battery back to normal first
- The sky network only counts installations that have shared for at least a week, and a power cut nearby must be seen twice in a row before the battery is kept full
- Sharing now also sends yesterday's use, sun, battery and price hour by hour (when sharing is on), so the models can be trained on all houses. The share text says so
- No AppDaemon folders as default options any more

## 0.96.0 – 2026-11-21

- Shared knowledge: a new Energy Pilot starts from what others have learned - the sun forecast's correction, the battery's real efficiency and how it slows down near full - and moves to its own numbers over two weeks
- Sky network: every quarter hour the sun against the forecast is shared for an area of about 10 km. Clouds seen by houses upwind adjust your sun for the next three hours
- Power cuts nearby: when several houses within 30 km lose the grid, the storm watch (if on) keeps the battery full for three hours
- Houses like yours: under the share switch you see what similar houses saved this month, and whether a feature like selling from the battery pays more
- The battery's health: its usable capacity compared with others of the same model
- Fixes found for a charger are shared like the inverters' (confirmed by three installations), and a fix your own test found is now used in daily control
- Grid tariff: when three neighbours with the same grid company typed in the same tariff, a new user gets it by itself
- All of it under the one share switch, with a short text saying what is shared

## 0.95.4 – 2026-11-20

- No prices at all (the market's data is late, as in NL on 20 November): the battery now runs as normal - the house first - instead of staying in its last order, and the home page says so. When the prices are back the plan takes over by itself

## 0.95.3 – 2026-11-20

- Fixed: a battery power sensor in watts could be taken for kW while the battery sat idle (a few watts). The house then looked like hundreds of kW and nothing was sold from the battery. Sensors that say W are now taken at their word, and a wrong guess is put back by itself as soon as the sensor reads hundreds

## 0.95.2 – 2026-11-20

- Home Assistant now downloads the ready-made app instead of building it on your machine: faster updates and no build leftovers on the disk

## 0.95.1 – 2026-11-20

- Ready-made app images are now built on GitHub for amd64 and aarch64 (no change to the app itself)

## 0.95.0 – 2026-11-20

- Charging power can now be a kWh counter (e.g. Monta's "Charged total") for chargers without a live power sensor - the power is worked out from how fast the counter rises
- The counter's history is used too, so the car is taken out of the house's use when learning

## 0.94.3 – 2026-11-19

- Fox ESS: the work mode is found as "Self Use" or "Self-Use", so other Fox integrations than foxess_modbus can hold and go back to normal too

## 0.94.2 – 2026-11-19

- Fox ESS Modbus: force charge and force discharge power are sent in kW, as the inverter wants - selling from the battery was refused before

## 0.94.1 – 2026-11-19

- The headline says "Planned" when the battery should cover the house but has stood still for 5 minutes while the house buys from the grid
- Victron: a persistent ESS limit "Max inverter power" at 0 is pointed out - the battery can't discharge then; Energy Pilot never changes it
- Self-test: "Back to normal" only passes when the battery really covers the house

## 0.94.0 – 2026-11-19

- "Use of the battery" in the battery settings: spare the battery (as before), in between, or most saved - how much of the battery's wear a move must pay for. An own wear number still wins
- The graphs show quarter and half-hour prices as they come - the plan, the car and the dashboard card - not just the hour's average

## 0.93.0 – 2026-11-19

- Own profile for an inverter Energy Pilot doesn't know: search its controls (likely ones first) and pick a select's option or a value with one tap - off-grid, factory reset and firmware are never offered
- A price from a select (Peak / Off Peak) is flagged: it's a name, not a price - use your own tariff plan
- evcc charging points are started and stopped by their mode (now / off)
- A battery level, battery power or solar sensor that has been unavailable for half an hour is swapped for one that works, with undo
- A skipped self-test is offered again after two weeks

## 0.92.3 – 2026-11-19

- Front page says why the sun goes into the battery instead of being sold: what it is worth later (used or sold) against the feed-in price now

## 0.92.2 – 2026-11-19

- Fox ESS Modbus: battery power from the two sensors "Battery Charge" and "Battery Discharge" - charging no longer reads as 0, so the self-test sees it
- "Why it holds" also shows the battery efficiency the plan counts with
- "What's new" after an update, and the update card lists the changes of every version it brings

## 0.92.1 – 2026-11-19

- Self-test text says it won't sell when selling is turned off

## 0.92.0 – 2026-11-18

- Says why the battery is kept for later
- Never sells from the battery below what buying it back costs
- Learned efficiency at most 95 %

## 0.91.0 – 2026-11-18

- Pause and resume for machines that carry on after a power cut
- A fuller car card (sources, planned hours, this charge)

## 0.90.3 – 2026-11-17

- Auto-fix: a stuck house or grid meter is never swapped for a one-phase meter

## 0.90.2 – 2026-11-17

- A hold only because the sun covers the house runs the battery as normal

## 0.90.1 – 2026-11-17

- Easee: also set the circuit's dynamic limit, so the charging current follows the plan

## 0.90.0 – 2026-11-17

- Help answers: your own question on top, pictures in replies

## 0.89.2 – 2026-11-17

- Ledger: the day 0.89.0 started also gets the battery's saving from before

## 0.89.1 – 2026-11-17

- Sun and battery savings: earlier days start with the battery's saving

## 0.89.0 – 2026-11-17

- Savings card: switch between battery and sun + battery, remembered

## 0.88.0 – 2026-11-16

- Sell the sun instead of storing it when that pays more

## 0.87.2 – 2026-11-16

- Charged this session from the plug-in really works (missing import)

## 0.87.1 – 2026-11-16

- Replan: first price change wakes the round at once
- Price entity must be a price (not an update entity), Octopus car level is no house battery
- README: Help tab, plan vs. actual
- Charged this session counts from the plug-in, also after a restart

## 0.87.0 – 2026-11-16

- Plan vs. actual chart, Help tab

## 0.86.8 – 2026-11-16

- New plan as soon as prices change

## 0.86.7 – 2026-11-16

- Get help: a message you send shows at once, until GitHub lists it
- Messages you send show at once

## 0.86.6 – 2026-11-16

- Plan tap: values rounded again (a local num shadowed the formatter)
- Battery tile shows kWh now and of the capacity
- Battery kWh on the front page, plan values rounded

## 0.86.5 – 2026-11-16

- Statistics: a battery without a profile sends its integration's name (e.g. sunsynk)
- Worker shows unknown battery integrations
- Statistics name the integration of unrecognised batteries

## 0.86.4 – 2026-11-16

- Easee/Huawei/GivEnergy: device_id stays in the action's data (text, not a list)
- Sell stop steps aside while the battery sells or is tested
- Easee device_id fix, sell stop pauses while the battery sells

## 0.86.3 – 2026-11-16

- Victron/Solis/SolarEdge: every value written each round, so an unchanged one (max charge power) never goes stale
- Victron ESS values never go stale while charging

## 0.86.2 – 2026-11-16

- Car: a charger switch without a plug sensor (smart plug) counts as plugged in
- Smart plug chargers work without a plug sensor

## 0.86.1 – 2026-11-16

- Plan: battery also in kWh when tapping an hour
- Battery in kWh in the plan

## 0.86.0 – 2026-11-16

- Colour themes - Standard, Neon, Nordic, Forest and High contrast, each in dark and light (Settings, kept on the device)

## 0.85.3 – 2026-11-15

- Car card shows the plan's real times (quarters), a real car icon, the ring fills like water to the car's level or this charge, a clean ready marker instead of the flag

## 0.85.2 – 2026-11-15

- Charge now tells the charger at once instead of at the next round

## 0.85.1 – 2026-11-15

- A new look for the car card (ring, ready time, the night's charging hours, sun or grid flow, Charge now button), the car above the battery card

## 0.85.0 – 2026-11-15

- A new look for the battery card - ring with the level and the minimum, a clean timeline with the dear hours and sunrise/sunset, one gauge for the dear hours, a calmer week

## 0.84.1 – 2026-11-15

- Phase switching also by a 'force 1 phase' switch (Peblar) and local names, Growatt cloud profile, FoxESS holds in Self Use, zone names no longer hide integration words in setup info

## 0.84.0 – 2026-11-15

- Switch between 1 and 3 phases on the sun's surplus (chargers with their own phase choice), Sun only never buys from the grid

## 0.83.2 – 2026-11-15

- Car ready time read in any format (no more plan stop), self-test says when a device went offline and puts its settings back once it returns, inverter battery limits in diagnostics

## 0.83.1 – 2026-11-15

- The inverter's own lowest battery level: named when the battery won't follow, and a settings check that offers to use it
- Spots when the inverter's own lowest battery level stops the plan, and offers to use it

## 0.83.0 – 2026-11-15

- Choose how small grid flows to hide (30-200 W) and short sync draws no longer show as buying
- Store and update links open right inside Home Assistant

## 0.81.0 – 2026-11-15

- Revert "0.82.0: natural energy scenes and animated flow in app and dashboard cards"

## 0.82.0 – 2026-11-15

- Battery card: next step follows quarter slots
- Sun share shown once measured
- Natural energy scenes and animated flow in app and dashboard cards

## 0.81.0 – 2026-11-15

- New battery card - next step, ready for the dear hours, sky graph with sun forecast and events, tap for details, sun share, essentials-only runtime, records and the week
- Savings above it, settings check only in settings

## 0.80.2 – 2026-11-15

- AlphaESS guide when a period is missing in its app (test and settings check), Alpha ESS tested
- A solar forecast alone no longer counts as a battery in setup info

## 0.80.1 – 2026-11-15

- A battery that can only be read (Powerwall local, SolarEdge cloud, FusionSolar) - one quiet line with the integration that can control it

## 0.80.0 – 2026-11-15

- GoodWe: the grid's sign known (plus when selling) when it can't be found from the house's balance
- GoodWe EMS profile (EMS mode with a power limit, the experimental GoodWe integration)

## 0.79.0 – 2026-11-15

- GoodWe as a built-in profile (operation mode with eco power and level)

## 0.78.2 – 2026-11-15

- Setup names - people found also with æ/ø/å (like Home Assistant's own ids), rooms stay
- Worker: installs and devices counted apart

## 0.78.1 – 2026-11-15

- Storm watch: official warnings from Meteoalarm, DWD, Météo-France, Environment Canada, GDACS, NWS, BOM, MetService, MET, Met Office and NHC
- AlphaESS - a charge period never runs over midnight (split before and after it)

## 0.78.0 – 2026-11-15

- How long the battery lasts (home, dashboard card, sensor) and storm watch (off by default)

## 0.77.2 – 2026-11-14

- Setup - the maker and model also from the other entities, the charger's device or the integration

## 0.77.1 – 2026-11-14

- Report worker: choices shown as choices (not turned on), versions separated
- Setup names nearly whole (only people, rooms, zones, home and device names swapped)
- Charger profile, price integration, no empty test

## 0.77.0 – 2026-11-14

- Report worker: newest version from the tags too (not only Releases), asked again every hour
- How it is set up for the developer (names cleaned, or full with Share my setup)
- Worker: setups section, newest version on the page

## 0.76.1 – 2026-11-14

- Stop selling: chosen from the brand when turned on, a test with the guide, diagnostics when it fails
- AlphaESS - longer test for the cloud, the integration's error shown with what to do, an error from a service no longer counts as done

## 0.76.0 – 2026-11-14

- Stop selling solar at negative prices

## 0.75.0 – 2026-11-14

- Worker: count installations per app and country (from the connection), and a private /stats page
- Worker /stats: everything on one page - Energy Pilot inverters and self-tests, Madplan, app errors, help messages
- Update card (new version, your error fixed) and the version in the daily question

## 0.74.0 – 2026-11-14

- Receiver: Appliance Watch
- Suggestions of the other apps (fits your home, from the same developer)

## 0.73.3 – 2026-11-14

- A machine Appliance Watch knows - Runs cheaply uses its real programme (minutes and kWh)

## 0.73.2 – 2026-11-14

- Receiver: House Chat
- Alpha ESS for the newer integration - hold is a discharge window away from now, charge carries its power, normal never deletes a period, windows never overlap

## 0.73.1 – 2026-11-14

- Receiver: Replace Device, Update Guard, Database Doctor and Heat Pilot
- Errors from Home Assistant restarting or the network (502, timeout, no connection) are not reported

## 0.73.0 – 2026-11-14

- Close on answers, answers go away by themselves, asked every 10 minutes the first week

## 0.72.1 – 2026-11-14

- Tests: skip the sklearn check where it isn't installed (CI)
- A new answer always gives a notification, also when the page is open
- README

## 0.72.0 – 2026-11-14

- A comment on an app-error issue reaches the installations that had the error

## 0.71.1 – 2026-11-14

- Learning models off quietly on a CPU that can't run them, with a note

## 0.71.0 – 2026-11-14

- Receiver: several apps (Energy Pilot ⚡ and Madplan 🍽️) each with its own badge
- Madplan: offers per chain (alarm at 0 from several homes), items the search did not find, errors, weekly overview
- Answers to Get help in the app, Alpha ESS times in whole quarters

## 0.70.0 – 2026-11-14

- Learn together: anonymous daily line, test results, fixes and app errors to the recipient (D1)
- Confirmed fixes (3 homes) are used by everyone with the same profile, with Undo
- 'testet af N'
- Ugentlig oversigt (cron)
- Kontakt under Indstillinger
- README
- Learn together + the card finds the savings figure right after a restart too

## 0.69.0 – 2026-11-14

- Dashboard card shows what the battery has saved - new Saved view (today large, yesterday/month/year/total) and a line on All
- The amount counts up smoothly

## 0.68.2 – 2026-11-13

- Runs cheaply follows shadow (turns nothing on/off, starts no machine - notification only) until Energy Pilot controls something
- A charger switched on by hand is not turned off until the battery is full

## 0.68.1 – 2026-11-13

- Get help: the button is called Get help in 7 languages, explanation under the button, up to 3 images (made smaller in the browser) shown in the issue
- Worker gemmer billederne i det private repo
- Get help with message and images

## 0.68.0 – 2026-11-13

- Send to the developer: Cloudflare Worker (report-worker/) that stores reports in a private repo
- /api/report sender test + diagnose (uden all_controls)
- Button explaining what is sent, optional note and number
- Falls back to GitHub link + download until the URL is set
- Send to the developer - one button sends test and diagnostics to ep-reports (private repo), shows what is sent, optional note and a number

## 0.67.1 – 2026-11-13

- The test's result, saved values and fixes were not saved (the settings file did not know the keys) - now saved
- The test does not start without saved values and remembers them in memory too

## 0.67.0 – 2026-11-13

- Guide with the test (explanation, Start/Skip), status light, test card on the front page, automatic fixes with Undo (fuse in amps, 0-1 battery percent, kW without unit, price in øre, renamed and frozen sensors), a battery doing the opposite goes to normal for an hour, a charger that does not start is restarted once

## 0.66.0 – 2026-11-13

- Test your system - tries hold/charge/sell/normal and charger at at most 1 kW, measures whether it happens (30 s in a row, min. 1 min), tries other safe options itself and remembers what works (can be undone), puts everything back (also after a restart), GitHub button with filled-in result
- Button at the top under Control and under Settings

## 0.65.13 – 2026-11-13

- Solis (every 10 min) and SolarEdge (every 30 min) rewrite the remote control even if HA shows the value - their timers only restart on a write

## 0.65.12 – 2026-11-13

- Ids (device_id, serial, *_id) are always sent as text - Easee rejected device_id "45" as a number

## 0.65.11 – 2026-11-13

- Huawei working mode picks the integration's own option (maximise_self_consumption)
- All select values are matched to the control's own options regardless of case/spaces/underscores

## 0.65.10 – 2026-11-13

- A Victron control showing Unknown is written immediately (the integration shows Unknown 5 min after the last write) - only unavailable is waited on

## 0.65.9 – 2026-11-13

- Victron keep-alive every minute check - resent on time (4 min) and immediately when the controls are back after unavailable
- Resends are counted in the log

## 0.65.8 – 2026-11-13

- Flow: no line to the car for a charger's standby power (below 100 W)

## 0.65.7 – 2026-11-13

- Plan: equal prices charge in the first slots, not the last

## 0.65.6 – 2026-11-13

- Flow: grid shows selling/buying from 30 W (was 100 W)

## 0.65.5 – 2026-11-13

- Deye: limit the grid charge current to the planned power, put the owner's back after

## 0.65.4 – 2026-11-13

- Small fixes

## 0.65.3 – 2026-11-13

- Settings page: put back the charger switch list removed by mistake in 0.65.2

## 0.65.2 – 2026-11-13

- Runs cheaply: pick lists show only plugs, start buttons and the plug's own power sensor - 'Show all' for the rest

## 0.65.1 – 2026-11-13

- Runs cheaply: only real machines and plugs are offered (no room sensors, no robot mowers' settings), looked up at start

## 0.65.0 – 2026-11-13

- Runs cheaply: small batteries and machines on the sun or in cheap hours, after the house battery and the car

## 0.64.0 – 2026-11-13

- House sensor without statistics: say so, and offer to keep the house's history in Energy Pilot itself

## 0.63.5 – 2026-11-13

- Remove the house heat model (husmodel) from Energy Pilot - it is about heating, not power

## 0.63.4 – 2026-11-12

- The dashboard card takes the height it needs on a sections dashboard - the overview no longer runs into the card below

## 0.63.3 – 2026-11-12

- The plan in the card and the app opens at the time now - it waits until the card has a width

## 0.63.2 – 2026-11-12

- Fix the front page (a wrong name for the language stopped it)

## 0.63.1 – 2026-11-12

- The Shadow tab is called Control
- The front page shows the cheapest hours with a link to the plan instead of the plan graph a second time

## 0.63.0 – 2026-11-12

- A charger in shadow shows the charge Energy Pilot would make (dashed in the plan) beside what really happened, with the average price of each
- How much a car takes is learned per charger

## 0.62.2 – 2026-11-12

- The plan graph shows car charging only for chargers Energy Pilot runs - a charger in shadow is charged by something else

## 0.62.1 – 2026-11-12

- The sell switch is 'Use the export price' - it tells the plan, it doesn't steer the inverter

## 0.62.0 – 2026-11-12

- Header counts Energy Pilot's own control
- Selling and charging switches grouped
- Clearer switches
- 'Sell from solar'
- Minimum slider ignores scrolling
- Settings change log

## 0.61.3 – 2026-11-12

- Grid and battery under 100 W shown as idle (inverter trimming is not selling)

## 0.61.2 – 2026-11-12

- Easter computed in-house (no dateutil)
- CI installs holidays

## 0.61.1 – 2026-11-12

- The dashboard card's energy picture shows the weather, the season and the holiday like the app

## 0.61.0 – 2026-11-12

- The flow card shows the real weather, the time of day, the season and the day's holiday - by country

## 0.60.3 – 2026-11-12

- Growatt lets go of the all-day grid-first slot after selling
- Charge taper never lower than a level above

## 0.60.2 – 2026-11-12

- A selling grid setpoint (Victron) is never kept as the owner's - back to 0 when selling stops and when leaving control

## 0.60.1 – 2026-11-12

- Hours without battery history are left out of the house use

## 0.60.0 – 2026-11-12

- Option to not sell from the battery in the cheap hours
- Clearer no-gain message

## 0.59.4 – 2026-11-12

- Never suggest a phone's battery as a home battery

## 0.59.3 – 2026-11-12

- The plan shows the car's charging like the sun - kWh per hour as a pink area

## 0.59.2 – 2026-11-12

- Chargers with fixed steps (8/10/13 A) stop when even the lowest step would go over the import limit

## 0.59.1 – 2026-11-11

- 'Max from the grid' at 0 or at/below the minimum is ignored - it would stop all grid charging (red Tempo days too)

## 0.59.0 – 2026-11-11

- Battery targets: at least X % at a set time every day, even when it doesn't pay

## 0.58.3 – 2026-11-11

- The decision sensor knows 'selling from the battery' - before, it stayed on the previous state

## 0.58.2 – 2026-11-11

- Quiet hours for the battery only stop charging from the grid - solar surplus still charges (issue #13)

## 0.58.1 – 2026-11-10

- Hold never asks for less than the battery minimum (at 9 % Growatt keeps 10 % - it was shown as not confirmed)

## 0.58.0 – 2026-11-10

- Own tariff plan: feed-in price by time (e.g. 15c from 6-9pm) and a daily cap on paid feed-in - folded away under the tariff plan, only for those who need it

## 0.57.1 – 2026-11-10

- House history: every charger is taken out, not only charger 1

## 0.57.0 – 2026-11-10

- No home power sensor: the house's use is worked out from the history of grid, sun, battery and car - it learns the daily shape straight away, and 'house today' and the nightly review work too

## 0.56.1 – 2026-11-10

- Plan chart: hours a forecast leaves out (the night with Forecast.Solar) count as no sun - the line no longer runs straight through the night

## 0.56.0 – 2026-11-10

- Sun forecast from more sources: Solcast, Open-Meteo Solar Forecast (wh_period), Home Assistant's Energy dashboard forecast (Forecast.Solar and the rest) - and its own learned forecast when none gives the hours
- The plan no longer goes without sun

## 0.55.0 – 2026-11-10

- Control: a setting that changes back by itself is set again at once
- Told when something else (Predbat, an automation) steers the battery too
- The battery's power follows the time left of the slot and the house's real use, so it ends where the plan says

## 0.54.0 – 2026-11-10

- Battery control and Car control as selects in Home Assistant (Shadow / Control / Off) - an automation can switch Energy Pilot on and off

## 0.53.2 – 2026-11-10

- Victron: the ESS settings are sent again every 4 minutes - Victron puts them back to its defaults after about 10 minutes

## 0.53.1 – 2026-11-10

- Megarevo through SolarAssistant: Work mode for normal (Self consume) and hold (Battery priority), matched loosely by name
- No grid charging, so the plan never buys for the battery

## 0.53.0 – 2026-11-10

- Car: two limits - from the grid up to (e.g. 80 %) and with the sun up to (e.g. 100 %)
- The sun's surplus fills the rest for free

## 0.52.7 – 2026-11-10

- Car: a session number older than the plug-in belongs to the last visit (KEBA keeps it until charging starts) - counted as 0, so the car gets its full charge

## 0.52.6 – 2026-11-10

- Car battery: every percentage sensor of a car is offered to choose (two cars, names it doesn't know) - only ones named like a battery level are ever picked by themselves

## 0.52.5 – 2026-11-10

- Deye: the global grid-charge switch follows 'may charge from the grid' (set, not toggled) - the programmes decide
- Switches already in the wanted state aren't written again

## 0.52.4 – 2026-11-10

- Charger behind a sum sensor (Zappi + 'All EV power' group): found from the plug's device, never group switches
- A minimum-SoC setting is not an extra battery

## 0.52.3 – 2026-11-10

- Battery cost: Energy Pilot's own number when it runs the battery (the paused system's stands still)

## 0.52.2 – 2026-11-10

- Battery cost: Energy Pilot's own number when it runs the battery (the paused system's stands still)

## 0.52.1 – 2026-11-10

- Charger control: never offer child locks (Danish 'børne' looked like French 'borne')

## 0.52.0 – 2026-11-10

- Charger control: pick the switch that starts a charger (Shelly, Tuya Local, smart plug)
- On/off-only chargers run at full power

## 0.51.0 – 2026-11-10

- The car's battery level: charge to a target, 100 % for the next trip, car battery size learned

## 0.50.2 – 2026-11-10

- Fix: a second _clamp broke control in 0.50.1

## 0.50.1 – 2026-11-10

- Huawei, GivEnergy, Sungrow, Victron: give full charge/discharge power back
- Numbers kept inside the entity's range
- The follow check also names limits at their minimum and blocking modes

## 0.50.0 – 2026-11-10

- Limits a charge or sale set are given back (Sigenergy, Victron, EcoFlow, GivEnergy, Growatt TL-XH, Deye solar sell)
- Warn when the battery doesn't follow the plan

## 0.49.3 – 2026-11-10

- Plan the quarter now whole (the battery held late in every quarter) and run at each quarter's start

## 0.49.2 – 2026-11-10

- Growatt: set the free-mode discharge/charge rates and let slot 1 go, so the battery always covers the house

## 0.49.1 – 2026-11-10

- Dashboard card: show the battery plan like the app (battery level, selling, car, legend)

## 0.49.0 – 2026-11-09

- Grid charging stops at 95 % (NMC 90 %) - the sun may fill it, and every 14 days without a full battery it charges to 100 % once to balance

## 0.48.0 – 2026-11-09

- Learns how the battery really charges near full
- The house battery doesn't empty itself into the car

## 0.47.0 – 2026-11-09

- Power tariffs - month's peak kept, battery shaves peaks, car charges beside them

## 0.46.0 – 2026-11-09

- Calmer design - found sensors folded to one line, ready-to-control checklist, compact extra car cards, bigger plan chart, AppDaemon block only when there is one

## 0.45.0 – 2026-11-09

- New sensors - next battery charge, next car charge, next sale, cheapest hour, house use today, solar forecast

## 0.44.0 – 2026-11-09

- Clear engine text, newer texts in German/French/Dutch/Swedish/Norwegian, usual main fuse suggested

## 0.43.1 – 2026-11-09

- Victron ESS controls found on another device than the battery level (Victron MQTT + GX)

## 0.43.0 – 2026-11-09

- Wear counted on all battery use
- Battery type found by itself (LFP/NMC/sodium/lead) and sets wear, minimum and efficiency

## 0.42.0 – 2026-11-09

- Grid power direction - found from the house's balance, or set by hand (Grid → Advanced)

## 0.41.1 – 2026-11-09

- Plug status lists (VEVOR plugged_in, OCPP …), charging current as a select, charger controls only from its own device

## 0.41.0 – 2026-11-09

- More batteries can be controlled - each through its own inverter, starts in shadow, power shared by what each can take

## 0.40.0 – 2026-11-09

- Extra chargers can be controlled - each starts in shadow
- Charger 1 first, the others turned down first

## 0.39.3 – 2026-11-09

- Selling from the battery reached the plan again
- Extra sensors aligned under the first
- 12 V car batteries not suggested

## 0.39.2 – 2026-11-09

- Any kWh sensor can be picked as a solar forecast

## 0.39.1 – 2026-11-09

- Spot prices outside Denmark include tomorrow

## 0.39.0 – 2026-11-08

- Flere ladebokse (hver bil for sig, under hovedsikringen, kun skygge)

## 0.38.0 – 2026-11-08

- More home batteries (planned as one, found automatically, shadow only)

## 0.37.0 – 2026-11-08

- New images: front page with own decision, settings with selling from the battery
- Settings check with fix button, Advanced, diagnostics file

## 0.36.11 – 2026-11-08

- Selling from the battery also for Deye via ESPHome (Selling first) and EcoFlow PowerStream (custom load above house consumption)

## 0.36.10 – 2026-11-08

- Selling from the battery for Victron (grid setpoint), Growatt (Grid first) and Deye/Solarman (Export First)
- The owner's own settings are remembered before selling and restored afterwards

## 0.36.9 – 2026-11-08

- The battery cost price tolerates a wrong battery percentage for a moment (resets/trims only after 5 min)

## 0.36.8 – 2026-11-08

- Octopus Agile uses Agile Predict as price forecast (region from the tariff), own forecast as fallback

## 0.36.7 – 2026-11-08

- Selling from the battery also for Huawei, Solis, Sigenergy, SolarEdge and GivEnergy (looked up in the integrations' source code)
- Missing sell controls do not block control

## 0.36.6 – 2026-11-08

- Selling hours are shown in the plan graph (own color, legend and in the hour's details)

## 0.36.0 – 2026-11-08

- Sell from the battery (optional) - the plan sells when the sell price gives a profit after losses and wear (wear calculated per currency), export limit
- Selling in the Sofar (Solarman/SolaX), SolaX, Fox ESS and Sungrow profiles

## 0.35.2 – 2026-11-08

- Only writes values that are not already set, and resends a value once if it was not accepted (Solarman drops writes)

## 0.35.1 – 2026-11-08

- The quarter-hour plan can use the battery, even when the house uses less than one step per quarter-hour (fine step 1%, smallest step covers the house)

## 0.35.0 – 2026-11-08

- Power back into the battery is worth the refill price (not the average) - uses the battery in the morning and does not buy late
- The front page shows its own decision with AppDaemon's next to it

## 0.34.1 – 2026-11-08

- Writes energy_pilot_uses.json with the sensors it uses, so database tools do not stop their history

## 0.34.0 – 2026-11-08

- Off-grid mode - the generator is controlled from the battery, solar and consumption forecast: starts before the reserve is reached, minimum run time, fills to a target, quiet hours, emergency limit always
- Card on the front page, part of Shadow

## 0.33.0 – 2026-11-08

- Prices and chargers checked against the integrations' source code - Nord Pool/Tibber (HA's own), EnergyZero and easyEnergy fetched via their action
- ENTSO-E, Frank Energie and Zonneplan are read
- Charging profiles for Easee, Zaptec, go-e, Wallbox, Peblar, OCPP, Alfen, Ohme and zappi

## 0.32.0 – 2026-11-08

- More profiles checked against the source code - GivEnergy fixed (timed charge service, pause mode), new Solis (RC force charge, resent every 10 min) and Alpha ESS (cloud services)
- Tesla and Enphase confirmed against HA's own code

## 0.31.0 – 2026-11-08

- Profiler tjekket mod integrationernes kildekode - Huawei rettet (navne, 'Maximise self consumption', device_id, stop forcible charge), SolarEdge (AC charge policy, timeout, hold tager sol), Fox ESS (force charge power/max SoC)
- Nye: Sigenergy, Sofar via SolaX Modbus, Tesla Powerwall, Enphase IQ Battery
- Test with real entity names

## 0.30.0 – 2026-11-08

- German, French, Dutch, Swedish and Norwegian in panel, card, the engine's decisions and the companion integration (English underneath so nothing is missing)
- Language follows Home Assistant

## 0.29.0 – 2026-11-08

- EDF Tempo - prices from today's/tomorrow's color and the six Tempo prices (Tempo day 06-06, night 22-06)
- Unknown color is not guessed

## 0.28.2 – 2026-11-08

- 'Found' line on one line, model name without repetition

## 0.28.1 – 2026-11-08

- Inverter list sorted by brand with ✅/🧪, and 'Found: ... - all controls found' above it

## 0.28.0 – 2026-11-08

- Sofar profile (Solarman, Self Use / Passive with min/max battery power)
- The integration's name only counts when its controls exist (Solarman is used by both Deye and Sofar)

## 0.27.0 – 2026-11-08

- Deye via ESPHome/lokal Modbus (klatremis, seks Time point-programmer)
- Cars' batteries are not mistaken for the home battery
- 'Self-chosen' can pick any control in HA

## 0.26.0 – 2026-11-08

- EcoFlow PowerStream profile (custom load following house consumption, hold = 0 W, no grid charging - the plan does not buy for the battery)
- Tal holdes inden for kontrollens min/max

## 0.25.0 – 2026-11-08

- New images: Shadow (Now it would, Copy/Your system), Settings (follow the sun, main fuse, discharge power and more), self-check with first report
- Learns the battery's usable capacity (and efficiency) from charges and discharges - kWh per percentage point both ways, independently of each other
- Used when the field is empty, suggestion when the set number differs

## 0.24.4 – 2026-11-08

- Another system's battery cost price is only used when it is credible (at most 3 x the highest price) - otherwise Energy Pilot's own

## 0.24.3 – 2026-11-08

- 'House today' counted yesterday's consumption just after midnight

## 0.24.2 – 2026-11-07

- Tomorrow's price mixed in Strømligning's spot price (without tariff) - now only the 'tomorrow' entity that matches today's (same type: VAT, spot, export)
- Amber-forecast-sensoren findes

## 0.24.1 – 2026-11-07

- Shadow shows what the engine would do, even when another system is in control
- The columns are called Copy and Your system

## 0.24.0 – 2026-11-07

- The car follows the sun live (current follows surplus, also charges outside the plan on clear surplus, margin against on/off) and protects the main fuse
- Both can be turned off
- Bilen tjekkes hvert minut

## 0.23.0 – 2026-11-07

- Octopus Energy - rates/next_day_rates and event entities are read for buying and selling (import and export kept separate), price now from the rates

## 0.22.0 – 2026-11-07

- Victron ESS profile (force charge + max charge/discharge power, grid setpoint is not touched)
- Egen afladeeffekt i indstillingerne

## 0.21.3 – 2026-11-07

- Settings failed (KeyError 'guess') when a found sensor did not match the list's filter

## 0.21.2 – 2026-11-07

- The search field is a small link 'Find another sensor' so the settings do not get cluttered

## 0.21.1 – 2026-11-07

- Settings no longer stick out beyond the cards on phones (rows wrap, search field and add on their own line)

## 0.21.0 – 2026-11-07

- The battery's sign is detected automatically (Fox ESS and others count discharge as positive) + option
- Varying sell price from a sensor (e.g. Amber) with forecast, used hour by hour/quarter-hour by quarter-hour

## 0.20.0 – 2026-11-07

- The lists show all sensors with the right unit (also Victron and templates without device_class), best guess at the top, search field
- Multiple solar systems and solar forecasts are added together

## 0.19.1 – 2026-11-07

- Deye profile (Solarman integration) - all six Time of Use programs are set the same, no times are touched

## 0.19.0 – 2026-11-07

- New images: panel 0.18.4 (House today, car in house consumption) and the cards in a new design
- Image for Facebook in the facebook folder
- Plans in the market's price periods - quarter-hour in Europe (since Oct 2025), half hour in the UK, hour otherwise
- Battery and car use the cheapest quarter-hours

## 0.18.4 – 2026-11-07

- The self-check also subtracts the car from house consumption when it is included

## 0.18.3 – 2026-11-07

- Detects whether the car is included in house consumption and subtracts it (live, today and in the history the forecast learns from)
- Choices under Car and charger

## 0.18.2 – 2026-11-07

- Image for the beta tester post
- Opslagsbillede: viser ML
- 'House today' is the engine's own (used so far + forecast for the rest of the day), another forecast is shown next to it

## 0.18.1 – 2026-11-07

- The Shadow tab does not flicker - the page is only redrawn when something has changed, and without fade-in

## 0.18.0 – 2026-11-07

- Blend - simple forecast from day one, ML takes over gradually as it hits better (consumption, sun, tomorrow's prices before 13:00)
- The car's habits and the battery's efficiency are learned
- Vind i vejret, 60 dages historik
- The panel shows who decides

## 0.17.0 – 2026-11-07

- Battery cost price (weighted average like AppDaemon, solar power free or at sell price, uses your AppDaemon's numbers when it exists) and measured savings today/month/year/total - card in the panel and sensors in the companion

## 0.16.0 – 2026-11-07

- Inverter models (Growatt SPH/SPA and MIN/MOD TL-XH chosen by model), requirement check: if a control is missing the engine does not control (never half a command), test view of found/missing controls

## 0.15.2 – 2026-11-07

- House consumption in tomorrow's plan: the engine's forecast fills the hours another forecast does not cover

## 0.15.1 – 2026-11-07

- Tomorrow's prices from all price integrations (also 'tomorrow' entities, Nord Pool, Tibber, EDS formats), missing hours are filled from own spot prices at the user's price level, notification when they are missing

## 0.15.0 – 2026-11-07

- Energy flow shows the real power paths (solar→battery, grid→battery, battery→car ...) in panel and card, thickness by power, color by source
- Glow around active nodes, the sun rotates, dot grid

## 0.14.0 – 2026-11-07

- Docker (compose + image via GitHub Actions), README in Danish/English with images, apps only if they exist

## 0.13.0 – 2026-11-07

- Companion integration (Charge now, Ready at, Max, Battery minimum, Style, All in shadow, decision, price, savings) - the app installs it and announces itself via Supervisor discovery

## 0.12.0 – 2026-11-07

- Adapters - the engine can control inverters (Growatt, Huawei, SolaX, Sungrow, SolarEdge, Fox ESS, GivEnergy + custom profile for all brands) and chargers (KEBA, Easee, Zaptec, go-e, Wallbox, OCPP and more via switch + current)
- Shadow/control per part, read-back, stays out when another system controls the battery

## 0.11.2 – 2026-11-07

- Quiet hours separately: the home battery and the car each have their own time range

## 0.11.1 – 2026-11-07

- Settings split into cards with icons: Home battery, Car and charger, Electricity price, Grid, Quiet hours

## 0.11.0 – 2026-11-07

- Self-learning - notes what it expected each hour, reviews yesterday each night: solar correction (cloudy/clear), consumption margin in expensive hours, end value found by re-planning yesterday with real numbers
- Self-check card with report

## 0.10.0 – 2026-11-07

- Own tariff plan (periods with price, weekday/weekend, months) with templates (day/night, peak, PG&E, SCE, Economy 7) - works in countries without spot prices like the USA

## 0.9.0 – 2026-11-07

- Virker i hele Europa - priszoner pr. land (energy-charts.info udenfor DK), valuta efter ECB-kurs, moms pr. land, helligdage pr. land (holidays), valuta i panelet

## 0.8.0 – 2026-11-07

- The engine manages by itself - Danish holidays, weather and solar radiation (Open-Meteo), own electricity prices (Energi Data Service + tariff, tax, VAT
- Price area and grid tariff can be corrected), own solar forecast learned from the system's production, ML house consumption with temperature and days off

## 0.7.0 – 2026-11-07

- Choices - style (cheapest, most sun, peace of mind, car/battery first) and fine tuning (minimum, charge from grid, sell, size/power, import cap, car cheapest/solar only, charger power, quiet hours)

## 0.6.0 – 2026-11-07

- Own engine - house consumption forecast (learned from 28 days of statistics), battery plan (DP over the price hours, sun, losses, no selling from battery), car plan (sun first, then cheapest before ready time)
- Shown in the plan graph and compared with AppDaemon

## 0.5.0 – 2026-11-07

- Finds what you have by itself (Energy dashboard, known integrations, names), shows where it was found, house consumption is calculated if missing, guide at first start

## 0.4.0 – 2026-11-07

- Cards for the dashboard (energy flow, battery, car, plan or everything) - the card file goes in /local and is added as a resource, data from sensor.energipilot

## 0.3.0 – 2026-11-07

- Professional design - line icons, light rays in the energy flow, key figures, sleek car, sharp plan graph, tab bar with icons, dark/light theme

## 0.2.0 – 2026-11-07

- New panel - live energy flow, decision in plain language, price/sun/battery/house, car buttons, today's plan, shadow tab with agreement, settings for what you have

## 0.1.1 – 2026-11-07

- Repo-adresse: Clahen86/Energy-pilot
- App: Python image directly in Dockerfile (build.yaml is deprecated)

## 0.1.0 – 2026-11-07

- Energy Pilot: runs AppDaemon apps unchanged in shadow (does nothing, shows what it would do, compares with your system) or takes control
- First panel
- App-pakning
- Read calls (get_*) also run in shadow
- Replies are packed as in AppDaemon
- Repo as app repository (repository.yaml, energy_pilot/ with config, Dockerfile, DOCS)
