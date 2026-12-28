<div align="center">

# ⚡ Energipilot

<a href="https://ko-fi.com/clahen86"><img src="https://storage.ko-fi.com/cdn/kofi3.png?v=6" height="64" alt="Giv mig en kop kaffe på ko-fi.com"></a>

**Husbatteri, solceller og elbil – planlagt til den laveste pris.**<br>
Én app til Home Assistant, der selv finder dine ting, lærer dit hjem og bliver bedre hver nat.

[![Version](https://img.shields.io/github/v/tag/Clahen86/Energy-pilot?label=version&color=7c6cff)](https://github.com/Clahen86/Energy-pilot/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-app-41BDF5?logo=homeassistant&logoColor=white)](#installation)
[![Sprog](https://img.shields.io/badge/sprog-8-3ddc97)](#godt-at-vide)
[![Licens: MIT](https://img.shields.io/badge/licens-MIT-lightgrey)](LICENSE)

[Installation](#installation) · [Funktioner](#funktioner) · [Dashboard-kort](#dashboard-kort) · [Mærker](#mærker) · [Spørgsmål](#spørgsmål) · 🇬🇧 [English](README.md)

![Energipilot](docs/hero_da.png)

</div>

> [!TIP]
> **🧪 Hjælp med at teste din inverter.** Energipilot styrer hjem hver dag. Mange invertere og ladere mærket 🧪 nedenfor
> er bygget ud fra integrationens egen kode, men endnu ikke prøvet på rigtigt udstyr. Har du en? Kør selvtesten og
> [opret et issue](https://github.com/Clahen86/Energy-pilot/issues) – ét tryk i appen deler det, der skal til.

**Sat op på to minutter:** den finder dine ting, du tjekker de levende tal, den tester dit system (ca. 10 minutter –
her vist hurtigere) og starter i skygge.

![Sådan sættes Energipilot op](docs/setup_da.gif)

## Hvorfor Energipilot

| | |
|---|---|
| 🔍 **Sat op på to minutter** | Den finder selv sol, batteri, net, hus, bil og priser og viser dem med levende tal, så en forkert sensor springer i øjnene. Ingen YAML, ingen skabeloner. |
| 👻 **Sikker fra start** | Den starter altid i *skygge*: den viser, hvad den ville gøre, men styrer intet, før du siger til. |
| 🧠 **Lærer dit hjem** | En simpel prognose fra dag ét, og ML-modeller trænet hver nat på dine egne data overtager, når de rammer bedre. |
| ⏱️ **Planlægger i kvarterer** | Bruger markedets egne perioder, så de billigste kvarterer bliver brugt. |
| 💰 **Viser, hvad den sparede** | Målt på det, du faktisk købte og solgte, mod samme hus og sol uden batteriet. |
| 🔒 **Bliver hjemme** | Kører på en Raspberry Pi ved siden af Home Assistant. Ingen cloud, intet abonnement – kun en lille anonym daglig linje, du kan slå fra. |

## Installation

Energy Pilot er én pakke: **appen** (planlægger og styrer, med sit eget panel) og **integrationen** (knapper, sensorer,
handlinger og dashboard-kortet i Home Assistant). Vælg én vej – begge giver dig begge dele.

**a) Marketplace (HACS) – nemmest (Home Assistant OS / Supervised)**

1. I Marketplace: *⋮ → Brugerdefinerede repositories* → tilføj `https://github.com/Clahen86/Energy-pilot`, type
   **Integration**, og download **Energy Pilot**. Står der, at repoet *indeholder apps, men Markedspladsen installerer
   ikke apps*, er det fint – integrationen installerer appen i trin 2. Genstart Home Assistant.
2. *Indstillinger → Enheder og tjenester → Tilføj integration → Energy Pilot*. Mangler appen, siger én skærm
   *"Energy Pilot skal bruge sin app – den installeres nu"*: tryk Send, så tilføjer den app-butikken, installerer
   appen, starter den og forbinder – et par minutter.
3. Åbn **Energy Pilot** i sidepanelet. Guiden viser, hvad den fandt. Ret det, der er forkert, og tryk **Kom i gang**.
   Bagefter tilbyder den at **teste dit system** (ca. 10 minutter) – eller spring over og test senere.

**b) App-butikken**

[![Tilføj repoet til din Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FClahen86%2FEnergy-pilot)

1. Tryk på knappen (eller *Indstillinger → Apps → Butik → ⋮ → Repositories* → tilføj `https://github.com/Clahen86/Energy-pilot`).
2. Installér **Energy Pilot**, og start den. Den kommer i sidepanelet, og guiden er den samme som ovenfor.
3. Integrationen følger med: efter én genstart viser Home Assistant *Energy Pilot fundet* under *Enheder og tjenester* –
   tilføj den.

**Docker (Home Assistant Container/Core):** der er ingen app-butik, så kør appen på anden vis – se
[`docker/docker-compose.yml`](docker/docker-compose.yml). Giv den din Home Assistant-adresse og et langtidsadgangstoken,
og åbn `http://<vært>:8099`. Panelet beder om en adgangskode (vilkårligt brugernavn): vælg din egen med `EP_PASSWORD`,
eller brug den, der skrives i loggen ved første start. Tilføj derefter integrationen fra Marketplace (vej a, trin 1–2):
uden app-butik spørger den efter appens adresse.

**Hvad appen kan nå:** sin egen mappe og din Home Assistant-konfigurationsmappe – kun for at lægge integrationen i
`custom_components/energy_pilot`, når Marketplace ikke gjorde det, og dashboard-kortet i `www/energipilot`. En
Marketplace-installation lades i fred. Den taler med Home Assistant gennem Supervisor ligesom andre apps og svarer kun
Home Assistant selv og dens login (ingress). Automatisk opdatering er dit valg – den foreslår det kun.

**Brugte du det separate energy-pilot-companion-repo før?** Det virker stadig, og Home Assistant viser en
reparationsbesked: fjern det i Marketplace, og tilføj `https://github.com/Clahen86/Energy-pilot` i stedet (type
Integration). Dine indstillinger og entiteter bliver.

## Sådan virker den

1. **Finder det, du har** – og viser kun det. Intet batteri? Ingen batterisider.
2. **Lægger en plan** for i dag og i morgen – hvornår batteriet skal lade, hvornår det skal bruges, hvornår bilen skal lade.
3. **Kører i skygge** ved siden af det, du bruger i dag, og viser, hvad den ville sende til inverter og lader. *Din plan mod
   Energy Pilot* sætter så hver hel dags rigtige regning ved siden af, hvad dens egen plan ville have betalt samme dag –
   samme forbrug, sol og priser.
4. **Tester dit system**, når du trykker på knappen – den tjekker, at inverter og lader faktisk gør, hvad de får besked på.
5. **Lærer hver nat** af det, der faktisk skete.
6. **Du slår den til** del for del – batteri, bil – når du stoler på den. Ét tryk sætter alt tilbage i skygge.

## Funktioner

### 🔋 Husbatteri
- Lader, når strømmen er billig eller solen giver for meget, og dækker huset, når strømmen er dyr.
- **Sælger fra batteriet, når det betaler sig** (valgfrit) – efter tab, slid og eksportgrænse. Kan springe de billige timer over.
- **Mål for batteriet** – "mindst 80 % kl. 7", hver dag. Tryk ☀️ for kun sol: fyldes med overskudssol, så langt den
  rækker, og købes aldrig fra nettet.
- **Regner sliddet med** – finder batteritypen (LFP, NMC, natrium, bly) og bruger aldrig batteriet for få øres gevinst.
  Strøm købt til batteriet skal spare omkring 7 % efter tabet.
- **Lærer batteriet at kende** – den rigtige brugbare kapacitet, hvordan det lader langsommere tæt på fuldt, og
  virkningsgraden, målt på hele op- og afladninger og kun brugt, når den består sine egne tjek.
- **Regner med usikker sol** – når prognosens dårlige dag ligger langt under det forventede (Solcast), regner den med
  lidt mindre sol, så en mere overskyet dag ikke efterlader batteriet for tomt.
- **Lader skånsomt** – når timerne koster næsten det samme, fordeler den opladningen roligt i stedet for fuld kraft i én.
- **Væk** – tryk "Væk" på forsiden eller dashboard-kortet (eller companion-kontakten), og vælg dagen, I er hjemme igen:
  planen regner med husets standby-forbrug indtil da.
- **Et koldt batteri lader langsommere** – lært af dets egen temperatur og vist som en kurve under *Plan*.
- **Holder plads til solen** – den finder selv en grænse for salg og fylder ikke batteriet med købt strøm før en solrig
  dag, hvor solen ellers ville gå tabt.
- **Dine egne timer** – tryk på en time i planen og vælg *Lad her*, *Sælg her* eller *Gem strømmen*. Planen planlægger
  resten omkring den; *Automatisk* giver timen tilbage. Med halvtimespriser kan du vælge hele timen eller kun den ene halvdel.
- **Octopus Power Down-sessioner** (UK) meldes til af sig selv, og batteriet gemmer strøm til dem. **Gratis strøm**
  (Power Up) planlægges som gratis, så batteriet og bilen lader i den tid.
- **Axle Energy-events** (UK) findes gennem Home Assistants Axle-integration: batteriet er fuldt inden et
  eksport-event, Axle styrer det under eventet, og Energy Pilot tager over igen, når det slutter.

<p align="center"><img src="docs/hours_da.png" width="380" alt="Dine egne timer i planen"> <img src="docs/curve_da.png" width="380" alt="Batteriets ladekurve"></p>
- **Aldrig en halv kommando** – mangler en kontrol, styrer den ikke og siger, hvad der mangler.
- **Holder sine indstillinger på plads** – og siger til, hvis Predbat eller en automation også ændrer batteriet.
- **Hvor længe batteriet rækker** – "til kl. 06:40" uden strøm fra nettet, regnet time for time ud fra husets forventede
  forbrug og solen, med planens kurve, laveste niveau i nat og hvornår det er fuldt. På forsiden, i dashboard-kortet og
  som sensor til dine egne automationer.
- **Stormvarsel** (slået fra, medmindre du slår det til) – kommer der storm eller torden, fra vejrudsigten eller et
  officielt varsel (Meteoalarm, DWD, Météo-France, Environment Canada, GDACS, NWS, BOM, MetService, MET, Met Office,
  NHC), lades batteriet helt op i de billigste timer før og holdes højt, til det er ovre – så huset har strøm, hvis
  nettet falder ud.

<p align="center"><img src="docs/runtime_storm_da.png" width="620" alt="Batteriet rækker og stormvarsel"></p>

### ☀️ Stop salg ved negativ pris
- Når det koster penge at sælge, **sættes invertens eksportgrænse ned** – huset og batteriet bruger stadig al solen,
  kun nettet får intet. Bagefter sættes din egen indstilling tilbage.
- **Slået fra som standard.** Slå det til under *Indstillinger*, så vælger den selv den rigtige indstilling ud fra dit
  invertermærke (Growatt: export limiter til og grænsen på 0 %) – eller vælg en anden.
- **Test det**: den stopper salget i op til 2 minutter, tjekker at salget til nettet virkelig falder til 0 og sætter
  alt tilbage. Virker det ikke, kan du sende diagnostik direkte derfra. Følger batteriets skygge/styring.

<p align="center"><img src="docs/sell_da.png" width="300" alt="Stop salg ved negativ pris"></p>

### 🚗 Bil og lader
- **Følger solen** minut for minut (fra 6 A) og **passer på hovedsikringen**.
- **Klar kl.** – ladet i de billigste perioder inden.
- **To grænser** – fra nettet op til fx 80 % og gratis soloverskud op til 100 %.
- **Bilens eget batteri i %** fra bilens integration (Tesla, Kia/Hyundai, VW-gruppen, BMW, Polestar, Volvo …). Står
  procenten stille under opladning (Renault Zoe), regnes den frem ud fra de ladede kWh, så bilen stopper ved målet.
- **"100 % til næste tur"** – slår selv fra, når bilen kører.
- **Tælles aldrig to gange** – er bilen med i husets sensor, trækker den bilen fra.
- **evcc kan selv følge solen** (valgfrit) – mellem planens timer står evcc på "smart" og giver selv bilen
  soloverskuddet efter sine egne grænser.
- **Husbatteriet og bilen** – bilens opladning er en del af batteriplanen: batteriet hjælper kun bilen med strøm, huset
  ikke får brug for, før solen eller billig strøm fylder det igen – aldrig en dyr aften. Må batteriet ikke lade fra
  nettet, giver en lader, der kan skrues ned, batteriet solen først.

### 🔌 Kører billigt
Små batterier og maskiner på sol eller i de billigste timer – **efter** husbatteriet og bilen.

- **Batterier** (robotplæneklipper, elcykel, værktøjsbatterier) på et smart stik: tændes i de bedste timer og slukkes,
  når laderen holder op med at trække strøm – fuld.
- **Maskiner** (vaskemaskine, tørretumbler, opvaskemaskine): tryk **▶ Klar**, og den starter på det bedste tidspunkt.
  Slukkes aldrig midt i et program. Uden fjernstart siger den til, når du skal trykke start.
- **Ét valg:** *Sol, ellers billigt*, *Kun sol* eller *Billigste tid* – og et "færdig senest", hvis du vil.
- **Lærer** hvor meget og hvor længe hver ting tager, og **finder dem selv** – aldrig telefoner, lys eller bilen.
- Kun den sol, der ellers ville blive solgt, og altid inden for hovedsikringen.
- **Varmtvandsbeholder** på en kontakt: findes af sig selv, står tændt og holder kun pause i op til 4 dyre timer om
  dagen – vandet er altid varmt. Tænder du den selv, bliver den tændt. Har den en temperatur i Home Assistant, varmer
  den også 10 °C ekstra på sol, der ellers ville blive solgt billigt – beholderen gemmer solen som varme.

<p align="center"><img src="docs/things_da.png" width="640" alt="Kører billigt"></p>

### 💡 Hvad hvis – og hvilken elaftale
- **Hvad hvis** – hvad et større batteri, flere paneler eller intet batteri ville have betydet, regnet på dine egne
  sidste 30 dage med den samme plan.
- **Elaftaler** – hvilken aftale der ville have været billigst for *dit* forbrug, hver med sin egen batteriplan: alle
  private aftaler i Danmark (elpris.dk), Octopus i UK, alle elselskaber ved dit postnummer i Australien, Italiens
  åbne tilbud og dit forsyningsselskabs takster i USA. Andre steder: timepris mod fast pris. Vælg din egen aftale
  (under *Indstillinger → Elpris*) for at se, hvad du kan spare. Skjul den med ✕.

<p align="center"><img src="docs/deals_da.png" width="380" alt="Hvad hvis og elaftaler"></p>

### 🧠 Den lærer dit hjem

To slags prognoser side om side, og den bedste bestemmer:

- **Fra dag ét:** gennemsnittet for hver time og ugedag fra din egen historik, justeret for temperatur og helligdage.
- **Efterhånden:** ML-modeller for husets forbrug, solen (dine paneler, retning og skygge) og morgendagens priser, før
  de er ude. De får intet at sige de første tre uger, derefter en andel, der følger, hvor godt de rammer. Rammer de ved
  siden af – en ny varmepumpe, en ny bil – falder andelen igen af sig selv.
- **Morgendagens priser fra vejret, hvor strømmen laves:** prisgættet følger vinden ved dit prisområdes vindmøller og
  solen over dets solparker, ikke kun vejret ved dit hus – testet på 120 dage ramte det 14–17 % bedre i Vestdanmark og
  Tyskland.
- **Lærer også:** solprognosens sædvanlige fejl på skyede og klare dage, en sikkerhedsmargin i de dyre timer og bilens vaner.
- **Ingen statistik i Home Assistant?** Har din forbrugs-sensor ingen `state_class`, siger den til – og kan selv gemme
  historikken med ét tryk.
- **Plan mod virkelighed:** under *Plan* viser Selvkontrol-kortet i går time for time – hus, sol og batteri, planlagt
  mod det, der faktisk skete – og hvor præcis planen var i %. Tryk på en time for tallene.

<p align="center"><img src="docs/learn_da.png" width="380" alt="Det har den lært"> <img src="docs/pvr_da.png" width="380" alt="Plan mod virkelighed"></p>

### 🛡️ Sikker og nem
- **Test dit system** – prøver at holde, lade og sælge (og laderen, hvis bilen er sat til) ved højst 1 kW i et par
  minutter hver og tjekker, at batteriet faktisk gør det. Fejler et trin, prøver den selv inverterens andre sikre
  muligheder og beholder den, der virker (kan fortrydes). Alt sættes tilbage bagefter – også hvis Home Assistant
  genstarter undervejs.
- **Få hjælp** – på sin egen **Hjælp**-fane nederst: skriv hvad der er galt, vedhæft op til 3 billeder, og tryk *Send*. Testresultatet og diagnosen går
  privat til udvikleren, og du får et nummer. Du ser præcis, hvad der sendes, først.
- **Fortæller om opdateringer – uden at mase**: et lille kort i appen, når der er en nyere version – små rettelser når
  du er en uge bagud, nye funktioner efter to dage, og med det samme når en fejl, du havde, er rettet. *Senere* skjuler
  det i en uge. En besked i Home Assistant (aldrig på telefonen) kun når din egen fejl er rettet, eller ved en vigtig rettelse.
- **Svar fra udvikleren** – når udvikleren svarer på din *Få hjælp* (eller på en fejl, appen har sendt), står svaret
  på *Hjælp*-fanen, og du får en besked i Home Assistant. Du kan skrive tilbage derfra.
- **Retter selv enkle fejl**, vist som én linje med Fortryd: hovedsikring skrevet i ampere, batteriprocent som 0–1,
  effekt i kW uden enhed, pris i øre, en sensor der har skiftet navn eller er gået i stå.
- **En statuslampe** øverst – grøn, gul eller rød – med ét tryk til det, der skal ses på.
- **Altid den sikre vej:** gør batteriet det modsatte af det, det får besked på, kører det normalt i en time med en
  advarsel; en lader, der ikke vil starte, genstartes én gang.

<p align="center"><img src="docs/test_da.png" width="300" alt="Test dit system"> <img src="docs/help_da.png" width="300" alt="Få hjælp"></p>

### 🏠 Inde i Home Assistant
- Et panel i sidepanelet på 8 sprog, lyst og mørkt – med det rigtige vejr, årstider og højtider i energibilledet.
- **En rolig forside**: energiflowet, hvad batteriet gør nu og næste skridt, besparelsen og bilen – resten ét tryk væk
  under *Vis mere*.
- **Vælg et udseende** – Standard, eller en scene som hologram, realistisk eller natur, hvor strømmen løber som blødt lys
  gennem ledningerne, farvet efter hvor den kommer fra (sol, net eller batteri). Den følger den rigtige himmel og vejret,
  og hele appen får dens farver. Under Indstillinger.
- **Min elregning** – betalt indtil nu i måneden og hele måneden forventet (ud fra dine seneste 14 dage, med et groft
  spænd): strømmen med elselskabets del og
  abonnementerne (elselskab, netselskab, Energinet), med besparelsen foldet ind nedenunder. Netselskabet findes af sig
  selv ud fra din elpris, sammenholdt med alle netselskabers takster i Energinets åbne prisliste – ingen adresse, ingen
  indstillinger.
- **Et billede at dele** – ét tryk laver et højt kort med månedens besparelse, besparelsen dag for dag og det, Energy
  Pilot har lært om dit hus (kun det, den rent faktisk ved). Ingen navne, ingen adresse.

![Hologram, realistisk og natur](docs/designs_da.png)

<p align="center"><img src="docs/bill_da.png" width="380" alt="Min elregning"> <img src="docs/share_da.png" width="300" alt="Billedet at dele"></p>

- **Hvad den gjorde i dag** – en tynd strimmel under planen viser time for time, hvad batteriet gjorde, med et mærke
  hvor det ikke fulgte.
- **Dashboard-kort** til energiflow, batteri, bil og plan.
- **På din telefon** – links, der åbner Energy Pilot direkte fra telefonens hjemmeskærm som en app, uden at logge ind i
  Home Assistant. Giv hvert link et navn ("Min iPhone"), lad det kun se eller også ændre, og slet hvert link for sig.
  Virker også ude via Nabu Casa eller din egen fjernadgang (kræver følge-integrationen).
- **Sensorer** til dine egne automationer: beslutningen nu, næste opladning af batteri og bil, næste salg, **billigste
  time** (start opvaskeren der), hvad batteriet har sparet, og hvad strømmen i det kostede, **prisniveau** (billig /
  normal / dyr), **batteriets sundhed** (hvad det rummer mod det, der står på det) og **Problem** (tændt når noget skal ses på).
- **Knapper og kontakter:** *Lad nu*, *Klar kl.*, *Lad til*, *100 % til næste tur* og *Batteri-/Bil-styring*
  (Skygge / Styrer / Fra) – og det samme for hver ekstra bil, plus *Bil i laderen* når du har flere biler end ladebokse.
- **En handling til dine automationer:** `energy_pilot.charge_to` fylder batteriet til et niveau inden et klokkeslæt (og
  en dato) – i de billigste timer før, én gang, derefter som normalt. Smart før en planlagt strømafbrydelse:
  ```yaml
  action: energy_pilot.charge_to
  data:
    soc: 95
    time: "06:00"
    date: "2026-12-14"   # valgfri – uden den: næste gang klokken er 06:00
  ```
  `energy_pilot.cancel_charge_to` fjerner det igen. Det vises under *Mål for batteriet* i panelet, hvor ✕ fjerner det.
- **Spørg om bedste starttid:** `energy_pilot.best_start` svarer med det billigste tidspunkt at starte en maskine ud fra
  planen, med din egen overskudssol talt med – til dine egne knapper og scripts. Den starter intet selv:
  ```yaml
  action: energy_pilot.best_start
  data:
    run_hours: 3
    kwh: 1.2                         # valgfri
    finish_by: "2026-12-14 07:00:00" # valgfri
  response_variable: best            # best.start_time, best.avg_price, best.saving_per_kwh
  ```
- **Et indstillingstjek**, der forklarer med almindelige ord, når en indstilling ødelægger planen – med et tryk til at rette den.

- **Spørg din AI med dine egne ord** – "kan jeg starte opvasken nu?", "hvorfor lader batteriet ikke?", "hvor meget har vi sparet i denne måned?". Integrationen giver Home Assistants AI-assistenter (Google, ChatGPT, Claude eller en lokal) værktøjer til at slå det op. Slå **Energy Pilot** til én gang i assistentens indstillinger. Læser kun – uden AI ændrer intet sig.
- **Spørg Energy Pilot** direkte på forsiden – svaret kommer fra en AI-opgave (AI Task), du allerede har i Home Assistant
  (Google, OpenAI, en lokal), ud fra det Energy Pilot ved lige nu. En AI-opgave skriver kun tekst: den kan ikke tænde eller
  slukke noget. Ingen AI-opgave, ingen boks.

### 🧩 Flere opsætninger – flere batterier og ladere, off-grid, effekttarif

- **Anden produktion** – en lille vindmølle eller vandkraft: tæller med i energibalancen, bilens overskud og
  besparelsen, men holdes ude af solprognosen.
- **Flere husbatterier** – fx SolarEdge og Victron: planlægges som ét, styres hver gennem sin egen inverter og sættes
  til at styre hver for sig. Det ene lader aldrig fra det andet.
- **Et batteri, et andet system styrer** – fx en Homevolt, som Tibber styrer: sæt den til *Kun overvåg*. Den vises og
  tælles med i husets regnskab, styres aldrig, og dine andre batterier lader aldrig fra den.
- **Bilen ikke fra husbatteriet** – én kontakt: mens bilen lader, holder batteriet, så bilen tager strøm fra nettet og
  solen.
- **Flere ladebokse** – hver bil har sin egen *lad nu*, *klar kl.* og *højst*, og tilsammen holdes de under hovedsikringen.

  ![To batterier og to ladebokse](docs/multi_da.png)
- **Flere biler end ladebokse** – tilføj bilerne, hver med eget navn, størrelse, mål og klar-tid (en bil uden for Home
  Assistant skal kun have navn og størrelse). Hver ladeboks finder selv bilen: ud fra bilens egen sensor, ellers ud fra
  den effekt den lader med, når den kender bilerne, ellers samme bil som sidst. Gætter den forkert, vælger du med ét tryk.

  ![To ladebokse, tre biler](docs/cars_da.png)

- **Ingen husforbrug-sensor nødvendig** – den regner huset ud fra net, sol, batteri og bil.
- **Enhver solprognose** – Solcast, Open-Meteo, Forecast.Solar … eller sin egen ud fra vejret og anlæggets historik.
- **Særlige opsætninger** – flere solanlæg lægges sammen, batteriets og nettets fortegn findes selv (for hvert batteri,
  når du har flere), og en skiftende salgspris kan komme fra en sensor, din egen tarifplan (med daglig grænse) eller
  følge markedsprisen plus dit elselskabs eget tillæg – eller en procentbonus i de timer, du vælger, eller fra
  solopgang til solnedgang (Holland fra 2027). Din egen pris-hjælper virker også (i kr, øre, €, £ …), selv en der
  skriver prisen som tekst ("6.72 p"). Og den siger til, hvis en batterisensor kun viser opladning eller kun afladning.
- **Din egen aftale** – i Danmark vælger du din købs- og salgsaftale (fra Strømligning), i Belgien din salgsaftale
  (fra den flamske myndigheds liste): så bruger planen deres rigtige priser. Belgiens dynamiske aftaler kan også sætte en
  faktor på markedsprisen for køb og salg og moms på salg. Den belgiske pris-integration (be_electricity_prices) kan
  vælges direkte: dens all-in-pris og salgspris, med de kommende timer.
- **Kvarters- eller timeafregning** – planlægger i kvarterer, hvor markedet sætter dem, eller i hele timer med *Mit
  elselskab afregner pr. time*.
- **Overførsel dag og nat** (uden for Danmark) – netselskabets dag- og natpris oveni spotprisen, med landets
  sædvanlige nattimer udfyldt (Finland 22–07, Sverige og Norge 22–06).
- **Effekttarif** (Belgien, Norge, Sverige) – holder øje med månedens top og barberer den af med batteriet, med en
  reserve til toppene. Månedens top står på energiflowet og dashboard-kortet.
- **Off-grid** – generatoren bliver "nettet": den starter, før batteriet når reserven, kører længe ad gangen og altid ved nødgrænsen.
- **Din egen AppDaemon i skygge** – kører din nuværende opsætning uændret ved siden af og viser, hvor tit de er enige.


## Dashboard-kort

Tilføj dem fra kortvælgeren – søg efter *Energipilot* – og vælg en visning: Alt, Energiflow, **Status** (lille, til en
telefon: hvad den gør nu, hvorfor og hvad der sker næste gang), Batteri (med niveauet de næste 24 timer), Dagens plan,
Bilen eller Besparelse. Planen viser morgendagens billigste timer med priser og elprisen lige nu – tryk på en time for
dens pris og hvad planen gør. De følger dit Home Assistant-tema. Kortet følger med integrationen – installér den fra
Marketplace (HACS): `https://github.com/Clahen86/Energy-pilot` (type Integration).

![Dashboard-kort](docs/cards.png)

## Det skal du bruge

| | |
|---|---|
| **Krav** | Home Assistant og en sensor for husets forbrug (W) – eller net- og solsensorer, så regner den huset ud |
| **Priser** | Intet – spotpriser for 26 europæiske lande er indbygget. Strømligning, Nord Pool, Tibber, Energi Data Service m.fl. bruges, hvis du har dem. |
| **Valgfrit** | Solceller, husbatteri, elbil-lader – en af dem, alle, eller ingen |

## Mærker

Alt går gennem enhedens egen Home Assistant-integration. Ingen profil til din? Vælg selv dens kontroller – eller dine
egne scripts – for hvert trin under Indstillinger → Husbatteri → Inverter-styring → Selv valgt. Når den består selvtesten,
deler ét tryk den, så næste version finder den inverter af sig selv for alle (kun styringerne – ingen navne).<br>
✅ kører i rigtig brug · 🧪 bygget ud fra integrationens egen kode, venter på at nogen med udstyret prøver det<br>
Alle inverter-profiler med hvad de kan, og hvad man skal vide: [inverter-kataloget](docs/compatibility.md) (på engelsk).

| | |
|---|---|
| **Inverter / batteri** | ✅ Growatt SPH (SPA) · ✅ Victron (ESS) · ✅ Deye (Solarman) · 🧪 Deye / Sunsynk (Sunsynk add-on) · 🧪 Luxpower (LuxPython) · 🧪 Solis (SolaX Modbus, FB00+ og ældre) · 🧪 Victron (Home Assistant's Victron GX) · 🧪 SolaX Gen4+ (remote control) · 🧪 Canadian Solar EP Cube · ✅ GoodWe (ET/EH/BT/BH) · ✅ Alpha ESS · ✅ SolaX (SolaX Modbus) · ✅ Deye (ESPHome) · ✅ EcoFlow PowerStream · ✅ Kostal (Modbus control) · 🧪 GoodWe EMS · 🧪 Growatt MIN/MOD TL-XH · 🧪 Growatt (cloud) · 🧪 Sofar · 🧪 Sigenergy (lokal Modbus eller sigenergy2mqtt) · 🧪 Tesla Powerwall · 🧪 Enphase IQ Battery · 🧪 Megarevo · 🧪 Huawei · 🧪 Sungrow · 🧪 Fronius (GEN24) · 🧪 SolarEdge · 🧪 Fox ESS · 🧪 GivEnergy · 🧪 Solis · 🧪 myenergi libbi · 🧪 Marstek Venus · 🧪 Luxpower · 🧪 E3DC · 🧪 GivEnergy (GivTCP) · 🧪 Anker SOLIX (også Ankers egen integration) · 🧪 Kostal Plenticore · 🧪 SolaX Gen2/Gen3 · 🧪 Growatt (SolaX Modbus) · 🧪 Off-grid via ESPHome (Growatt SPF, SRNE, Voltronic/MPP) · 🧪 Luxpower/EG4 (MonitorMySolar) · 🧪 Zendure SolarFlow/Hyper · 🧪 EcoFlow PowerOcean (lokal Modbus) · 🧪 EcoFlow PowerOcean (ef_powerocean_tcpmodbus) · 🧪 EcoFlow STREAM (EcoFlows lokale integration) · 🧪 Marstek Venus (lokal API) · 🧪 Voltronic/Axpert (MQTT, vælges selv) · alle andre ved at vælge kontrollerne selv |
| **Elbil-lader** | ✅ KEBA · ✅ Easee · 🧪 Zaptec · 🧪 go-e · 🧪 Wallbox · 🧪 Peblar · 🧪 OCPP · 🧪 Alfen · 🧪 Ohme · 🧪 myenergi zappi · 🧪 Hypervolt · 🧪 DEFA Power · 🧪 Evnex · 🧪 Tuya-elbillader · 🧪 Sigenergy AC-lader · 🧪 Deye SUN-EVSE (ha-solarman) · alle med en kontakt og en strømindstilling |
| **Priser** | ✅ Strømligning · ✅ indbyggede spotpriser · ✅ Octopus · 🧪 Nord Pool · 🧪 Tibber · 🧪 Energi Data Service · 🧪 ENTSO-E · 🧪 Amber · 🧪 EDF Tempo · 🧪 EnergyZero · 🧪 easyEnergy · 🧪 Frank Energie · 🧪 Zonneplan · 🧪 Ecosmart og Warden (New Zealand) · tarifplaner |

**SolarEdge (Modbus Multi):** slå *Power Control Options → Storage Control* til i integrationens indstillinger – først da kommer batteristyringen.<br>
**GoodWe BP (ældre, fx GW5000S-BP):** hold og dække huset virker, men opladning fra nettet gør ikke endnu – GoodWe-biblioteket kan ikke styre det på denne familie. Energipilot planlægger så uden opladning fra nettet.<br>
**Luxpower/EG4 via MonitorMySolar:** sæt AC-opladningens og den tvungne afladnings vindue 1 til 00:00–23:59 én gang – de kører kun inden for vinduet.<br>
**Zendure:** vælg din P1-måler i Zendure-integrationen – den styrer kun, når måleren opdaterer.<br>
**Alpha ESS:** Opret i AlphaESS-appen én kort lade- og én kort afladeperiode (fx 00:00–00:15) på alle ugedage, og slå tidsstyring til. Integrationen kan kun ændre perioder, der allerede findes – Energipilot overtager dem og sætter selv tiderne.

## Spørgsmål

**Kan den køre ved siden af det system, jeg bruger i dag?**

Ja – det er det, skygge er til. Den styrer aldrig en del, som et andet system styrer, medmindre du beder om det.

**Sender den data nogen steder hen?**

Kun til udvikleren, og kun det, der står her. Hver installation har et tilfældigt id, som appen selv laver.

- **Lær sammen** (slået til, medmindre du slår det fra under *Indstillinger*): én gang i døgnet en lille linje –
  version, land, hvilken inverter/lader/priskilde, hvad huset har, Skygge eller Styrer, sparet denne måned (afrundet) –
  plus testresultater, hvad den har rettet selv, og fejl i appen. Den sender også **hvordan den er sat op**, så
  mærkeprofilerne kan rettes: for inverter, batteri og lader integrationen, mærke og model, hvilke entiteter der bruges
  og til hvad (uden dit eget enhedsnavn – `select.<enhed>_export_limiter`), deres værdier, og hvad der fejlede. Aldrig
  navne på personer, adresse, område eller forbrug time for time.
- **Del time for time og område** (slået fra, indtil du siger ja – forsiden spørger én gang, og det ligger under
  *Indstillinger*): gårsdagens forbrug, sol, batteriniveau og pris time for time, og hvert kvarter din sol mod prognosen
  og om nettet er nede, for et område på ca. 10 km. Til gengæld rettes solprognosen af naboernes sol, du får besked,
  når strømmen går i nærheden, og prognoserne bliver bedre for alle. Forbrug time for time kan vise, hvornår nogen er
  hjemme – derfor er det dit valg.
- **Fælles rettelser**: når tre hjem med samme inverter finder samme rettelse i selvtesten, går den først til
  udvikleren. Først når den er godkendt, får alle med den inverter den – og en fælles rettelse kan aldrig vende
  opladning til salg eller omvendt eller vælge en tilstand, der kan tage huset af nettet.
- **Del min opsætning** (slået fra, medmindre du slår det til under *Indstillinger*): så sendes de fulde entity-navne på
  inverter, batteri og lader også.
- **Få hjælp** – kun når du trykker, og du ser præcis, hvad der sendes, først: testresultatet, dine indstillinger (uden
  adgangskoder), målingerne og planen, plus din besked og dine billeder.

Alt andet bliver hjemme hos dig – ML-modellerne kører også der. Den henter offentlige data: vejr (Open-Meteo),
spotpriser (Energi Data Service, energy-charts.info) og valutakurser (ECB).

**Hvad hvis internettet går ned?**

Den planlægger videre med de priser og det vejr, den allerede har, og siger i appen, at den er uden internet. Invertere
og ladere på dit eget netværk (Modbus, ESPHome, SolarAssistant …) styres stadig; en, der styres gennem producentens sky,
venter, til nettet er tilbage – det står der i appen.

**Skal jeg have et batteri?**

Nej. Med kun solceller planlægger og viser den din dag. Med kun en lader lader den bilen i de billigste perioder.

**Noget ser forkert ud – hvad gør jeg?**

Kør **Test dit system** (under Styring), og åbn så **Hjælp**-fanen – skriv hvad der er galt, og vedhæft gerne et
billede. Det kræver ingen GitHub-konto. Du kan også *Hente diagnosefil* dér og vedhæfte den i et
[issue](https://github.com/Clahen86/Energy-pilot/issues).

## Godt at vide

- 🧪-profilerne er ikke prøvet på rigtige anlæg endnu – kør **Test dit system** først, og tryk *Få hjælp* for at sende mig resultatet.
- Sprog: dansk, engelsk, tysk, fransk, hollandsk, svensk, norsk og italiensk – følger Home Assistants sprog.

MIT-licens.

