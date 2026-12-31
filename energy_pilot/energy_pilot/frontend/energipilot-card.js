// Energipilot dashboard cards: energy flow, today's plan, the car, the battery - or all of them.
// type: custom:energipilot-card   view: flow | plan | car | battery | savings | status | bill | overview
// design: standard | future | realistic | nature (flow and overview)
// Live numbers come straight from your own sensors (sensor.energipilot tells which ones), so they move at once.

const SENSOR = "sensor.energipilot";
// What the battery saved - the companion integration's sensors, found by what they are (their names follow the language).
const STAT_T = {"da": {"view": "Status", "next": "Næste: lader {a}–{b} til {p} %", "now": "nu"}, "en": {"view": "Status", "next": "Next: charging {a}–{b} to {p} %", "now": "now"}, "pl": {"view": "Stan", "next": "Następnie: ładowanie {a}–{b} do {p} %", "now": "teraz"}, "de": {"view": "Status", "next": "Als Nächstes: lädt {a}–{b} auf {p} %", "now": "jetzt"}, "fr": {"view": "Statut", "next": "Ensuite : charge {a}–{b} jusqu'à {p} %", "now": "maint."}, "nl": {"view": "Status", "next": "Hierna: laadt {a}–{b} tot {p} %", "now": "nu"}, "sv": {"view": "Status", "next": "Nästa: laddar {a}–{b} till {p} %", "now": "nu"}, "nb": {"view": "Status", "next": "Neste: lader {a}–{b} til {p} %", "now": "nå"}};
const SAVE_T = {
  da: { view: "Sparet", today: "Sparet i dag", yesterday: "I går", month: "Måned", year: "År", total: "I alt" },
  en: { view: "Saved", today: "Saved today", yesterday: "Yesterday", month: "Month", year: "Year", total: "In all" }, pl: { view: "Zapisano", today: "Dzisiejsze oszczędności", yesterday: "Wczoraj", month: "Miesiąc", year: "Rok", total: "Łącznie" },
  de: { view: "Gespart", today: "Heute gespart", yesterday: "Gestern", month: "Monat", year: "Jahr", total: "Insgesamt" },
  fr: { view: "Économisé", today: "Économisé aujourd'hui", yesterday: "Hier", month: "Mois", year: "Année", total: "Au total" },
  nl: { view: "Bespaard", today: "Vandaag bespaard", yesterday: "Gisteren", month: "Maand", year: "Jaar", total: "Totaal" },
  sv: { view: "Sparat", today: "Sparat i dag", yesterday: "I går", month: "Månad", year: "År", total: "Totalt" },
  nb: { view: "Spart", today: "Spart i dag", yesterday: "I går", month: "Måned", year: "År", total: "Totalt" },
};
// "My bill" (#300): what the house costs - today, this month and the whole month - under a bar a child understands:
// the price now in green, yellow or red, the sun today, the battery and what the house uses today.
const BILL_T = {
  da: { exp: "forventet", view: "Min elregning", price: "Pris nu", lv: ["Billig strøm – godt tidspunkt", "Almindelig pris", "Dyr strøm – vent gerne"], sun: "Sol i dag", battery: "Batteri", use: "Forbrug i dag", today: "I dag", month: "Måneden indtil nu", whole: "Hele måneden (forventet)", cheapest: "Billigst {a}–{b}", none: "Regningen kommer, når Energy Pilot har målt lidt." },
  en: { exp: "expected", view: "My bill", price: "Price now", lv: ["Cheap power – good time", "Normal price", "Expensive power – better wait"], sun: "Sun today", battery: "Battery", use: "Use today", today: "Today", month: "This month so far", whole: "Whole month (expected)", cheapest: "Cheapest {a}–{b}", none: "The bill shows once Energy Pilot has measured a little." },
  de: { exp: "erwartet", view: "Meine Stromrechnung", price: "Preis jetzt", lv: ["Günstiger Strom – gute Zeit", "Normaler Preis", "Teurer Strom – lieber warten"], sun: "Sonne heute", battery: "Batterie", use: "Verbrauch heute", today: "Heute", month: "Monat bisher", whole: "Ganzer Monat (erwartet)", cheapest: "Am günstigsten {a}–{b}", none: "Die Rechnung erscheint, sobald Energy Pilot etwas gemessen hat." },
  fr: { exp: "prévu", view: "Ma facture", price: "Prix actuel", lv: ["Électricité bon marché – bon moment", "Prix normal", "Électricité chère – mieux vaut attendre"], sun: "Soleil aujourd'hui", battery: "Batterie", use: "Conso. aujourd'hui", today: "Aujourd'hui", month: "Ce mois-ci", whole: "Mois entier (prévu)", cheapest: "Moins cher {a}–{b}", none: "La facture s'affiche dès qu'Energy Pilot a un peu mesuré." },
  nl: { exp: "verwacht", view: "Mijn rekening", price: "Prijs nu", lv: ["Goedkope stroom – goed moment", "Gewone prijs", "Dure stroom – liever wachten"], sun: "Zon vandaag", battery: "Batterij", use: "Verbruik vandaag", today: "Vandaag", month: "Deze maand tot nu", whole: "Hele maand (verwacht)", cheapest: "Goedkoopst {a}–{b}", none: "De rekening verschijnt zodra Energy Pilot wat gemeten heeft." },
  sv: { exp: "väntat", view: "Min elräkning", price: "Pris nu", lv: ["Billig el – bra läge", "Vanligt pris", "Dyr el – vänta gärna"], sun: "Sol i dag", battery: "Batteri", use: "Förbrukning i dag", today: "I dag", month: "Månaden hittills", whole: "Hela månaden (väntat)", cheapest: "Billigast {a}–{b}", none: "Räkningen visas när Energy Pilot har mätt lite." },
  nb: { exp: "forventet", view: "Min strømregning", price: "Pris nå", lv: ["Billig strøm – godt tidspunkt", "Vanlig pris", "Dyr strøm – vent gjerne"], sun: "Sol i dag", battery: "Batteri", use: "Forbruk i dag", today: "I dag", month: "Måneden så langt", whole: "Hele måneden (forventet)", cheapest: "Billigst {a}–{b}", none: "Regningen vises når Energy Pilot har målt litt." },
  pl: { exp: "prognoza", view: "Mój rachunek", price: "Cena teraz", lv: ["Tani prąd – dobry moment", "Zwykła cena", "Drogi prąd – lepiej poczekać"], sun: "Słońce dziś", battery: "Magazyn", use: "Zużycie dziś", today: "Dziś", month: "Ten miesiąc do teraz", whole: "Cały miesiąc (prognoza)", cheapest: "Najtaniej {a}–{b}", none: "Rachunek pojawi się, gdy Energy Pilot trochę zmierzy." },
};
// "Away" (the companion's switch and date): a holiday - the plan counts on standby use until the day home again.
const AWAY_T = {
  da: { t: "Væk", on: "Væk til {d}", open: "Væk, til I slår det fra", home: "Hjemme igen" },
  en: { t: "Away", on: "Away until {d}", open: "Away until you turn it off", home: "Home again" },
  pl: { t: "Nieobecność", on: "Nieobecni do {d}", open: "Nieobecni, dopóki nie wyłączysz", home: "Powrót" },
  de: { t: "Abwesend", on: "Weg bis {d}", open: "Weg, bis du es ausschaltest", home: "Wieder zu Hause" },
  fr: { t: "Absent", on: "Absent jusqu'au {d}", open: "Absent jusqu'à ce que vous l'éteigniez", home: "De retour le" },
  nl: { t: "Weg", on: "Weg tot {d}", open: "Weg tot je het uitzet", home: "Weer thuis" },
  sv: { t: "Borta", on: "Borta till {d}", open: "Borta tills du stänger av", home: "Hemma igen" },
  nb: { t: "Borte", on: "Borte til {d}", open: "Borte til du slår det av", home: "Hjemme igjen" },
  it: { t: "Via", on: "Via fino al {d}", open: "Via finché non lo spegni", home: "Di nuovo a casa" },
};
const XL_T = { da: ["Varmepumpe", "Ekstra forbrug"], en: ["Heat pump", "Extra load"], de: ["Wärmepumpe", "Zusatzverbrauch"], fr: ["Pompe à chaleur", "Conso. en plus"],
  nl: ["Warmtepomp", "Extra verbruik"], sv: ["Värmepump", "Extra förbrukning"], nb: ["Varmepumpe", "Ekstra forbruk"], it: ["Pompa di calore", "Consumo extra"], pl: ["Pompa ciepła", "Dodatkowe zużycie"] };
// The price now in the energy picture's corner (an option on the card, #339): green, yellow or red like "My bill"
const PTAG_T = { da: ["Elpris nu", "Vis elprisen i billedet"], en: ["Power price now", "Show the power price in the picture"], de: ["Strompreis jetzt", "Strompreis im Bild zeigen"],
  fr: ["Prix actuel", "Afficher le prix dans l'image"], nl: ["Stroomprijs nu", "Stroomprijs in het beeld tonen"], sv: ["Elpris nu", "Visa elpriset i bilden"],
  nb: ["Strømpris nå", "Vis strømprisen i bildet"], it: ["Prezzo ora", "Mostra il prezzo nell'immagine"], pl: ["Cena prądu teraz", "Pokaż cenę prądu na obrazku"] };
// the price's level today, under its number in the design's box
const PEAK_T = { da: "Månedens top", en: "Month's peak", de: "Monatsspitze", fr: "Pointe du mois", nl: "Maandpiek", sv: "Månadens topp",
  nb: "Månedens topp", it: "Picco del mese", pl: "Szczyt miesiąca" };
// The plan's header: the cheapest hours ahead, with their day and price (#274: "21:00 · 22:00 · 23:00" said nothing)
const CHEAP_T = { da: ["Billigst", "i dag", "i morgen", "Elpris nu", "lader", "Batteriet lader"], en: ["Cheapest", "today", "tomorrow", "Power price now", "charges", "Battery charges"],
  de: ["Am günstigsten", "heute", "morgen", "Strompreis jetzt", "lädt", "Batterie lädt"], fr: ["Le moins cher", "aujourd'hui", "demain", "Prix actuel", "charge", "La batterie charge"],
  nl: ["Goedkoopst", "vandaag", "morgen", "Stroomprijs nu", "laadt", "Batterij laadt"], sv: ["Billigast", "i dag", "i morgon", "Elpris nu", "laddar", "Batteriet laddar"],
  nb: ["Billigst", "i dag", "i morgen", "Strømpris nå", "lader", "Batteriet lader"], it: ["Più economico", "oggi", "domani", "Prezzo ora", "in carica", "Batteria in carica"],
  pl: ["Najtaniej", "dziś", "jutro", "Cena teraz", "ładuje się", "Magazyn się ładuje"] };
const PLVL_T = { da: ["Billig", "Normal", "Dyr"], en: ["Cheap", "Normal", "Dear"], de: ["Günstig", "Normal", "Teuer"], fr: ["Bon marché", "Normal", "Cher"],
  nl: ["Goedkoop", "Normaal", "Duur"], sv: ["Billigt", "Normalt", "Dyrt"], nb: ["Billig", "Normal", "Dyr"], it: ["Economico", "Normale", "Caro"], pl: ["Tanio", "Normalnie", "Drogo"] };
const SAVE_KEYS = { today: "saved_today", yesterday: "saved_yesterday", month: "saved_month", year: "saved_year", total: "saved_total" };
const P = {
  heat: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="12" cy="12" r="4.2"/><path d="M12 7.8v8.4M7.8 12h8.4"/>',
  plug: '<path d="M9 2v5M15 2v5M6 7h12v4a6 6 0 0 1-12 0zM12 17v5"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  grid: '<path d="M12 2 7 22M12 2l5 20M8.5 9h7M7.3 15h9.4M5 6h14"/>',
  house: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/>',
  battery: '<rect x="7" y="4" width="10" height="17" rx="2.5"/><path d="M10 2h4M10 14l2-4 2 4h-4"/>',
  car: '<path d="M5 16h14M4 16v-3l2-5a2 2 0 0 1 1.9-1.4h8.2A2 2 0 0 1 18 8l2 5v3"/><circle cx="7.5" cy="16.5" r="1.8"/><circle cx="16.5" cy="16.5" r="1.8"/>',
  bolt: '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>', pause: '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
  down: '<path d="M12 5v14M5 12l7 7 7-7"/>', up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
};
P.watched = P.battery;  // the watched battery's circle (#119)
const TX = {
  da: { evs: {"soc": "Batteri", "to": "Lad til", "trip": "100 % til turen", "reached": "Nået målet"}, leg: {"price": "Pris", "sun": "Sol", "house": "Huset", "soc": "Batteriniveau", "car": "Bilen lader", "export": "Batteriet sælger"}, sun: "Sol", other: "Andet", grid: "Net", buy: "Køber", sell: "Sælger", charging: "Lader", discharging: "Aflader", idle: "Hviler", usable: "kan bruges", plugged: "Sat i", notPlugged: "Ikke sat i",
    plan: "Dagens plan", car: "Bilen", battery: "Batteri", target: "mål", price: "Pris nu", chargeNow: "Lad nu", readyAt: "Klar kl.", atMost: "Højst",
    cheap: "billig", mid: "normal", dear: "dyr", cheapest: "Billigste timer", noData: "Energipilot kører ikke endnu", tomorrow: "I morgen",
    reasons: { discharge: "Strømmen er dyr nu, så batteriet tager over.", charge: "Solen giver overskud - det gemmes.", grid: "Strømmen er billig - batteriet fyldes.", hold: "Strømmen gemmes til de dyre timer.", export: "Strømmen er dyr nu – batteriet sælger til nettet." },
    views: { overview: "Alt", flow: "Energiflow", plan: "Dagens plan", car: "Bilen", battery: "Batteri" }, view: "Visning", title: "Titel" },
  en: { evs: {"soc": "Battery", "to": "Charge to", "trip": "100 % for the trip", "reached": "Target reached"}, leg: {"price": "Price", "sun": "Sun", "house": "House", "soc": "Battery level", "car": "Car charges", "export": "Battery sells"}, sun: "Sun", other: "Other", grid: "Grid", buy: "Buying", sell: "Selling", charging: "Charging", discharging: "Discharging", idle: "Idle", usable: "usable", plugged: "Plugged in", notPlugged: "Not plugged in",
    plan: "Today's plan", car: "The car", battery: "Battery", target: "target", price: "Price now", chargeNow: "Charge now", readyAt: "Ready at", atMost: "At most",
    cheap: "cheap", mid: "normal", dear: "dear", cheapest: "Cheapest hours", noData: "Energy Pilot isn't running yet", tomorrow: "Tomorrow",
    reasons: { discharge: "Power is expensive now, so the battery takes over.", charge: "The sun gives a surplus - it's stored.", grid: "Power is cheap - the battery fills up.", hold: "The power is kept for the expensive hours.", export: "Power is expensive now – the battery sells to the grid." },
    views: { overview: "Everything", flow: "Energy flow", plan: "Today's plan", car: "The car", battery: "Battery" }, view: "View", title: "Title" }, pl: { evs: {"soc": "Magazyn", "to": "Ładuj do", "trip": "100 % na wyjazd", "reached": "Osiągnięto cel"}, leg: {"price": "Cena", "sun": "Słońce", "house": "Dom", "soc": "Poziom naładowania magazynu", "car": "Auto się ładuje", "export": "Sprzedaż energii z magazynu"}, sun: "Słońce", other: "Inne", grid: "Sieć", buy: "Kupowanie", sell: "Sprzedawanie", charging: "Ładowanie", discharging: "Rozładowywanie", idle: "Bezczynność", usable: "użyteczne", plugged: "Podłączone", notPlugged: "Niepodłączone",
    plan: "Plan na dziś", car: "Auto", battery: "Magazyn", target: "cel", price: "Aktualna cena", chargeNow: "Ładuj teraz", readyAt: "Gotowe o", atMost: "Maksymalnie",
    cheap: "tanio", mid: "normalny", dear: "drogo", cheapest: "Najtańsze godziny", noData: "Energy Pilot jeszcze nie działa", tomorrow: "Jutro",
    reasons: { discharge: "Prąd jest teraz drogi, więc magazyn zasila dom.", charge: "Fotowoltaika daje nadwyżkę - trafia ona do magazynu.", grid: "Prąd jest tani - magazyn się ładuje.", hold: "Energia zostaje w magazynie na droższe godziny.", export: "Prąd jest teraz drogi – magazyn oddaje energię do sieci." },
    views: { overview: "Wszystko", flow: "Przepływ energii", plan: "Plan na dziś", car: "Auto", battery: "Magazyn" }, view: "Widok", title: "Tytuł" },
  de: {"evs": {"soc": "Batterie", "to": "Laden bis", "trip": "100 % für die Fahrt", "reached": "Ziel erreicht"}, "leg": {"price": "Preis", "sun": "Sonne", "house": "Haus", "soc": "Batteriestand", "car": "Auto lädt", "export": "Batterie speist ein"}, "sun": "Sonne", "other": "Andere", "grid": "Netz", "buy": "Bezug", "sell": "Einspeisung", "charging": "Lädt", "discharging": "Entlädt", "idle": "Ruht", "usable": "nutzbar", "plugged": "Angesteckt", "notPlugged": "Nicht angesteckt", "plan": "Plan für heute", "car": "Das Auto", "battery": "Batterie", "target": "Ziel", "price": "Preis jetzt", "chargeNow": "Jetzt laden", "readyAt": "Fertig um", "atMost": "Höchstens", "cheap": "günstig", "mid": "normal", "dear": "teuer", "cheapest": "Günstigste Stunden", "noData": "Energy Pilot läuft noch nicht", "tomorrow": "Morgen", "reasons": {"discharge": "Strom ist jetzt teuer, also übernimmt die Batterie.", "charge": "Die Sonne liefert Überschuss – er wird gespeichert.", "grid": "Strom ist günstig – die Batterie füllt sich.", "hold": "Der Strom wird für die teuren Stunden aufgehoben.", "export": "Strom ist jetzt teuer – die Batterie speist ins Netz ein."}, "views": {"overview": "Alles", "flow": "Energiefluss", "plan": "Plan für heute", "car": "Das Auto", "battery": "Batterie"}, "view": "Ansicht", "title": "Titel"},
  fr: {"evs": {"soc": "Batterie", "to": "Charger jusqu'à", "trip": "100 % pour le trajet", "reached": "Objectif atteint"}, "leg": {"price": "Prix", "sun": "Soleil", "house": "Maison", "soc": "Niveau batterie", "car": "La voiture charge", "export": "La batterie vend"}, "sun": "Soleil", "other": "Autre", "grid": "Réseau", "buy": "Achat", "sell": "Vente", "charging": "En charge", "discharging": "En décharge", "idle": "Au repos", "usable": "utilisables", "plugged": "Branchée", "notPlugged": "Non branchée", "plan": "Plan du jour", "car": "La voiture", "battery": "Batterie", "target": "objectif", "price": "Prix actuel", "chargeNow": "Charger maintenant", "readyAt": "Prête à", "atMost": "Au maximum", "cheap": "bon marché", "mid": "normal", "dear": "cher", "cheapest": "Heures les moins chères", "noData": "Energy Pilot ne tourne pas encore", "tomorrow": "Demain", "reasons": {"discharge": "L'électricité est chère, la batterie prend le relais.", "charge": "Le soleil donne un surplus – il est stocké.", "grid": "L'électricité est bon marché – la batterie se remplit.", "hold": "L'énergie est gardée pour les heures chères.", "export": "L'électricité est chère – la batterie vend au réseau."}, "views": {"overview": "Tout", "flow": "Flux d'énergie", "plan": "Plan du jour", "car": "La voiture", "battery": "Batterie"}, "view": "Vue", "title": "Titre"},
  nl: {"evs": {"soc": "Accu", "to": "Laden tot", "trip": "100 % voor de rit", "reached": "Doel bereikt"}, "leg": {"price": "Prijs", "sun": "Zon", "house": "Huis", "soc": "Batterijniveau", "car": "Auto laadt", "export": "Batterij verkoopt"}, "sun": "Zon", "other": "Overig", "grid": "Net", "buy": "Afname", "sell": "Teruglevering", "charging": "Laadt", "discharging": "Ontlaadt", "idle": "Rust", "usable": "bruikbaar", "plugged": "Aangesloten", "notPlugged": "Niet aangesloten", "plan": "Plan voor vandaag", "car": "De auto", "battery": "Batterij", "target": "doel", "price": "Prijs nu", "chargeNow": "Nu laden", "readyAt": "Klaar om", "atMost": "Maximaal", "cheap": "goedkoop", "mid": "normaal", "dear": "duur", "cheapest": "Goedkoopste uren", "noData": "Energy Pilot draait nog niet", "tomorrow": "Morgen", "reasons": {"discharge": "Stroom is nu duur, dus de batterij neemt het over.", "charge": "De zon geeft een overschot – het wordt opgeslagen.", "grid": "Stroom is goedkoop – de batterij vult zich.", "hold": "De stroom wordt bewaard voor de dure uren.", "export": "Stroom is nu duur – de batterij verkoopt aan het net."}, "views": {"overview": "Alles", "flow": "Energiestroom", "plan": "Plan voor vandaag", "car": "De auto", "battery": "Batterij"}, "view": "Weergave", "title": "Titel"},
  sv: {"evs": {"soc": "Batteri", "to": "Ladda till", "trip": "100 % till resan", "reached": "Målet nått"}, "leg": {"price": "Pris", "sun": "Sol", "house": "Huset", "soc": "Batterinivå", "car": "Bilen laddar", "export": "Batteriet säljer"}, "sun": "Sol", "other": "Övrigt", "grid": "Nät", "buy": "Köper", "sell": "Säljer", "charging": "Laddar", "discharging": "Laddar ur", "idle": "Vilar", "usable": "användbart", "plugged": "Inkopplad", "notPlugged": "Inte inkopplad", "plan": "Dagens plan", "car": "Bilen", "battery": "Batteri", "target": "mål", "price": "Pris nu", "chargeNow": "Ladda nu", "readyAt": "Klar kl.", "atMost": "Högst", "cheap": "billigt", "mid": "normalt", "dear": "dyrt", "cheapest": "Billigaste timmarna", "noData": "Energy Pilot körs inte än", "tomorrow": "I morgon", "reasons": {"discharge": "Strömmen är dyr nu, så batteriet tar över.", "charge": "Solen ger överskott – det lagras.", "grid": "Strömmen är billig – batteriet fylls.", "hold": "Strömmen sparas till de dyra timmarna.", "export": "Elen är dyr nu – batteriet säljer till nätet."}, "views": {"overview": "Allt", "flow": "Energiflöde", "plan": "Dagens plan", "car": "Bilen", "battery": "Batteri"}, "view": "Vy", "title": "Titel"},
  nb: {"evs": {"soc": "Batteri", "to": "Lad til", "trip": "100 % til turen", "reached": "Målet nådd"}, "leg": {"price": "Pris", "sun": "Sol", "house": "Huset", "soc": "Batterinivå", "car": "Bilen lader", "export": "Batteriet selger"}, "sun": "Sol", "other": "Annet", "grid": "Nett", "buy": "Kjøper", "sell": "Selger", "charging": "Lader", "discharging": "Lader ut", "idle": "Hviler", "usable": "kan brukes", "plugged": "Koblet til", "notPlugged": "Ikke koblet til", "plan": "Dagens plan", "car": "Bilen", "battery": "Batteri", "target": "mål", "price": "Pris nå", "chargeNow": "Lad nå", "readyAt": "Klar kl.", "atMost": "Høyst", "cheap": "billig", "mid": "normal", "dear": "dyr", "cheapest": "Billigste timer", "noData": "Energipilot kjører ikke ennå", "tomorrow": "I morgen", "reasons": {"discharge": "Strømmen er dyr nå, så batteriet tar over.", "charge": "Solen gir overskudd – det lagres.", "grid": "Strømmen er billig – batteriet fylles.", "hold": "Strømmen spares til de dyre timene.", "export": "Strømmen er dyr nå – batteriet selger til nettet."}, "views": {"overview": "Alt", "flow": "Energiflyt", "plan": "Dagens plan", "car": "Bilen", "battery": "Batteri"}, "view": "Visning", "title": "Tittel"},
};
const DESIGN_KEYS = ["standard", "future", "realistic", "nature"];
const DESIGN_T = {
  da: ["Design", "Standard", "Fremtid", "Realistisk", "Natur", "bruger", "producerer"],
  en: ["Design", "Standard", "Future", "Realistic", "Nature", "using", "producing"], pl: ["Wygląd", "Standardowy", "Przyszłość", "Realistyczny", "Natura", "zużycie", "produkcja"],
  de: ["Design", "Standard", "Zukunft", "Realistisch", "Natur", "verbraucht", "erzeugt"],
  fr: ["Design", "Standard", "Futur", "Réaliste", "Nature", "consomme", "produit"],
  nl: ["Ontwerp", "Standaard", "Toekomst", "Realistisch", "Natuur", "verbruikt", "produceert"],
  sv: ["Design", "Standard", "Framtid", "Realistisk", "Natur", "använder", "producerar"],
  nb: ["Design", "Standard", "Fremtid", "Realistisk", "Natur", "bruker", "produserer"],
  it: ["Design", "Standard", "Futuro", "Realistico", "Natura", "consumo", "produce"],
};
const IT_SCENE_CAPTIONS = { idle: "a riposo", buy: "Prelievo", sell: "Immissione",
  charging: "In carica", discharging: "In scarica", plugged: "Collegata", notPlugged: "Non collegata" };
const SCENES_URL = new URL("static/scenes.js?v=8", import.meta.url);
const SCENE_ART = new URL("art/scenes/", SCENES_URL).href.slice(0, -1);
let scenesLoading;

function loadScenes() {
  if (!scenesLoading) scenesLoading = new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = SCENES_URL.href;
    script.onload = () => resolve(window.EPScenes);
    script.onerror = () => resolve(null);
    document.head.append(script);
  });
  return scenesLoading;
}

const COL = { discharge: "#a78bfa", charge: "#f5b544", grid: "#6ea8fe", hold: "#7c6cff", export: "#34d399" };
const DICON = { discharge: "down", charge: "up", grid: "bolt", hold: "pause", export: "down" };

const language = (h) => {
  const c = String(h?.locale?.language || h?.language || "en").slice(0, 2).toLowerCase();
  return c === "no" || c === "nn" ? "nb" : c;
};
const lang = (h) => TX[language(h)] ? language(h) : "en";
const ic = (n, size = 16) => `<svg class="ic" style="width:${size}px;height:${size}px" viewBox="0 0 24 24">${P[n]}</svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* ---------- energy flow: every real path (sun→battery, grid→battery, battery→car …), shared by panel and card ---------- */
// below this the inverter is only trimming (zero export, a battery topping up the gap): shown as idle, not as selling
const NOISE_W = 100;
const BATT_NOISE_W = 30;  // an off-grid house at night may take 70 W from the battery: that is discharging
const quiet = (w, n = NOISE_W) => (w == null || Math.abs(w) < n ? 0 : w);
function flowPaths(f) {
  // Who feeds whom (W): the sun first to the house, then the car, the battery, the grid; the battery to the house and
  // the car; the grid covers the rest.
  const src = { pv: Math.max(0, f.pv || 0), batt: Math.max(0, -quiet(f.battery ?? f.batt, BATT_NOISE_W)), grid: Math.max(0, quiet(f.grid, f.gn ?? NOISE_W)) };
  const need = { house: Math.max(0, f.house || 0), ev: Math.max(0, f.ev || 0), batt: Math.max(0, quiet(f.battery ?? f.batt, BATT_NOISE_W)), grid: Math.max(0, -quiet(f.grid, f.gn ?? NOISE_W)) };
  const out = {};
  // The sun straight into the battery (#95: an Anker Solarbank holding stores its sun while the grid covers the
  // house): a battery charging by about what the sun gives, with the grid buying, is fed by the sun - not the grid.
  if (need.batt > 0 && src.pv > 0 && src.grid > 0 && Math.abs(need.batt - src.pv) <= Math.max(30, 0.25 * src.pv)) {
    const w = Math.min(src.pv, need.batt);
    if (w > 1) { out["pv>batt"] = w; src.pv -= w; need.batt -= w; }
  }
  for (const s of ["pv", "batt", "grid"]) {
    for (const d of ["house", "ev", "batt", "grid"]) {
      if (s === d || (s === "grid" && d === "grid")) continue;
      const w = Math.min(src[s], need[d]);
      if (w > 1) { out[`${s}>${d}`] = w; src[s] -= w; need[d] -= w; }
    }
  }
  return out;
}
const FLOW_GEOM = {
  "pv>house": "M180 74 L180 116", "pv>batt": "M156 58 Q86 70 64 122", "pv>grid": "M204 58 Q274 70 296 122", "pv>ev": "M204 66 Q262 150 204 236",
  "batt>house": "M74 150 L146 150", "batt>ev": "M62 178 Q76 254 154 260", "batt>grid": "M66 172 Q180 236 294 172",
  "grid>house": "M286 150 L214 150", "grid>ev": "M298 178 Q284 254 206 260", "grid>batt": "M294 128 Q180 70 66 128",
};
const FLOW_COLOR = { pv: "var(--sun)", batt: "var(--batt)", grid: "var(--grid)", house: "var(--house)" };
function flowBeams(f, filterId) {
  const paths = flowPaths(f), out = [];
  for (const [key, w] of Object.entries(paths)) {
    const [s] = key.split(">");
    const d = FLOW_GEOM[key];
    if (!d) continue;
    const width = (1.6 + Math.min(3.2, w / 1200)).toFixed(1), dur = Math.max(0.7, Math.min(3.4, 2800 / w)).toFixed(2);
    out.push(`<path class="lane" d="${d}" style="stroke:${FLOW_COLOR[s]}"/>
      <path class="beam" d="${d}" style="stroke:${FLOW_COLOR[s]};stroke-width:${width};--d:${dur}s" filter="url(#${filterId})"/>`);
  }
  return out.join("");
}

/* ---------- the card's energy picture dressed like the app: time of day, real weather, the season and the day's holiday (by country) ----------
   The card stays the same: a soft tint behind it, a few particles, and for a holiday a ring of lights around the house.
   ?hol=jul&season=winter&wx=snowy&t=night previews another day. */
const C_SCENE_ICONS = {
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
  cloudsun: '<path d="M12 4v1.5M6.3 6.3l1 1M4 12h1.5M17.7 6.3l-1 1"/><path d="M8 12a4 4 0 0 1 7.6-1.8"/><path d="M9 20h8.5a3.5 3.5 0 0 0 0-7h-.6A5 5 0 0 0 7 14.5 3 3 0 0 0 9 20z"/>',
  cloud: '<path d="M7 18h10.5a3.5 3.5 0 0 0 0-7h-.6A5 5 0 0 0 7 12.5 3 3 0 0 0 7 18z"/>',
  rain: '<path d="M7 15h10.5a3.5 3.5 0 0 0 0-7h-.6A5 5 0 0 0 7 9.5 3 3 0 0 0 7 15z"/><path d="M9 18l-1 3M13 18l-1 3M17 18l-1 3"/>',
  snow: '<path d="M7 14h10.5a3.5 3.5 0 0 0 0-7h-.6A5 5 0 0 0 7 8.5 3 3 0 0 0 7 14z"/><path d="M9 18h.01M13 18h.01M17 18h.01M11 21h.01M15 21h.01"/>',
  storm: '<path d="M7 14h10.5a3.5 3.5 0 0 0 0-7h-.6A5 5 0 0 0 7 8.5 3 3 0 0 0 7 14z"/><path d="M13 14l-2 4h3l-2 4"/>',
};
function cardSceneInfo(hass, cfg) {
  const s = hass?.states["sensor.energipilot"]?.attributes?.scene;
  if (!s || cfg?.scene === false) return null;
  return { ...s, time: s.time || "day", dark: !!hass.themes?.darkMode };
}
const C_SCENE_HOL = { jul: ["#ff4d5e", "#ffd34d", "#3ddc84", "#4dc3ff"], paaske: ["#ffb3cf", "#ffe680", "#a8e6a1", "#9fd0ff"], halloween: ["#ff8a2a", "#9b5de5"],
  national: ["#c8102e", "#ffffff"], midsummer: ["#ffb02e", "#ff7a2a"], nytaar: ["#ff5d8f", "#ffd84d", "#5dd6ff"], carnival: ["#ff5d8f", "#ffd84d", "#5dd6ff", "#3ddc84", "#a78bfa"],
  thanksgiving: ["#e8892c", "#c4542a", "#f0b04a"], lunar: ["#e0262a", "#ffd34d"], diwali: ["#ffb02e", "#ff7a2a", "#ffe08a"], eid: ["#1f9e5a", "#ffd34d"], bonfire: ["#ff7a2a", "#ffd84d"] };
const C_RINGED = new Set(["jul", "paaske", "halloween", "national", "thanksgiving", "lunar", "diwali", "eid"]);
function cardSunIcon(sc) {
  const c = sc?.condition || "";
  if (!sc) return null;
  if (/lightning/.test(c)) return "storm";
  if (/snow/.test(c)) return "snow";
  if (/rain|pouring|hail/.test(c)) return "rain";
  if (sc.time === "night") return "moon";
  if (c === "cloudy" || c === "fog") return "cloud";
  if (c === "partlycloudy" || (sc.cloud ?? 0) > 40) return "cloudsun";
  return null;  // the plain sun
}
function cardHouseRing(sc) {
  const h = sc?.holiday;
  if (!h) return "";
  const cols = h.colours || C_SCENE_HOL[h.key] || [], light = !sc.dark;
  let s = "";
  if (["midsummer", "bonfire", "halloween", "paaske", "diwali"].includes(h.key)) s += `<circle r="44" fill="none" stroke="${cols[0]}" stroke-width="7" opacity="${h.key === "paaske" ? .22 : .3}" filter="url(#sc-blur4)" class="sc-breathe"/>`;
  if (!C_RINGED.has(h.key)) return s;
  const n = 18;
  for (let k = 0; k < n; k++) {
    const a = k / n * Math.PI * 2, x = (Math.cos(a) * 41).toFixed(1), y = (Math.sin(a) * 41).toFixed(1), c = cols[k % cols.length];
    const edge = light && /^#f{3,6}$/i.test(c) ? ` stroke="#c9ced8" stroke-width=".6"` : "";
    s += `<circle cx="${x}" cy="${y}" r="5.5" fill="${c}" opacity=".3" filter="url(#sc-blur2)"/><circle cx="${x}" cy="${y}" r="2.2" fill="${c}"${edge} class="sc-twinkle" style="animation-delay:${(k * .23).toFixed(2)}s"/>`;
  }
  return s;
}
function cardSceneSvg(sc) {
  if (!sc) return "";
  const { time, dark } = sc, night = time === "night", dusk = time === "dusk", cond = sc.condition || "";
  const W = 400, H = 360, rnd = (k) => { const h = Math.sin(k * 127.1 + 311.7) * 43758.5453; return h - Math.floor(h); };
  const tint = { winter: "#cfe0ff", spring: "#d6f2c8", summer: "#ffecc0", autumn: "#ffd8b0" }[sc.season] || "#e6ecf5";
  const top = night ? (dark ? "#2a3a78" : "#8f9fe0") : dusk ? "#ffb98a" : tint;
  let s = `<defs><radialGradient id="sc-sky" cx=".5" cy="0" r="1.05"><stop offset="0" stop-color="${top}" stop-opacity="${dark ? (night ? .55 : .28) : (night ? .38 : .7)}"/><stop offset="1" stop-color="${top}" stop-opacity="0"/></radialGradient>
    <filter id="sc-blur2" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="2"/></filter>
    <filter id="sc-blur4" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter></defs>
    <rect width="${W}" height="${H}" fill="url(#sc-sky)"/>`;
  if (night) s += Array.from({ length: 20 }, (_, k) => `<circle class="sc-twinkle" cx="${(rnd(k) * W).toFixed(0)}" cy="${(rnd(k + 40) * 150 + 6).toFixed(0)}" r="${rnd(k + 9) > .8 ? 1.3 : .8}" fill="${dark ? "#fff" : "#5a68b8"}" opacity="${dark ? .7 : .45}" style="animation-delay:${(k * .37).toFixed(2)}s"/>`).join("");
  // one kind of particles at a time: the holiday's, else the real weather's, else the season's
  const h = sc.holiday?.key, cols = sc.holiday?.colours || [];
  let parts = "", fx = "";
  if (h === "nytaar" || h === "bonfire" && (night || dusk)) {
    parts = [[80, 52], [320, 44], [200, 26]].map(([x, y], i) => `<g class="sc-burst" style="animation-delay:${i * .9}s;transform-origin:${x}px ${y}px">${Array.from({ length: 12 }, (_, k) => { const a = k / 12 * Math.PI * 2; return `<line x1="${x + Math.cos(a) * 5}" y1="${y + Math.sin(a) * 5}" x2="${x + Math.cos(a) * 19}" y2="${y + Math.sin(a) * 19}" stroke="${(cols.length ? cols : C_SCENE_HOL.nytaar)[i % 3]}" stroke-width="1.8" stroke-linecap="round"/>`; }).join("")}</g>`).join("");
  } else if (h === "carnival") {
    parts = Array.from({ length: 26 }, (_, k) => `<rect class="sc-fall" x="${(rnd(k) * W).toFixed(0)}" y="${(rnd(k + 7) * H - H).toFixed(0)}" width="5" height="2.6" rx="1" fill="${cols[k % cols.length]}" opacity=".6" style="animation-delay:-${(rnd(k + 3) * 14).toFixed(1)}s;animation-duration:${(10 + rnd(k) * 6).toFixed(1)}s;--r:${(rnd(k + 5) * 360).toFixed(0)}deg"/>`).join("");
  } else if (h === "midsummer" || h === "bonfire") {
    parts = Array.from({ length: 18 }, (_, k) => `<circle class="sc-rise" cx="${(200 + (rnd(k) - .5) * 220).toFixed(0)}" cy="${H + 10}" r="${(1 + rnd(k + 4) * 1.6).toFixed(1)}" fill="${["#ffb02e", "#ff7a2a", "#fff0a0"][k % 3]}" opacity=".7" style="animation-delay:-${(rnd(k + 2) * 9).toFixed(1)}s;animation-duration:${(7 + rnd(k) * 4).toFixed(1)}s"/>`).join("");
  } else if (h === "lunar" || h === "diwali" || h === "eid") {
    parts = Array.from({ length: 14 }, (_, k) => `<circle class="sc-twinkle" cx="${(rnd(k) * W).toFixed(0)}" cy="${(rnd(k + 8) * H).toFixed(0)}" r="1.6" fill="${cols[k % cols.length]}" style="animation-delay:${(k * .4).toFixed(1)}s"/>`).join("");
  } else if (/rain|pouring|lightning-rainy|hail/.test(cond)) {
    fx = weatherFx("rain", dark ? "#e6f0ff" : "#4f7fc4", cond === "pouring" || /lightning/.test(cond), dark ? "#cfe2ff" : "#7fa3d6");
  } else if (/snow/.test(cond)) {
    fx = weatherFx("snow", dark ? "#ffffff" : "#8fb0dc", false);
  } else if (cond === "fog") {
    parts = [0, 1, 2].map((k) => `<ellipse class="sc-drift" cx="${120 + k * 90}" cy="${120 + k * 70}" rx="190" ry="26" fill="${dark ? "#c9d3e6" : "#ffffff"}" opacity="${dark ? .08 : .5}" filter="url(#sc-blur4)" style="animation-delay:-${k * 9}s"/>`).join("");
  } else if (sc.season === "spring") {
    parts = Array.from({ length: 8 }, (_, k) => `<ellipse class="sc-fall" cx="${(rnd(k) * W).toFixed(0)}" cy="${(rnd(k + 9) * H - H).toFixed(0)}" rx="4" ry="2.3" fill="${["#ffc4d6", "#ffffff", "#ffd9e4"][k % 3]}" stroke="#f3a9c0" stroke-width=".6" opacity=".85" style="animation-delay:-${(rnd(k + 2) * 20).toFixed(1)}s;animation-duration:${(16 + rnd(k) * 8).toFixed(1)}s;--r:${(rnd(k + 5) * 360).toFixed(0)}deg"/>`).join("");
  } else if (sc.season === "summer") {
    const c = night || dusk ? "#d9ff7a" : "#ffd36b";
    parts = Array.from({ length: 9 }, (_, k) => `<g class="sc-float" style="animation-delay:-${(rnd(k) * 12).toFixed(1)}s"><circle cx="${(rnd(k) * W).toFixed(0)}" cy="${(rnd(k + 9) * H).toFixed(0)}" r="1.8" fill="${c}" class="sc-twinkle" style="animation-delay:${(k * .5).toFixed(1)}s"/></g>`).join("");
  } else if (sc.season === "autumn") {
    parts = Array.from({ length: 8 }, (_, k) => `<path class="sc-fall" transform="translate(${(rnd(k) * W).toFixed(0)} ${(rnd(k + 9) * H - H).toFixed(0)})" d="M0 -5 q4 2.5 0 10 q-4 -7.5 0 -10z" fill="${["#e8892c", "#c4542a", "#f0b04a"][k % 3]}" opacity=".75" style="animation-delay:-${(rnd(k + 2) * 18).toFixed(1)}s;animation-duration:${(14 + rnd(k) * 6).toFixed(1)}s;--r:${(rnd(k + 5) * 360).toFixed(0)}deg"/>`).join("");
  } else if (sc.season === "winter" && sc.outdoor != null && sc.outdoor <= 0) {
    parts = [[118, 120], [282, 112], [42, 190], [356, 196], [118, 262], [282, 270], [200, 64]].map(([x, y], k) => `<g transform="translate(${x} ${y})" class="sc-twinkle" style="animation-delay:${k * .6}s"><path d="M0 -4 V4 M-4 0 H4 M-2.6 -2.6 L2.6 2.6 M-2.6 2.6 L2.6 -2.6" stroke="${dark ? "#dfe9ff" : "#8fb6e6"}" stroke-width="1" stroke-linecap="round"/></g>`).join("");
  }
  s += parts;
  if (/lightning/.test(cond)) s += `<rect width="${W}" height="${H}" fill="#fff" class="sc-flash"/>`;
  return `<svg class="scene" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${s}</svg>${fx}`;
}

function weatherFx(kind, col, heavy, tail) {
  return `<ep-weather class="scfx" kind="${heavy && kind === "rain" ? "storm" : kind}" col="${col}"${tail ? ` tail="${tail}"` : ""}></ep-weather>`;
}

// Rain and snow over the scene, drawn exactly like Dash Pilot's: one small canvas, about 30 frames a second, only while
// it can be seen, standing still while the page is scrolled. The drops (and flakes) live on between redraws of the page.
if (typeof customElements !== "undefined" && typeof window !== "undefined" && !customElements.get("ep-weather")) {
  const S = window.__epWx = window.__epWx || { busy: 0, parts: {} };
  const busy = () => { S.busy = Date.now() + 350; };
  for (const ev of ["scroll", "wheel", "touchmove"]) window.addEventListener(ev, busy, { passive: true, capture: true });
  customElements.define("ep-weather", class extends HTMLElement {
    connectedCallback() {
      if (!this.cv) { this.cv = document.createElement("canvas"); this.cv.style.cssText = "position:absolute;inset:0;width:100%;height:100%;display:block"; this.appendChild(this.cv); this.ctx = this.cv.getContext("2d"); }
      this.kind = this.getAttribute("kind") || "rain"; this.col = this.getAttribute("col") || "#e6f0ff"; this.tail = this.getAttribute("tail") || this.col;
      this.still = matchMedia("(prefers-reduced-motion: reduce)").matches;
      this.io = new IntersectionObserver((e) => { this.seen = e[0]?.isIntersecting; this.go(); }); this.io.observe(this);
      this.vis = () => this.go(); document.addEventListener("visibilitychange", this.vis);
      if (this.kind === "snow" && !this.sprites) this.sprites = [3, 5, 8].map((r) => { const c = document.createElement("canvas"); c.width = c.height = r * 4; const x = c.getContext("2d"), g = x.createRadialGradient(r * 2, r * 2, 0, r * 2, r * 2, r * 2);
        g.addColorStop(0, this.col); g.addColorStop(.45, this.col + "8c"); g.addColorStop(1, this.col + "00"); x.fillStyle = g; x.fillRect(0, 0, r * 4, r * 4); return c; });
    }
    disconnectedCallback() { this.on = false; this.io?.disconnect(); document.removeEventListener("visibilitychange", this.vis); }
    go() { if (this.on || !this.seen || document.hidden || !this.isConnected) return; this.on = true; this.last = 0; requestAnimationFrame((t) => this.frame(t)); }
    size() {
      const d = Math.min(2, devicePixelRatio || 1), w = Math.round(this.cv.clientWidth * d), h = Math.round(this.cv.clientHeight * d);
      if (!w || !h) return false;
      if (w !== this.cv.width || h !== this.cv.height) { this.cv.width = w; this.cv.height = h; this.d = d; }
      const key = `${this.kind}|${w}x${h}`;
      if (!S.parts[key]) S.parts[key] = this.seed(w, h, d);
      this.parts = S.parts[key];
      return true;
    }
    seed(W, H, d) {
      const heavy = this.kind === "storm", snow = this.kind === "snow";
      const depths = snow ? [[.45, 40, 18], [.7, 70, 12], [1, 110, 6]] : [[.4, 430, heavy ? 56 : 38], [.7, 620, heavy ? 36 : 24], [1, 860, heavy ? 18 : 10]];
      const per = (W / d) * (H / d) / 120000;
      return depths.flatMap(([z, v, n]) => Array.from({ length: Math.round(n * per) + 2 }, () => ({ z, v: v * (.8 + Math.random() * .4) * d, x: Math.random() * W, y: Math.random() * H,
        l: (snow ? 0 : (6 + z * 30) * (.7 + Math.random() * .6)) * d, a: (.35 + Math.random() * .5) * (.45 + z * .55), p: Math.random() * 6.28 })));
    }
    frame(t) {
      if (!this.isConnected || !this.seen || document.hidden) { this.on = false; return; }
      requestAnimationFrame((n) => this.frame(n));
      if (this.last && t - this.last < 32) return;
      const dt = Math.min(.05, (t - (this.last || t)) / 1000); this.last = t;
      if (S.busy > Date.now() || !this.size()) return;  // scrolling: the weather stands still
      const c = this.ctx, W = this.cv.width, H = this.cv.height, wind = .16, snow = this.kind === "snow";
      c.clearRect(0, 0, W, H);
      for (const p of this.parts) {
        if (!this.still) { p.y += p.v * dt; p.x -= snow ? Math.sin(t / 1400 + p.p) * 12 * this.d * dt : p.v * wind * dt; }
        if (p.y - p.l > H) { p.y = -p.l - Math.random() * 40; p.x = Math.random() * W * 1.2; }
        if (p.x < -40) p.x += W + 80;
        const fade = Math.max(0, 1 - Math.max(0, p.y / H - .35) / .6);  // as Dash Pilot: soft, gone towards the bottom
        if (fade <= 0) continue;
        if (snow) { const sp = this.sprites[p.z < .5 ? 0 : p.z < .8 ? 1 : 2]; c.globalAlpha = p.a * fade; c.drawImage(sp, p.x, p.y, sp.width * this.d / 2, sp.height * this.d / 2); continue; }
        const tx = p.x + p.l * wind, ty = p.y - p.l, w = (.5 + p.z * .6) * this.d;
        c.lineWidth = w; c.lineCap = "round";
        c.globalAlpha = p.a * fade * .28; c.strokeStyle = this.tail; c.beginPath(); c.moveTo(tx, ty); c.lineTo(p.x + p.l * wind * .35, p.y - p.l * .35); c.stroke();
        c.globalAlpha = p.a * fade * .62; c.strokeStyle = this.col; c.beginPath(); c.moveTo(p.x + p.l * wind * .35, p.y - p.l * .35); c.lineTo(p.x, p.y); c.stroke();
      }
      c.globalAlpha = 1;
    }
  });
}


// The car view: where its power comes from now, its level, the planned hours and this charge.
const CAR_T = {
  da: { from: "Strømmen til bilen", sun: "Sol", batt: "Husbatteri", grid: "Net", done: "Færdig ca. kl. {t}", ready: "klar kl. {t}", hours: "Planlagte ladetimer", none: "ingen planlagt", h: "t", sess: "Denne opladning", kwh: "Ladet", cost: "Pris", sunp: "Fra sol", now: "nu" },
  en: { from: "Power to the car", sun: "Sun", batt: "Home battery", grid: "Grid", done: "Done about {t}", ready: "ready at {t}", hours: "Planned charging hours", none: "none planned", h: "h", sess: "This charge", kwh: "Charged", cost: "Cost", sunp: "From sun", now: "now" }, pl: { from: "Moc ładowania auta", sun: "Słońce", batt: "Domowy magazyn energii", grid: "Sieć", done: "Gotowe około {t}", ready: "gotowe o {t}", hours: "Planowane godziny ładowania", none: "nic nie zaplanowano", h: "h", sess: "To ładowanie", kwh: "Naładowany", cost: "Koszt", sunp: "Z fotowoltaiki", now: "teraz" },
  de: { from: "Strom zum Auto", sun: "Sonne", batt: "Hausbatterie", grid: "Netz", done: "Fertig ca. {t} Uhr", ready: "fertig um {t}", hours: "Geplante Ladestunden", none: "keine geplant", h: "Std", sess: "Dieser Ladevorgang", kwh: "Geladen", cost: "Kosten", sunp: "Von der Sonne", now: "jetzt" },
  fr: { from: "L'énergie vers la voiture", sun: "Soleil", batt: "Batterie maison", grid: "Réseau", done: "Terminé vers {t}", ready: "prête à {t}", hours: "Heures de charge prévues", none: "aucune prévue", h: "h", sess: "Cette charge", kwh: "Chargé", cost: "Coût", sunp: "Du soleil", now: "maint." },
  nl: { from: "Stroom naar de auto", sun: "Zon", batt: "Thuisbatterij", grid: "Net", done: "Klaar rond {t}", ready: "klaar om {t}", hours: "Geplande laaduren", none: "geen gepland", h: "u", sess: "Deze laadbeurt", kwh: "Geladen", cost: "Kosten", sunp: "Van de zon", now: "nu" },
  sv: { from: "Strömmen till bilen", sun: "Sol", batt: "Husbatteri", grid: "Nät", done: "Klar ca kl. {t}", ready: "klar kl. {t}", hours: "Planerade laddtimmar", none: "inga planerade", h: "h", sess: "Den här laddningen", kwh: "Laddat", cost: "Kostnad", sunp: "Från sol", now: "nu" },
  nb: { from: "Strømmen til bilen", sun: "Sol", batt: "Husbatteri", grid: "Nett", done: "Ferdig ca. kl. {t}", ready: "klar kl. {t}", hours: "Planlagte ladetimer", none: "ingen planlagt", h: "t", sess: "Denne ladingen", kwh: "Ladet", cost: "Kostnad", sunp: "Fra sol", now: "nå" },
};
// An hour's price as bars: one per quarter (or half hour) when the price comes like that, else one for the hour.
function qBars(h, x, w, y0, hOf, attrs, gap = 1) {
  const q = h.q && h.q.length > 1 ? h.q : [h.price], sw = w / q.length;
  return q.map((p, k) => { const bh = Math.max(0, hOf(p)), a = typeof attrs === "function" ? attrs(p) : attrs;
    return `<rect x="${(x + k * sw + (k ? gap / 2 : 0)).toFixed(1)}" y="${(y0 - bh).toFixed(1)}" width="${Math.max(1, sw - (q.length > 1 ? gap : 0)).toFixed(1)}" height="${bh.toFixed(1)}" ${a}/>`; }).join("");
}
/* The Home Assistant app for Mac crashes on Apple's time picker (UIPickerView isn't supported there): in that app only,
   time fields become plain text "HH:MM" - "730" or "7.30" is made 07:30 before anything reads it, nonsense is put back.
   Browsers (Safari and Chrome on a Mac too), the iPhone/iPad and Android apps keep the normal time picker. */
const MAC_APP = /io\.robbie\.HomeAssistant[^)]*mac ?os/i.test(navigator.userAgent);
function hhmm(v) {
  const m = String(v || "").trim().match(/^(\d{1,2})(?:[:.,\s]?(\d{2}))?$/);
  if (!m) return null;
  const h = +m[1], mi = +(m[2] || 0);
  return h < 24 && mi < 60 ? `${String(h).padStart(2, "0")}:${String(mi).padStart(2, "0")}` : null;
}
function macTimes(root) {
  const fix = (el) => { el.type = "text"; el.classList.add("mactime"); el.inputMode = "numeric"; el.placeholder = "HH:MM"; el.maxLength = 5; el.autocomplete = "off"; };
  const all = () => root.querySelectorAll('input[type="time"]').forEach(fix);
  all();
  new MutationObserver(all).observe(root, { childList: true, subtree: true });
  root.addEventListener("change", (e) => {
    const el = e.target;
    if (!el || !el.classList || !el.classList.contains("mactime")) return;
    if (!el.value.trim()) { el.value = ""; return; }  // emptied on purpose: kept empty
    const v = hhmm(el.value);
    if (v) el.value = v;
    else { el.value = el.defaultValue; e.stopImmediatePropagation(); }
  }, true);
}

// A plug sensor read as the app reads it (chargers.plug_value + is_plugged): the word anywhere in the state, so a
// Zappi's "EV Connected" is plugged (#425); a cable lock is "off" when locked, i.e. a car in.
const UNPLUGGED = new Set(["off", "false", "available", "disconnected", "unplugged", "fault_unplugged", "not_connected", "no_car",
  "idle", "unavailable", "unknown", "none", "", "ready", "locked"]);
function isPlugged(st) {
  let v = String(st?.state ?? "").toLowerCase();
  if (st?.attributes?.device_class === "lock" && (v === "on" || v === "off")) v = v === "off" ? "on" : "off";
  const s = v.trim().replace(/ /g, "_");
  if (UNPLUGGED.has(s) || s.includes("unplug") || s.includes("disconnect") || s.includes("not_connected") || s.includes("not_plug") || s.startsWith("no_")) return false;
  if (s === "free" || s.endsWith("_free") || s.includes("_free_") || s.startsWith("free_")) return false;
  return ["on", "true", "1"].includes(s) || ["plug", "connect", "charg", "wait", "paus", "suspend", "prepar", "finish", "complete", "occupied", "ready", "car"].some((w) => s.includes(w));
}

class EnergipilotCard extends HTMLElement {
  connectedCallback() {
    this._sceneSize ||= new ResizeObserver(() => this._updateScene());
    this._sceneSize.observe(this);
  }

  disconnectedCallback() {
    this._sceneSize?.disconnect();
  }


  setConfig(config) {
    this._config = { view: "overview", ...config };
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._uid ||= Math.random().toString(36).slice(2, 7);
    this._key = this._shape = this._sceneSig = undefined;
    this._sceneFailed = false;
    if (this._hass) this.hass = this._hass;
  }
  static getConfigElement() { return document.createElement("energipilot-card-editor"); }
  static getStubConfig() { return { view: "flow" }; }
  getCardSize() { return { flow: 5, plan: 4, car: 7, battery: 4, savings: 3, status: 3, bill: 5, overview: 11 }[this._config.view] || 5; }
  getGridOptions() { return { columns: 12, min_columns: 6, rows: "auto" }; }  // as tall as what it shows

  set hass(hass) {
    this._hass = hass;
    const ep = hass.states[SENSOR];
    if (this._design()) {
      if (window.EPScenes) {
        const aw = this._ownId("away", "switch"), ad = this._ownId("away_until", "date");
        const shape = JSON.stringify([!!ep, this._config.view === "overview" ? ep?.last_updated : null, language(hass), aw && hass.states[aw]?.state, ad && hass.states[ad]?.state]);
        if (shape !== this._shape) {
          this._shape = shape;
          this._render();
        } else {
          this._patch();
          this._updateScene();
        }
        return;
      }
      if (!this._waitingForScenes) {
        this._waitingForScenes = true;
        loadScenes().then((scenes) => {
          if (scenes && this._design()) {
            this._shape = undefined;
            this.hass = this._hass;
          }
        });
      }
    }
    const roles = ep?.attributes?.roles || {};
    const live = Object.values(roles).filter(Boolean).map((e) => hass.states[e]?.state).join("|") + "|" + (this._savedId("today") ? hass.states[this._savedId("today")]?.state : "");
    const key = (ep?.last_updated || "") + live + hass.themes?.darkMode + this._awaySig();
    if (key === this._key) return;
    const shape = (ep?.last_updated || "") + this._sig();
    this._key = key;
    if (shape !== this._shape || !this.shadowRoot.innerHTML || this._config.view === "car") { this._shape = shape; this._render(); } else this._patch();
  }

  _design() {
    const {view, design} = this._config;
    return !this._sceneFailed && (view === "flow" || view === "overview") && DESIGN_KEYS.slice(1).includes(design) ? design : null;
  }

  _sceneContext(f = null) {
    const states = this._hass.states, attrs = states[SENSOR].attributes, scene = attrs.scene || {};
    const sun = states["sun.sun"], weatherId = scene.weather_entity || attrs.weather_entity || attrs.roles?.weather_entity || attrs.roles?.weather;
    const weather = typeof weatherId === "string" && weatherId.startsWith("weather.") ? states[weatherId] : null;
    const elevation = scene.elevation ?? sun?.attributes?.elevation;
    const azimuth = scene.azimuth ?? sun?.attributes?.azimuth;
    const time = scene.time || (elevation != null
      ? elevation > 6 ? "day" : elevation > -6 ? "dusk" : "night"
      : sun?.state === "below_horizon" ? "night" : sun?.state === "above_horizon" ? "day" : undefined);
    const lang = language(this._hass);
    const [,,,,, uses, produces] = DESIGN_T[lang] || DESIGN_T.en;
    return { sceneWidth: this.shadowRoot.querySelector(".flow.design")?.clientWidth || 0,
      lang, T: lang === "it" ? IT_SCENE_CAPTIONS : this.t, verbs: {uses, produces}, sceneArt: SCENE_ART,
      scene: {time, elevation, azimuth, condition: scene.condition || weather?.state, cloud: scene.cloud ?? weather?.attributes?.cloud_coverage},
      // the extra load (a heat pump, #341) as a chip by the home while it runs - the designs have no circle for it
      things: [...(f?.extra?.power > 100 ? [{ id: "extra_load", status: "running", name: (XL_T[lang] || XL_T.en)[f.extra.heat ? 0 : 1] }] : []),
        ...(attrs.engine?.things || attrs.things || [])], num: (v, d) => this._n(v, d),
      gridW: (f) => quiet(f.grid, f.gn), quiet, NOISE_W, BATT_NOISE_W, flowPaths,
      watchedOne: (f) => f.watched, sunCap: (f) => this._sunCap(f), price: () => this._scenePrice(), peak: () => this._scenePeak(),
      carIdle: (f) => this._carIdle(f) };  // the waiting car's level in the designs too (#427)
  }

  _updateScene() {
    const host = this.shadowRoot?.querySelector(".flow.design");
    if (!host) return;
    try {
      const scenes = window.EPScenes, f = this._flow(), ctx = this._sceneContext(f), design = this._design();
      const sig = scenes.sig(f, design, ctx);
      if (sig !== this._sceneSig || !host.firstElementChild) {
        host.innerHTML = scenes.render(f, design, ctx);
        this._sceneSig = sig;
        const art = host.querySelector("img");
        art.addEventListener("error", () => {
          if (art.isConnected) this._fallbackScene();
        }, {once: true});
      }
      scenes.update(host, f, ctx);
    } catch {
      this._fallbackScene();
    }
  }

  _fallbackScene() {
    this._sceneFailed = true;
    this._shape = this._key = undefined;
    this.hass = this._hass;
  }

  get t() { return TX[lang(this._hass)]; }
  _n(v, d = 1) { return v == null || isNaN(v) ? "–" : Number(v).toFixed(d).replace(".", lang(this._hass) === "en" ? "." : ","); }
  _num(e) { const s = e && this._hass.states[e]; const v = s ? parseFloat(s.state) : NaN; return isNaN(v) ? null : v; }
  _w(e) {
    if (Array.isArray(e)) { const all = e.map((x) => this._w(x)).filter((x) => x != null); return all.length ? all.reduce((a, b) => a + b, 0) : null; }  // several solar arrays
    const v = this._num(e); if (v == null) return null; return String(this._hass.states[e].attributes.unit_of_measurement || "W").toLowerCase() === "kw" ? v * 1000 : v;
  }
  _split(w) { if (w == null) return ["–", ""]; const a = Math.abs(w); return a >= 1000 ? [this._n(a / 1000, a >= 10000 ? 0 : 1), "kW"] : [String(Math.round(a)), "W"]; }

  _flow() {
    const r = this._hass.states[SENSOR]?.attributes?.roles || {};
    const sign = this._hass.states[SENSOR]?.attributes?.battery_sign || 1;  // Fox ESS and others count discharging as positive
    const rawBatt = this._w(r.battery_power);
    const sun = this._w(r.pv_power), other = r.other_power ? this._w(r.other_power) : null;  // other power (wind …): with the sun
    const pv = other == null ? sun : (sun || 0) + Math.max(0, other);
    let house = this._w(r.house_power); const batt = rawBatt == null ? null : rawBatt * sign, soc = this._num(r.battery_soc);
    const gsign = this._hass.states[SENSOR]?.attributes?.grid_sign || 1;  // SolaX/Solis PCC count buying as minus
    let grid = this._w(r.grid_power); if (grid != null) grid *= gsign; const ev = this._w(r.ev_power);
    const plug = r.ev_plug ? isPlugged(this._hass.states[r.ev_plug]) : null;  // the app's own reading (#425: Zappi "EV Connected")
    // the car in the house's own sensor (#224, a Clever charger): shown on its own, as the app does
    if (house != null && ev && this._hass.states[SENSOR]?.attributes?.ev_in_house) house = Math.max(0, house - ev);
    if (grid == null && pv != null && house != null) grid = house + (ev || 0) + (batt || 0) - pv;
    // "Hide small grid flows" as set in the app (30 W unless chosen; 0 = off: the smallest flow shows)
    const gnSet = this._hass.states[SENSOR]?.attributes?.grid_noise, gn = gnSet == null || gnSet === "" ? 30 : Math.max(0.5, Number(gnSet));
    // batteries another system runs (#119): their own circle, read live from their sensors
    const ws = (this._hass.states[SENSOR]?.attributes?.watched || []).map((w) => ({ name: w.name || "", soc: w.soc ? this._num(w.soc) : null,
      power: w.power ? ((x) => x == null ? null : x * (w.sign === -1 ? -1 : 1))(this._w(w.power)) : null })).filter((w) => w.soc != null || w.power != null);
    const watched = ws.length ? { name: ws.map((w) => w.name).filter(Boolean).join(", "), power: ws.reduce((a, w) => a + (w.power || 0), 0),
      soc: ws.some((w) => w.soc != null) ? ws.filter((w) => w.soc != null).reduce((a, w) => a + w.soc, 0) / ws.filter((w) => w.soc != null).length : null } : null;
    // no house sensor (Energy Pilot works it out): from the balance, as the app does - a watched battery's charging
    // is its own, not the house's (#119)
    if (house == null && grid != null && (pv != null || batt != null)) house = Math.max(0, grid + (pv || 0) - (batt || 0) - (ev || 0) - (watched?.power || 0));
    // the extra load's own meter (a heat pump, #341): part of the house, its own circle
    const xe = r.extra_load_power || this._hass.states[SENSOR]?.attributes?.extra_power;  // (its meter in the forecast field, #341)
    const xw = xe ? this._w(xe) : null;
    const extra = xw == null ? null : { power: Math.max(0, xw), heat: !!this._hass.states[SENSOR]?.attributes?.extra_heat };
    return { gn, pv, sun, other: other == null ? null : Math.max(0, other), house, batt, soc, grid, ev, plug, watched, extra, has: { pv: pv != null, battery: soc != null || batt != null, grid: grid != null, ev: !!(r.ev_power || r.ev_plug) } };
  }
  _sig() {
    const f = this._flow(), b = (w) => w == null || Math.abs(w) < 30 ? 0 : (w > 0 ? 1 : -1) * (Math.abs(w) > 3000 ? 3 : Math.abs(w) > 1200 ? 2 : 1);
    const p = flowPaths(f);
    const sc = this._hass?.states[SENSOR]?.attributes?.scene;
    return Object.keys(p).sort().map((k) => k + Math.min(3, Math.floor(p[k] / 1200))).join(",") + "|" + Object.values(f.has).join()
      + "|" + JSON.stringify(sc || null) + (this._hass?.themes?.darkMode ? "d" : "l") + "|" + this._awaySig() + (f.extra ? (f.extra.power > 100 ? "x1" : "x0") : "");
  }
  _awaySig() { const a = this._ownId("away", "switch"), d = this._ownId("away_until", "date"); return `${a && this._hass?.states[a]?.state}${d && this._hass?.states[d]?.state}`; }

  _render() {
    const ep = this._hass?.states[SENSOR], t = this.t, v = this._config.view;
    let body;
    if (!ep) body = `<div class="empty">${ic("bolt", 22)}<div>${t.noData}</div></div>`;
    else body = v === "plan" ? this._planHtml() : v === "car" ? this._carView() : v === "battery" ? this._batteryHtml() : v === "flow" ? `<div class="pwrap">${this._priceTag()}${this._peakTag()}${this._flowHtml()}</div>`
      : v === "savings" ? this._savingsHtml() : v === "status" ? this._statusCard() : v === "bill" ? this._billHtml()
      : `<div class="pwrap">${this._priceTag()}${this._peakTag()}${this._flowHtml()}</div>${this._statusHtml()}${this._awayOv()}${this._savingsHtml(true)}${this._batteryHtml(true)}${this._carHtml(true)}${this._moreCars(true)}${this._planHtml(true)}`;
    const previousScene = this.shadowRoot.querySelector(".flow.design");
    const scenes = this._design() && window.EPScenes;
    this.shadowRoot.innerHTML = `<style>${CSS}${scenes?.css || ""}</style><ha-card>${this._config.title ? `<div class="title">${esc(this._config.title)}</div>` : ""}${body}</ha-card>`;
    const host = this.shadowRoot.querySelector(".flow.design");
    if (host && previousScene) host.replaceWith(previousScene);
    this._updateScene();
    if (MAC_APP && !this._macTimes) { this._macTimes = true; macTimes(this.shadowRoot); }
    this._wire();
  }
  _patch() {
    // Only the numbers - the beams keep running.
    const f = this._flow(), root = this.shadowRoot;
    const pv = root.getElementById("ptag-v"), pn = pv && this._priceNow();
    if (pn) { pv.textContent = this._n(pn.v, 2); pv.style.color = pn.col; const dot = root.getElementById("ptag-dot"); if (dot) { dot.style.background = pn.col; dot.style.color = pn.col; } }
    const setv = (id, pair) => { const el = root.getElementById("v-" + id); if (el?.firstChild) { el.firstChild.nodeValue = pair[0]; const u = root.getElementById("u-" + id); if (u) u.textContent = pair[1] ? " " + pair[1] : ""; } };
    if (!root.querySelector(".flow.design")) {
      setv("sun", this._split(f.pv)); setv("house", this._split(f.house)); setv("grid", this._split(f.grid)); setv("battery", [this._n(f.soc, 0), "%"]);
      if (f.ev > 30) setv("car", this._split(f.ev));
      else { const id = this._carIdle(f); if (id) setv("car", [id.v, "%"]); }
      if (f.extra && f.extra.power > 100) setv("extra", this._split(f.extra.power));
      const cs = root.getElementById("c-sun"); if (cs && f.other != null) cs.textContent = this._sunCap(f);
      const cb = root.getElementById("c-battery"); if (cb) cb.textContent = (f.batt > BATT_NOISE_W ? this.t.charging : f.batt < -BATT_NOISE_W ? this.t.discharging : this.t.idle).toUpperCase();
      const cb2 = root.getElementById("c2-battery"); if (cb2) cb2.textContent = this._battW(f);
      const ring = root.getElementById("soc"); if (ring) ring.setAttribute("stroke-dashoffset", 2 * Math.PI * 38 * (1 - (f.soc || 0) / 100));
      if (f.watched) {  // the watched battery's circle keeps up too
        setv("watched", this._split(Math.abs(f.watched.power || 0) > BATT_NOISE_W ? Math.abs(f.watched.power) : 0));
        const wr = root.getElementById("wsoc"); if (wr && f.watched.soc != null) wr.setAttribute("stroke-dashoffset", 2 * Math.PI * 38 * (1 - Math.max(0, Math.min(100, f.watched.soc)) / 100));
        const wc = root.getElementById("c2-watched"); if (wc && f.watched.soc != null) wc.textContent = this._n(f.watched.soc, 0) + " %";
      }
    }
    const so = this._soc(f), bs = root.getElementById("bsoc"); if (bs?.firstChild) bs.firstChild.nodeValue = so.v;
    const bss = root.getElementById("bsocs"); if (bss && so.s) bss.textContent = so.s;
    const bb = root.getElementById("bbar"); if (bb) bb.style.width = `${f.soc || 0}%`;
    this._countTo(this._saved("today"));
  }
  _savedId(period) {
    const reg = this._hass?.entities || {};
    this._ids = this._ids || {};
    // only a found one is kept: right after a restart the list may not be loaded yet
    if (!this._ids[period]) this._ids[period] = Object.values(reg).find((e) => e.platform === "energy_pilot" && e.translation_key === SAVE_KEYS[period])?.entity_id || null;
    return this._ids[period];
  }
  _saved(period) { return this._num(this._savedId(period)); }
  _priceNow() {
    const a = this._hass.states[SENSOR]?.attributes || {}, live = this._num(a.roles?.price);
    const slot = live == null ? [...(a.plan || [])].reverse().find((h) => new Date(h.t) <= Date.now()) : null;
    // the slot now within the hour (a quarter or half hour, #339): the hour's average isn't what is paid now
    const q = slot && Array.isArray(slot.q) && slot.q.length > 1 ? slot.q[Math.min(slot.q.length - 1, Math.floor(new Date().getMinutes() / (60 / slot.q.length)))] : null;
    const v = live ?? q ?? slot?.price;
    if (v == null) return null;
    const unit = (live != null ? this._hass.states[a.roles.price]?.attributes?.unit_of_measurement : "") || "";
    const x = a.price_max > a.price_min ? (v - a.price_min) / (a.price_max - a.price_min) : null;
    return { v, unit, x, col: x == null ? "#f5b544" : x < 0.34 ? "#3ddc97" : x > 0.66 ? "#ff6b6b" : "#f5b544" };
  }
  _priceOn() { return this._config.price !== false && ["flow", "overview"].includes(this._config.view); }  // shown unless turned off
  _priceTag() {
    // In a design the price is a box of its own, like the sun's and the grid's (scenes.js) - the corner is the plain flow's
    if (!this._priceOn() || this._design()) return "";
    const p = this._priceNow();
    if (!p) return "";
    const k = PTAG_T[lang(this._hass)] || PTAG_T.en;
    return `<div class="ptag"><div class="ptl"><i id="ptag-dot" style="background:${p.col};color:${p.col}"></i>${esc(k[0])}</div><div class="ptv"><b id="ptag-v" style="color:${p.col}">${this._n(p.v, 2)}</b><span>${esc(p.unit)}</span></div></div>`;
  }
  // A power (capacity) tariff (#350): this month's peak so far against its limit - green, yellow from 80 %, red over
  _peakNow() {
    const p = this._hass.states[SENSOR]?.attributes?.month_peak;
    if (!p || p.kw == null) return null;
    const r = p.limit ? p.kw / p.limit : null, col = r == null ? "#8b93a3" : r > 1.01 ? "#ff6b6b" : r >= 0.8 ? "#f5b544" : "#3ddc97";
    return { kw: p.kw, limit: p.limit, col, lbl: PEAK_T[lang(this._hass)] || PEAK_T.en };
  }
  _peakTag() {
    // In a design the peak is a line in the price box (scenes.js) - the corner is the plain flow's
    if (!this._priceOn() || this._design()) return "";
    const p = this._peakNow();
    if (!p) return "";
    return `<div class="ptag pk"><div class="ptl">${esc(p.lbl)}<i style="background:${p.col};color:${p.col}"></i></div><div class="ptv"><b style="color:${p.col}">${this._n(p.kw, 1)}</b><span>${p.limit != null ? `/ ${this._n(p.limit, 1)} kW` : "kW"}</span></div></div>`;
  }
  _scenePeak() {
    const p = this._priceOn() ? this._peakNow() : null;
    return p ? `${p.lbl} ${this._n(p.kw, 1)}${p.limit != null ? " / " + this._n(p.limit, 1) : ""} kW` : "";
  }
  _scenePrice() {
    if (!this._priceOn()) return null;
    const p = this._priceNow();
    if (!p) return null;
    const lg = lang(this._hass), k = PTAG_T[lg] || PTAG_T.en, lv = PLVL_T[lg] || PLVL_T.en;
    return { ...p, lbl: k[0], cap: p.col === "#3ddc97" ? lv[0] : p.col === "#ff6b6b" ? lv[2] : p.x == null ? "" : lv[1] };
  }
  _awayOv() { const x = this._awayHtml(); return x ? `<div class="pad">${x}</div>` : ""; }
  _ownId(key, domain) {
    // the companion's entity by what it is (its name follows the language): found once, kept
    this._own = this._own || {};
    if (!this._own[key]) this._own[key] = Object.values(this._hass?.entities || {}).find((e) => e.platform === "energy_pilot" && e.translation_key === key && e.entity_id.startsWith(domain + "."))?.entity_id || null;
    return this._own[key];
  }
  _awayHtml() {
    const sw = this._ownId("away", "switch"), dt = this._ownId("away_until", "date"), h = this._hass;
    if (!sw || !h.states[sw]) return "";
    const k = AWAY_T[lang(h)] || AWAY_T.en, on = h.states[sw].state === "on", until = dt && h.states[dt] ? h.states[dt].state : null;
    const day = (x) => new Date(x + "T12:00").toLocaleDateString(h.locale?.language || lang(h), { weekday: "short", day: "numeric", month: "short" });
    const has = until && /^\d{4}-\d\d-\d\d$/.test(until);
    const tomorrow = new Date(Date.now() + 864e5).toISOString().slice(0, 10);
    return `<div class="ctl"><b>🧳 ${on ? esc(has ? k.on.replace("{d}", day(until)) : k.open) : k.t}</b><button class="tg ${on ? "on" : ""}" data-sw="${sw}"></button></div>
      ${on && dt ? `<div class="ctl"><b>${k.home}</b><input type="date" data-awaydate="${dt}" min="${tomorrow}" value="${has ? until : ""}"></div>` : ""}`;
  }
  _money(v) {
    if (v == null) return "–";
    v = Math.round(v * 100) / 100 || 0;  // a saving just below zero is 0,00, never -0,00 (#119)
    const e = this._savedId("today"), cur = (e && this._hass.states[e]?.attributes.unit_of_measurement) || "DKK";
    try { return new Intl.NumberFormat(this._hass.locale?.language || lang(this._hass), { style: "currency", currency: cur }).format(v); }
    catch { return `${this._n(v, 2)} ${cur}`; }
  }
  _countTo(target) {
    // The amount counts up softly to the new value - you can see the money come in.
    const el = this.shadowRoot?.getElementById("svtoday");
    if (!el || target == null) return;
    const from = this._shown ?? target;
    this._shown = target;
    if (from === target) { el.textContent = this._money(target); return; }
    const t0 = performance.now(), ms = 1500;
    cancelAnimationFrame(this._raf);
    const step = (now) => {
      const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      el.textContent = this._money(from + (target - from) * e);
      if (k < 1) this._raf = requestAnimationFrame(step);
    };
    this._raf = requestAnimationFrame(step);
  }
  _savingsHtml(inline = false) {
    if (!this._savedId("today")) return "";
    const st = SAVE_T[lang(this._hass)] || SAVE_T.en, today = this._saved("today");
    this._shown = today;
    if (inline) return `<div class="sec"><div class="saveline">${ic("bolt", 16)}<span>${st.today}</span><b id="svtoday">${this._money(today)}</b></div></div>`;
    const tile = (p) => this._savedId(p) ? `<div class="stile"><span>${st[p]}</span><b>${this._money(this._saved(p))}</b></div>` : "";
    return `<div class="pad"><div class="eyebrow">${ic("bolt")} ${st.today}</div>
      <div class="bigsave" id="svtoday">${this._money(today)}</div>
      <div class="stiles">${tile("yesterday")}${tile("month")}${tile("year")}${tile("total")}</div></div>`;
  }

  // The car that isn't charging, as the family sees it on the card (#402): the plugged-in one's level - green with ✓
  // when it reached its target, orange while it waits for its planned hours. None plugged, or no level: null ("–").
  _carIdle(f) {
    const a = this._hass.states[SENSOR]?.attributes || {};
    const main = a.ev ? [{ soc: a.ev.soc, known: a.ev.soc_known, target: a.ev.target, plug: !!f.plug }] : [];
    const more = (a.cars || []).map((cv) => ({ soc: cv.soc, known: cv.soc_known, target: cv.target, plug: !!cv.plug }));
    const cars = [...main, ...more].filter((c) => c.plug && c.known && c.soc != null && !isNaN(Number(c.soc)));
    if (!cars.length) return null;
    const c = cars.sort((x, y) => Number(x.soc) - Number(y.soc))[0], soc = Number(c.soc), target = Number(c.target ?? 100);
    const done = soc >= target - 1;
    return { v: `${done ? "✓ " : ""}${this._n(soc, 0)}`, col: done ? "#22c55e" : "#f59e0b", done };
  }

  _node(id, x, y, color, value, unit, cap, extra = "", above = false, active = false, iconId = null, cap2 = null, pIcon = null) {
    return `<g transform="translate(${x} ${y})" class="node ${active ? "on" : ""}" style="--nc:${color}"><circle r="40" class="halo"/><circle r="33" class="nbg"/><circle r="33" fill="none" stroke="${color}" stroke-opacity=".6" stroke-width="1.4"/>${extra}
      <g transform="translate(-10 -21) scale(.84)" style="color:${color}"><svg width="24" height="24" viewBox="0 0 24 24" class="ic ${id === "sun" && active && !iconId ? "spin" : ""}" style="width:24px;height:24px">${iconId ? C_SCENE_ICONS[iconId] : P[pIcon || id]}</svg></g>
      <text class="val" y="17" id="v-${id}">${value}<tspan class="unit" id="u-${id}">${unit ? " " + unit : ""}</tspan></text>
      ${cap != null ? `<text class="cap" y="${above ? -42 : 50}" id="c-${id}">${esc(cap)}</text>` : ""}${cap2 != null ? `<text class="cap" y="${above ? -55 : 63}" id="c2-${id}">${esc(cap2)}</text>` : ""}</g>`;
  }
  _battW(f) {  // the battery's power on a second line under its state word (#133 on GitHub) - "" when idle
    return Math.abs(f.batt || 0) > BATT_NOISE_W ? this._split(Math.abs(f.batt)).join(" ").trim() : "";
  }
  _sunCap(f) {  // with other power (wind …) the top node's caption tells the sun and the rest apart
    const k = (w) => this._split(w).join(" ").trim();
    return (f.other == null ? this.t.sun : `${this.t.sun} ${k(f.sun || 0)} · ${this.t.other} ${k(f.other)}`).toUpperCase();
  }
  _flowHtml() {
    if (this._design() && window.EPScenes) return '<div class="flow design"></div>';
    const f = this._flow(), t = this.t, h = f.has, gc = (f.grid || 0) < -f.gn ? "#3ddc97" : "#6ea8fe", r = 38, c = 2 * Math.PI * r;
    const [pv, pvu] = this._split(f.pv), [ho, hou] = this._split(f.house), [gr, gru] = this._split(f.grid), [ev, evu] = this._split(f.ev);
    const ring = `<circle r="${r}" fill="none" stroke="#a78bfa" stroke-width="2.5" stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - (f.soc || 0) / 100)}" transform="rotate(-90)" id="soc"/>`;
    const sc = cardSceneInfo(this._hass, this._config);
    return `<div class="flow">${cardSceneSvg(sc)}<svg class="dia" viewBox="-20 -20 400 ${h.ev || f.watched || f.extra ? 352 : 240}"><defs><filter id="sc-blur2" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="2"/></filter><filter id="sc-blur4" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter><filter id="g${this._uid}" filterUnits="userSpaceOnUse" x="-40" y="-40" width="480" height="430"><feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
      ${h.pv ? '<path class="base" d="M180 74 L180 116"/>' : ""}${h.grid ? '<path class="base" d="M286 150 L214 150"/>' : ""}
      ${h.battery ? '<path class="base" d="M74 150 L146 150"/>' : ""}${h.ev ? '<path class="base" d="M180 184 L180 228"/>' : ""}
      ${flowBeams(f, "g" + this._uid)}
      ${h.pv ? this._node("sun", 180, 40, "#f5b544", pv, pvu, this._sunCap(f), "", true, (f.pv || 0) > 30, cardSunIcon(sc)) : ""}
      ${h.grid ? this._node("grid", 320, 150, gc, gr, gru, (f.grid < -f.gn ? t.sell : f.grid > f.gn ? t.buy : t.grid).toUpperCase(), "", false, Math.abs(f.grid || 0) > f.gn) : ""}
      ${this._node("house", 180, 150, "var(--ep-house)", ho, hou, null, cardHouseRing(sc), false, true)}
      ${h.battery ? this._node("battery", 40, 150, "#a78bfa", this._n(f.soc, 0), "%", (f.batt > BATT_NOISE_W ? t.charging : f.batt < -BATT_NOISE_W ? t.discharging : t.idle).toUpperCase(), ring, false, Math.abs(f.batt || 0) > BATT_NOISE_W, null, this._battW(f)) : ""}
      ${h.ev ? (() => { const id = f.ev > 30 ? null : this._carIdle(f);  // not charging: the plugged-in car's level (green ✓ = done, orange = waiting)
        return this._node("car", 180, 260, id ? id.col : "#f472b6", f.ev > 30 ? ev : id ? id.v : "–", f.ev > 30 ? evu : id ? "%" : "", (f.ev > 30 ? t.charging : f.plug || id ? t.plugged : t.notPlugged).toUpperCase(), "", false, (f.ev || 0) > 30); })() : ""}
      ${f.watched ? '<path class="base" d="M64 236 L152 172" stroke-dasharray="4 4"/>' + this._node("watched", 40, 260, "#8b93a3", ...this._split(Math.abs(f.watched.power || 0) > BATT_NOISE_W ? Math.abs(f.watched.power) : 0),
        (f.watched.name.length > 16 ? f.watched.name.slice(0, 15) + "…" : f.watched.name || "–").toUpperCase(),
        // its level ring in grey, like the steered battery's (#119)
        f.watched.soc != null ? `<circle r="${r}" fill="none" stroke="#8b93a3" stroke-width="2.5" stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - Math.max(0, Math.min(100, f.watched.soc)) / 100)}" transform="rotate(-90)" id="wsoc"/>` : "", false, Math.abs(f.watched.power || 0) > BATT_NOISE_W, null,
        f.watched.soc != null ? this._n(f.watched.soc, 0) + " %" : null) : ""}
      ${f.extra ? '<path class="base" d="M296 236 L208 172" stroke-dasharray="4 4"/>' + this._node("extra", 320, 260, "#5eead4", ...(f.extra.power > 100 ? this._split(f.extra.power) : ["–", ""]),
        ((XL_T[lang(this._hass)] || XL_T.en)[f.extra.heat ? 0 : 1]).toUpperCase(), "", false, f.extra.power > 100, null, null, f.extra.heat ? "heat" : "plug") : ""}
    </svg></div>`;
  }
  _statusCard() {
    // Small: what it does now and why, what comes next, and three numbers - for a phone's front page.
    const a = this._hass.states[SENSOR].attributes, f = this._flow(), st = STAT_T[lang(this._hass)] || STAT_T.en;
    const plan = (a.plan || []).filter((h) => h.soc != null && new Date(h.t) > Date.now());
    const hm = (iso) => { const x = new Date(iso); return `${String(x.getHours()).padStart(2, "0")}:${String(x.getMinutes()).padStart(2, "0")}`; };
    const i = plan.findIndex((h) => h.charge), j = i >= 0 ? plan.findIndex((h, k) => k > i && !h.charge) : -1;
    const end = j >= 0 ? j : plan.length;
    const next = i >= 0 && end > i ? st.next.replace("{a}", hm(plan[i].t)).replace("{b}", end < plan.length ? hm(plan[end].t) : hm(new Date(new Date(plan[end - 1].t).getTime() + 3600e3)))
      .replace("{p}", Math.round(plan[end - 1].soc)) : "";
    const price = this._num(a.roles?.price), cur = this._hass.states[a.roles?.price]?.attributes?.unit_of_measurement;
    const chip = (k, v) => `<span class="chipx">${ic(k, 15)}<b>${v}</b></span>`;
    return `${this._statusHtml()}<div class="pad" style="padding-top:2px">${next ? `<div class="muted2">${esc(next)}</div>` : ""}
      ${this._awayHtml()}<div class="chips2">${f.soc != null ? chip("battery", this._n(f.soc, 0) + " %") : ""}${f.house != null ? chip("house", this._split(f.house).join(" ")) : ""}${price != null ? chip("bolt", this._n(price, 2) + (cur ? " " + esc(cur) : "")) : ""}</div></div>`;
  }
  _billHtml() {
    const a = this._hass.states[SENSOR].attributes, b = a.bill || {}, f = this._flow(), bt = BILL_T[lang(this._hass)] || BILL_T.en;
    const loc = this._hass.locale?.language || lang(this._hass);
    const money = (v) => { if (v == null) return "–"; v = Math.round(v) || 0; try { return new Intl.NumberFormat(loc, { style: "currency", currency: b.currency || "DKK", maximumFractionDigits: 0 }).format(v); } catch { return `${Math.round(v)} ${b.currency || ""}`.trim(); } };
    // the price now: the price sensor live, else the plan's slot now - and where it lies between today's lowest and highest
    const slot = [...(a.plan || [])].reverse().find((h) => new Date(h.t) <= Date.now());
    const live = this._num(a.roles?.price), price = live ?? slot?.price, unit = live != null ? this._hass.states[a.roles.price]?.attributes?.unit_of_measurement : "";
    const x = price != null && a.price_max > a.price_min ? (price - a.price_min) / (a.price_max - a.price_min) : null;
    const lvl = x == null ? 1 : x < 0.34 ? 0 : x > 0.66 ? 2 : 1, colr = ["#3ddc97", "#f5b544", "#ff6b6b"][lvl];
    const hm = (d) => String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    let cheap = "";
    const ch = (a.cheapest || []).map((t) => new Date(t)).filter((d) => !isNaN(d)).sort((p, q) => p - q);
    if (ch.length) {
      const step = ch.length > 1 ? Math.min(...ch.slice(1).map((d, i) => d - ch[i])) : 3600e3;
      let end = 0; while (end + 1 < ch.length && ch[end + 1] - ch[end] === step) end++;
      cheap = bt.cheapest.replace("{a}", hm(ch[0])).replace("{b}", hm(new Date(ch[end].getTime() + step)));
    }
    // sun and use are the whole day's (so far + the forecast for the rest): said so, beside the bill's "so far" (#119)
    const tile = (k, v) => `<div class="stile"><span>${ic(k, 13)} ${k === "sun" ? bt.sun : k === "battery" ? bt.battery : bt.use}${k !== "battery" ? ` <small>(${bt.exp})</small>` : ""}</span><b>${v}</b></div>`;
    const soc = this._packSoc(f);
    const sun = a.solar?.solar_today, use = a.house_today;
    const bar = `<div class="billnow" style="--c:${colr}"><div><span>${bt.price}</span><b>${price != null ? this._n(price, 2) + (unit ? " " + esc(unit) : "") : "–"}</b></div><em>${bt.lv[lvl]}</em></div>
      ${cheap ? `<div class="muted2" style="margin:6px 2px 10px">${esc(cheap)}</div>` : ""}
      <div class="stiles three">${sun != null ? tile("sun", this._n(sun, 1) + " kWh") : ""}${soc != null ? tile("battery", this._n(soc, 0) + " %") : ""}${use != null ? tile("house", this._n(use, 1) + " kWh") : ""}</div>`;
    const has = b.today != null || b.month != null;
    const kwh = (v) => v != null ? `<small> · ${this._n(v, 0)} kWh</small>` : "";
    const bills = has ? `<div class="sec"><div class="eyebrow">${ic("bolt")} ${bt.view}</div>
      <div class="billrow"><span>${bt.today}</span><b>${money(b.today)}${kwh(b.today_kwh)}</b></div>
      <div class="billrow"><span>${bt.month}</span><b>${money(b.month)}${kwh(b.month_kwh)}</b></div>
      ${b.whole != null ? `<div class="billrow big"><span>${bt.whole}</span><b>${money(b.whole)}</b></div>` : ""}</div>`
      : `<div class="sec muted2">${bt.none}</div>`;
    return `<div class="pad">${bar}</div>${bills}`;
  }
  _statusHtml() {
    const d = this._hass.states[SENSOR].attributes.decision, t = this.t;
    if (!d || !d.kind) return "";
    return `<div class="status" style="--c:${COL[d.kind]}"><span class="sic">${ic(DICON[d.kind], 18)}</span><div><b>${esc(d.text)}</b><span>${t.reasons[d.kind] || ""}</span></div></div>`;
  }
  _packSoc(f) {
    // More batteries (#119): all of them, weighted by size like the plan; one that can't be read is left out
    const p = this._hass.states[SENSOR]?.attributes?.packs;
    if (!p?.more?.length || f.soc == null) return f.soc;
    const all = [{ soc: f.soc, kwh: p.main_kwh || 10 }, ...p.more.map((b) => ({ soc: this._num(b.soc), kwh: b.kwh || 10 }))].filter((b) => b.soc != null);
    const kwh = all.reduce((a, b) => a + b.kwh, 0);
    return kwh ? all.reduce((a, b) => a + b.soc * b.kwh, 0) / kwh : f.soc;
  }
  _soc(f) {
    // kWh as the big number, the % and what can be used down to the floor small (#47) - the capacity from runtime.py's kWh
    const r = this._hass.states[SENSOR].attributes.runtime, t = this.t;
    const cap = r && r.soc > 0 && r.kwh != null ? r.kwh * 100 / r.soc : null;
    if (!cap || f.soc == null) return { v: this._n(f.soc, 0), u: "%", s: "" };
    const use = r.min_soc != null ? Math.max(0, (f.soc - r.min_soc) * cap / 100) : null;
    return { v: this._n(f.soc * cap / 100, 1), u: "kWh", s: `${this._n(f.soc, 0)} %${use != null ? ` · ${this._n(use, 1)} kWh ${t.usable}` : ""}` };
  }
  _batteryHtml(inline = false) {
    const f = this._flow(), d = this._hass.states[SENSOR].attributes.decision || {}, t = this.t;
    if (f.soc == null) return "";
    const state = f.batt > BATT_NOISE_W ? `${t.charging} ${this._split(f.batt).join(" ")}` : f.batt < -BATT_NOISE_W ? `${t.discharging} ${this._split(f.batt).join(" ")}` : t.idle;
    return `<div class="${inline ? "sec" : "pad"}"><div class="eyebrow">${ic("battery")} ${t.battery}<span>${d.target != null ? `${t.target} ${this._n(d.target, 0)} %` : ""}</span></div>
      <div class="big"><span id="bsoc">${this._soc(f).v}</span><small>${this._soc(f).u}</small> <em><span id="bsocs">${esc(this._soc(f).s)}</span>${this._soc(f).s ? " · " : ""}${esc(state)}</em></div><div class="bar"><span id="bbar" style="width:${f.soc}%"></span></div>${this._runtimeHtml()}${inline ? "" : this._socCurve(f.soc)}</div>`;
  }
  _socCurve(now) {
    // The battery's planned level the next 24 hours: a small curve, the charging hours shaded, "now" as a dot.
    const plan = (this._hass.states[SENSOR].attributes.plan || []).filter((h) => h.soc != null && new Date(h.t) > Date.now() - 3600e3).slice(0, 24);
    if (plan.length < 3) return "";
    const W = 340, H = 64, n = plan.length, x = (i) => 6 + i * (W - 12) / (n - 1), y = (v) => 6 + (H - 12) * (1 - v / 100);
    const pts = [[x(0), y(now ?? plan[0].soc)], ...plan.slice(1).map((h, i) => [x(i + 1), y(h.soc)])];
    const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
    const bw = (W - 12) / (n - 1), st = STAT_T[lang(this._hass)] || STAT_T.en;
    const shade = plan.map((h, i) => h.charge ? `<rect x="${(x(i) - bw / 2).toFixed(1)}" y="0" width="${bw.toFixed(1)}" height="${H}" fill="var(--batt)" opacity=".10"/>` : "").join("");
    const hh = (i) => { const d = new Date(plan[i].t); return `${String(d.getHours()).padStart(2, "0")}:00`; };
    const ticks = [0, Math.round(n / 3), Math.round(2 * n / 3), n - 1].map((i) => `<text x="${x(i)}" y="${H + 12}" text-anchor="${i ? (i === n - 1 ? "end" : "middle") : "start"}" font-size="10" fill="var(--secondary-text-color)">${i ? hh(i) : st.now}</text>`).join("");
    return `<svg viewBox="0 0 ${W} ${H + 16}" style="width:100%;margin-top:10px">${shade}<path d="${line} L${x(n - 1)} ${H} L${x(0)} ${H}Z" fill="var(--batt)" opacity=".12"/><path d="${line}" fill="none" stroke="var(--batt)" stroke-width="2.2" stroke-linejoin="round"/><circle cx="${pts[0][0]}" cy="${pts[0][1]}" r="4" fill="var(--batt)"/>${ticks}</svg>`;
  }
  _runtimeHtml() {
    // How long the battery lasts (Energy Pilot's runtime.py): one tidy line under the bar, and a storm on its way.
    const r = this._hass.states[SENSOR].attributes.runtime; if (!r) return "";
    const RT = { da: ["På laveste niveau", "Rækker til kl. {t}", "Rækker hele døgnet", "lader billigt {a}–{b}", "laveste {p} % kl. {t}", "⛈ Storm fra kl. {a} – batteriet fyldes op", "⛈ Torden fra kl. {a} – batteriet fyldes op", "⚠️ Vejrvarsel – batteriet holdes fuldt"],
      en: ["At its lowest level", "Lasts until {t}", "Lasts all day", "charges cheaply {a}–{b}", "lowest {p} % at {t}", "⛈ Storm from {a} – filling the battery", "⛈ Thunder from {a} – filling the battery", "⚠️ Weather warning – keeping the battery full"], pl: ["Na najniższym poziomie", "Wystarczy do {t}", "Wystarczy na cały dzień", "ładuje po niskiej cenie {a}–{b}", "minimum {p} % o {t}", "⛈ Nawałnica od {a} – ładowanie magazynu do pełna", "⛈ Burza z piorunami od {a} – ładowanie magazynu do pełna", "⚠️ Ostrzeżenie pogodowe – utrzymywanie pełnego naładowania magazynu"],
      de: ["Auf dem Mindeststand", "Reicht bis {t} Uhr", "Reicht den ganzen Tag", "lädt günstig {a}–{b}", "mindestens {p} % um {t}", "⛈ Sturm ab {a} – Batterie wird geladen", "⛈ Gewitter ab {a} – Batterie wird geladen", "⚠️ Unwetterwarnung – Batterie bleibt voll"],
      fr: ["Au niveau minimum", "Tient jusqu'à {t}", "Tient toute la journée", "charge pas cher {a}–{b}", "minimum {p} % à {t}", "⛈ Tempête dès {a} – la batterie se remplit", "⛈ Orage dès {a} – la batterie se remplit", "⚠️ Alerte météo – batterie gardée pleine"],
      nl: ["Op het laagste niveau", "Houdt het tot {t}", "Houdt het de hele dag", "laadt goedkoop {a}–{b}", "laagste {p} % om {t}", "⛈ Storm vanaf {a} – batterij wordt geladen", "⛈ Onweer vanaf {a} – batterij wordt geladen", "⚠️ Weerwaarschuwing – batterij blijft vol"],
      sv: ["På lägsta nivån", "Räcker till kl. {t}", "Räcker hela dygnet", "laddar billigt {a}–{b}", "lägst {p} % kl. {t}", "⛈ Storm från kl. {a} – batteriet laddas", "⛈ Åska från kl. {a} – batteriet laddas", "⚠️ Vädervarning – batteriet hålls fullt"],
      nb: ["På laveste nivå", "Rekker til kl. {t}", "Rekker hele døgnet", "lader billig {a}–{b}", "lavest {p} % kl. {t}", "⛈ Storm fra kl. {a} – batteriet fylles", "⛈ Torden fra kl. {a} – batteriet fylles", "⚠️ Farevarsel – batteriet holdes fullt"] };
    const k = RT[lang(this._hass)] || RT.en;
    const hm = (iso) => { const d = new Date(iso); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
    const bits = [r.empty ? k[0] : r.until ? k[1].replace("{t}", hm(r.until)) : k[2]];
    if (r.cheap) bits.push(k[3].replace("{a}", hm(r.cheap.from)).replace("{b}", hm(r.cheap.to)));
    else if (r.low) bits.push(k[4].replace("{p}", r.low.soc).replace("{t}", hm(r.low.t)));
    const st = r.storm ? `<div class="rt st">${esc(r.storm.kind === "warning" ? k[7] : (r.storm.kind === "thunder" ? k[6] : k[5]).replace("{a}", hm(r.storm.from)))}</div>` : "";
    return `<div class="rt">🔋 <b>${esc(bits[0])}</b>${bits[1] ? ` · ${esc(bits[1])}` : ""}</div>${st}`;
  }
  _carHtml(inline = false) {
    if (!inline) return this._carFull();
    const ev = this._hass.states[SENSOR].attributes.ev, f = this._flow(), t = this.t;
    if (!ev) return "";
    const charging = (f.ev || 0) > 30, e = ev.entities || {};
    return `<div class="${inline ? "sec" : "pad"}"><div class="eyebrow">${ic("car")} ${ev.car?.guest ? esc(guestName(this._hass)) : ev.car?.name ? esc(ev.car.name) : t.car}<span>${(ev.session_kwh ?? ev.charge?.kwh) != null ? `${this._n(ev.session_kwh ?? ev.charge?.kwh, 1)} kWh` : ""}</span></div>
      <div class="big" style="font-size:20px">${charging ? `${t.charging} ${this._split(f.ev).join(" ")}` : f.plug ? t.plugged : t.notPlugged}</div>
${this._carSel(1)}
      ${e.ev_manual ? `<div class="ctl"><b>${t.chargeNow}</b><button class="tg ${this._hass.states[e.ev_manual]?.state === "on" ? "on" : ""}" data-toggle="${e.ev_manual}"></button></div>` : ""}
      ${e.ev_ready ? `<div class="ctl"><b>${t.readyAt}</b><input type="time" data-time="${e.ev_ready}" value="${esc(String(this._hass.states[e.ev_ready]?.state || "").slice(0, 5))}"></div>` : ""}
      ${ev.soc_known ? this._evSoc(ev) : ""}
      ${e.ev_cap && !ev.soc_known ? `<div class="ctl"><b>${t.atMost}</b><span class="rg"><input type="range" min="0" max="${this._hass.states[e.ev_cap]?.attributes.max || 100}" value="${this._hass.states[e.ev_cap]?.state}" data-cap="${e.ev_cap}"><i id="capv">${this._n(this._num(e.ev_cap), 0)} kWh</i></span></div>` : ""}
    </div>`;
  }
  _carFull() {
    const a = this._hass.states[SENSOR].attributes, ev = a.ev, f = this._flow(), t = this.t, c = CAR_T[lang(this._hass)] || CAR_T.en;
    if (!ev) return "";
    // not plugged in: the line and the buttons only - the flow to the car and its hours say nothing then
    if (!f.plug && (f.ev || 0) <= 30) return this._carHtml(true).replace('class="sec"', 'class="pad"');
    const e = ev.entities || {}, charging = (f.ev || 0) > 30, car = Math.max(0, f.ev || 0);
    const hm = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    // the car's share of each source now: the grid and the battery feed it first (the sun the house first), the sun the rest
    const g = Math.min(car, Math.max(0, f.grid || 0)), b = Math.min(car - g, Math.max(0, -(f.batt || 0))), sn = (f.pv || 0) > 30 ? Math.max(0, car - g - b) : 0;
    const parts = [["sun", c.sun, sn, "var(--sun)", f.has.pv], ["battery", c.batt, b, "var(--batt)", f.has.battery], ["grid", c.grid, charging && !f.has.pv && !f.has.battery ? car : g, "var(--grid)", true]].filter((p) => p[4]);
    const W = 340, cx = 290, gap = 58, H = Math.max(120, parts.length * gap + 4), cy = H / 2, y0 = cy - (parts.length - 1) * gap / 2;
    const icn = (k, col, sz = 20) => `<g transform="translate(${-sz / 2} ${-sz / 2})" style="color:${col}"><svg width="${sz}" height="${sz}" viewBox="0 0 24 24" class="ic" style="width:${sz}px;height:${sz}px">${P[k]}</svg></g>`;
    const lanes = parts.map(([k, l, w, col], i) => {
      const y = y0 + i * gap, on = charging && w > 30, d = `M 150 ${y} C 215 ${y}, 205 ${cy}, ${cx - 38} ${cy}`, [v, u] = this._split(w);
      return `<path class="base" d="${d}"/>${on ? `<path class="beam" d="${d}" stroke="${col}" style="--d:${(2.4 - Math.min(1.4, w / 3000)).toFixed(2)}s"/>` : ""}
        <g transform="translate(30 ${y})" opacity="${on ? 1 : .45}"><circle r="24" class="nbg"/><circle r="24" fill="none" stroke="${col}" stroke-opacity=".6" stroke-width="1.4"/>${icn(k, col)}</g>
        <text x="64" y="${y - 6}" class="cap" style="text-anchor:start">${esc(l.toUpperCase())}</text>
        <text x="64" y="${y + 13}" class="val" style="text-anchor:start;font-size:15px">${on ? v : "–"}<tspan class="unit">${on ? " " + u : ""}</tspan></text>`;
    }).join("");
    const [e1, e2] = this._split(car);
    const node = `<g transform="translate(${cx} ${cy})" class="node ${charging ? "on" : ""}" style="--nc:var(--car)"><circle r="40" class="halo"/><circle r="36" class="nbg"/><circle r="36" fill="none" stroke="var(--car)" stroke-opacity=".6" stroke-width="1.4"/>
      <g transform="translate(0 -9)">${icn("car", "var(--car)", 24)}</g><text class="val" y="17">${charging ? e1 : "–"}<tspan class="unit">${charging ? " " + e2 : ""}</tspan></text></g>`;
    // the next 24 hours: the car's in pink, the price as the height
    const now = Date.now(), rows = (a.plan || []).filter((h) => h.price != null);
    const step = rows.length > 1 ? new Date(rows[1].t) - new Date(rows[0].t) : 3600e3;
    const hrs = rows.filter((h) => new Date(h.t).getTime() + step > now).slice(0, Math.round(24 * 3600e3 / step));
    const mine = hrs.filter((h) => h.car), BW = 336 / Math.max(1, hrs.length);
    const qs = hrs.flatMap((h) => h.q || [h.price]), pmin = Math.min(...qs), pmax = Math.max(...qs);
    const per = Math.max(1, Math.round(6 * 3600e3 / step));
    const bars = hrs.map((h, i) => { const hh = 14 + 30 * (h.price - pmin) / Math.max(.001, pmax - pmin), d = new Date(h.t);
      return `${qBars(h, i * BW + BW * .15, BW * .7, 50, (p) => 14 + 30 * (p - pmin) / Math.max(.001, pmax - pmin), `rx="${Math.min(h.q ? 1.5 : 3, BW * .25).toFixed(1)}" fill="${h.car ? "var(--car)" : "var(--secondary-background-color, rgba(127,127,127,.18))"}"`)}
        ${i % per === 0 ? `<text class="ax" x="${(i * BW + BW / 2).toFixed(1)}" y="64">${i === 0 ? c.now : String(d.getHours()).padStart(2, "0")}</text>` : ""}`; }).join("");
    const done = mine.length ? new Date(new Date(mine[mine.length - 1].t).getTime() + step) : null;
    const span = mine.length ? `${mine.length * step / 3600e3 >= 1 ? this._n(mine.length * step / 3600e3, mine.length * step % 3600e3 ? 1 : 0) : this._n(mine.length * step / 3600e3, 2)} ${c.h} · ${hm(new Date(mine[0].t))}–${hm(done)}` : c.none;
    const ready = ev.ready ? String(ev.ready).slice(0, 5) : "";
    const state = charging ? t.charging : f.plug ? t.plugged : t.notPlugged;
    const ch = ev.charge;
    const sess = ch || ev.session_kwh != null ? `<div class="eyebrow" style="margin-top:14px">${c.sess}</div>
      <div class="stiles" style="grid-template-columns:repeat(${ch ? 3 : 1},1fr)"><div class="stile"><span>${c.kwh}</span><b>${this._n(ev.session_kwh ?? ch?.kwh, 1)} kWh</b></div>
      ${ch ? `<div class="stile"><span>${c.cost}</span><b>${this._money(ch.cost)}</b></div><div class="stile"><span>${c.sunp}</span><b style="color:var(--sun)">${Math.round(ch.sun * 100)} %</b></div>` : ""}</div>` : "";
    const top = ev.soc_known && ev.soc != null
      ? `<div class="big">${this._n(ev.soc, 0)}<small> %</small>${done && charging ? `<em>${c.done.replace("{t}", hm(done))}</em>` : ""}</div><div class="evb" style="margin-top:8px"><span style="width:${ev.soc}%"></span><i style="left:${ev.target}%"></i></div>`
      : `<div class="big" style="font-size:22px">${charging ? `${t.charging} ${e1} ${e2}` : state}${done && charging ? `<em>${c.done.replace("{t}", hm(done))}</em>` : ""}</div>`;
    const to = Object.keys(this._hass.states).find((x) => x.startsWith("number.") && x.endsWith("charge_to")), trip = Object.keys(this._hass.states).find((x) => x.startsWith("switch.") && x.endsWith("next_trip"));
    return `<div class="pad"><div class="eyebrow">${ic("car")} ${ev.car?.guest ? esc(guestName(this._hass)) : ev.car?.name ? esc(ev.car.name) : t.car}<span>${esc(state)}${ready ? ` · ${esc(c.ready.replace("{t}", ready))}` : ""}</span></div>
      ${top}
      <div class="eyebrow" style="margin-top:14px">${c.from}</div>
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;overflow:visible">${lanes}${node}</svg>
      ${hrs.length ? `<div class="eyebrow" style="margin-top:12px">${c.hours}<span>${esc(span)}</span></div>
      <svg viewBox="0 0 336 68" style="width:100%;height:auto;display:block">${bars}</svg>` : ""}
      ${sess}
${this._carSel(1)}
      ${e.ev_manual ? `<div class="ctl"><b>${t.chargeNow}</b><button class="tg ${this._hass.states[e.ev_manual]?.state === "on" ? "on" : ""}" data-toggle="${e.ev_manual}"></button></div>` : ""}
      ${e.ev_ready ? `<div class="ctl"><b>${t.readyAt}</b><input type="time" data-time="${e.ev_ready}" value="${esc(String(this._hass.states[e.ev_ready]?.state || "").slice(0, 5))}"></div>` : ""}
      ${ev.soc_known && to ? `<div class="ctl"><b>${t.evs.to}</b><span class="seg">${[70, 80, 90, 100].map((v) => `<button data-to="${to}" data-v="${v}" class="${!ev.trip && ev.everyday === v ? "on" : ""}">${v}</button>`).join("")}</span></div>` : ""}
      ${ev.soc_known && trip ? `<div class="ctl"><b>${t.evs.trip}</b><button class="tg ${ev.trip ? "on" : ""}" data-sw="${trip}"></button></div>` : ""}
      ${e.ev_cap && !ev.soc_known ? `<div class="ctl"><b>${t.atMost}</b><span class="rg"><input type="range" min="0" max="${this._hass.states[e.ev_cap]?.attributes.max || 100}" value="${this._hass.states[e.ev_cap]?.state}" data-cap="${e.ev_cap}"><i id="capv">${this._n(this._num(e.ev_cap), 0)} kWh</i></span></div>` : ""}
    </div>`;
  }
  _carSel(n) {
    // more cars than chargers: which car is in charger n (the companion's select) - one tap to change it
    const h = this._hass, eid = Object.keys(h.states).find((x) => x.startsWith("select.") && h.states[x].attributes?.ep_car === n && h.states[x].attributes?.ep_key === "car_in");
    if (!eid) return "";
    const s = h.states[eid], l = { da: "Bil i laderen", nb: "Bil i laderen", sv: "Bil i laddaren", de: "Auto am Lader", fr: "Voiture à la borne", nl: "Auto aan de lader" }[lang(h)] || "Car in charger";
    return `<div class="ctl"><b>${l}</b><select data-sel="${eid}">${(s.attributes.options || []).map((o) => `<option ${o === s.state ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></div>`;
  }
  // "car: <id or name>" (#382): the card shows that car only - in whichever charger it is now; else all, as before
  _carView() {
    const lock = String(this._config.car || "").trim();
    if (!lock) return this._carHtml() + this._moreCars();
    const a = this._hass.states[SENSOR]?.attributes || {}, is = (c) => c && (c.id === lock || (c.name || "").toLowerCase() === lock.toLowerCase());
    if (is(a.ev?.car)) return this._carHtml();
    const i = (a.cars || []).findIndex((cv) => is(cv.car) || (!cv.car && is({ name: cv.name })));  // no list of cars: the charger is its car (#448)
    if (i >= 0) return this._moreCars(false, i);
    const name = (a.ev?.car?.choices || []).find(is)?.name;
    return name ? `<div class="pad"><div class="eyebrow">${ic("car")} ${esc(name)}</div><div class="big" style="font-size:20px">${this.t.notPlugged}</div></div>`
      : this._carHtml() + this._moreCars();  // a car no longer on the list: all of them
  }
  _moreCars(inline = false, only = null) {
    // The extra cars (charger 2, 3 …): like the first car - its level, its planned hours and its buttons (the
    // companion's entities for that car, found by their ep_car / ep_key).
    const cars = this._hass.states[SENSOR]?.attributes?.cars || [], t = this.t, c = CAR_T[lang(this._hass)] || CAR_T.en, h = this._hass;
    const hm = (d) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    return cars.map((cv, ci) => {
      if (only != null && ci !== only) return "";
      const id = (k) => Object.keys(h.states).find((x) => h.states[x].attributes?.ep_car === cv.n && h.states[x].attributes?.ep_key === k);
      const now = id("charge_now"), ready = id("ready_at"), to = id("charge_to"), trip = id("next_trip"), most = id("at_most");
      const charging = (cv.power || 0) > 100, state = charging ? `${t.charging} ${this._split(cv.power).join(" ")}` : cv.plug ? t.plugged : t.notPlugged;
      const ts = (cv.hours || []).map((x) => new Date(x)).sort((a, b) => a - b), step = ts.length > 1 ? Math.min(...ts.slice(1).map((x, i) => x - ts[i])) : 3600e3;
      const left = ts.filter((x) => x.getTime() + step > Date.now());
      const span = left.length ? `${hm(left[0])}–${hm(new Date(left[left.length - 1].getTime() + step))}` : c.none;
      const top = cv.soc_known && cv.soc != null
        ? `<div class="big">${this._n(cv.soc, 0)}<small> %</small></div><div class="evb" style="margin-top:8px"><span style="width:${cv.soc}%"></span><i style="left:${cv.target}%"></i></div>`
        : `<div class="big" style="font-size:20px">${esc(state)}</div>`;
      return `<div class="${inline ? "sec" : "pad"}"><div class="eyebrow">${ic("car")} ${esc(cv.car?.guest ? guestName(this._hass) : cv.car?.name || cv.name || t.car + " " + cv.n)}<span>${cv.soc_known && cv.soc != null ? esc(state) : (cv.session_kwh ?? cv.charge?.kwh) != null ? `${this._n(cv.session_kwh ?? cv.charge?.kwh, 1)} kWh` : ""}${cv.ready ? ` · ${esc(c.ready.replace("{t}", String(cv.ready).slice(0, 5)))}` : ""}</span></div>
        ${top}
        ${cv.plug ? `<div class="eyebrow" style="margin-top:12px">${c.hours}<span>${esc(span)}</span></div>` : ""}
        ${this._carSel(cv.n)}
        ${now ? `<div class="ctl"><b>${t.chargeNow}</b><button class="tg ${h.states[now].state === "on" ? "on" : ""}" data-sw="${now}"></button></div>` : ""}
        ${ready ? `<div class="ctl"><b>${t.readyAt}</b><input type="time" data-ttime="${ready}" value="${esc(String(h.states[ready].state || "").slice(0, 5))}"></div>` : ""}
        ${to ? `<div class="ctl"><b>${t.evs.to}</b><span class="seg">${[70, 80, 90, 100].map((v) => `<button data-to="${to}" data-v="${v}" class="${!cv.trip && cv.everyday === v ? "on" : ""}">${v}</button>`).join("")}</span></div>` : ""}
        ${trip ? `<div class="ctl"><b>${t.evs.trip}</b><button class="tg ${cv.trip ? "on" : ""}" data-sw="${trip}"></button></div>` : ""}
        ${most ? `<div class="ctl"><b>${t.atMost}</b><span class="rg"><input type="range" min="0" max="100" value="${h.states[most].state}" data-num="${most}" data-lbl="capv${cv.n}"><i id="capv${cv.n}">${this._n(this._num(most), 0)} kWh</i></span></div>` : ""}
      </div>`;
    }).join("");
  }
  _evSoc(ev) {
    // The car's level with the target as a mark; the target and the trip through Energy Pilot's own entities.
    const E = this.t.evs, h = this._hass, ids = Object.keys(h.states);
    const to = ids.find((x) => x.startsWith("number.") && x.endsWith("charge_to")), trip = ids.find((x) => x.startsWith("switch.") && x.endsWith("next_trip"));
    const soc = ev.soc;
    return `<div class="ctl"><b>${E.soc}</b><span style="font-size:20px;font-weight:700">${soc != null ? this._n(soc, 0) : "–"}<small style="font-size:12px"> %</small></span></div>
      <div class="evb"><span style="width:${soc ?? 0}%"></span><i style="left:${ev.target}%"></i></div>
      ${to ? `<div class="ctl"><b>${E.to}</b><span class="seg">${[70, 80, 90, 100].map((v) => `<button data-to="${to}" data-v="${v}" class="${!ev.trip && ev.everyday === v ? "on" : ""}">${v}</button>`).join("")}</span></div>` : ""}
      ${trip ? `<div class="ctl"><b>${E.trip}</b><button class="tg ${ev.trip ? "on" : ""}" data-sw="${trip}"></button></div>` : ""}`;
  }
  _planHtml(inline = false) {
    const a = this._hass.states[SENSOR].attributes, t = this.t, hrs = (a.plan || []).filter((h) => h.price != null || h.sun != null);
    if (!hrs.length) return "";
    const W = 18, H = 150, top = 10, bot = 22, width = hrs.length * W, y0 = H - bot, ph = H - top - bot;
    const pmin = Math.min(0, a.price_min ?? 0), pmax = (a.price_max || 1) * 1.08, emax = Math.max(1, ...hrs.map((h) => Math.max(h.sun || 0, h.house || 0))) * 1.15;
    const now = new Date(), col = (p) => { const x = (p - a.price_min) / Math.max(0.01, a.price_max - a.price_min); return `hsl(${Math.round(150 - 150 * x)} 70% ${x > .66 ? 60 : 52}%)`; };
    let ni = -1;
    // the cars by name and each in its own colour (#274, report 20261228): the first charger's car (its own name, else
    // its level's device - "Polestar 4") and the extra chargers' - the same colours as the app's plan
    const carName = (p) => (p === "car" ? (a.ev?.car?.guest ? guestName(this._hass) : a.ev?.car?.name || a.ev?.name)
      : (a.cars || [])[Number(String(p).slice(3)) - 2]?.car?.guest ? guestName(this._hass) : (a.cars || [])[Number(String(p).slice(3)) - 2]?.name) || "";
    const parts = [...new Set(hrs.flatMap((h) => Object.keys(h.car_by || {}).filter((k) => h.car_by[k] > 0)))]
      .sort((x, y) => (x === "car" ? -1 : y === "car" ? 1 : x.localeCompare(y, undefined, { numeric: true })));
    const CAR_COLS = ["var(--car)", "#fb923c", "#2dd4bf", "#a3e635"];
    const carCol = (p) => CAR_COLS[Math.max(0, parts.indexOf(p)) % CAR_COLS.length];
    const carBar = (h, i) => {
      const ps = parts.filter((p) => (h.car_by || {})[p] > 0);
      if (!ps.length) return h.car ? `<rect x="${i * W + 4}" y="${y0 + 8}" width="${W - 8}" height="3" rx="1.5" fill="var(--car)"/>` : "";
      const w = (W - 8) / ps.length;
      return ps.map((p, k) => `<rect x="${i * W + 4 + k * w}" y="${y0 + 8}" width="${w - (k < ps.length - 1 ? 1 : 0)}" height="3" rx="1.5" fill="${carCol(p)}"/>`).join("");
    };
    const bars = hrs.map((h, i) => {
      const d = new Date(h.t), bh = h.price != null ? ((h.price - pmin) / (pmax - pmin)) * ph : 0, cur = d.getHours() === now.getHours() && d.getDate() === now.getDate();
      if (cur) ni = i;
      return `${h.price != null ? qBars(h, i * W + 4, W - 8, y0, (p) => ((p - pmin) / (pmax - pmin)) * ph, (p) => `rx="${h.q ? 1.5 : 2.5}" fill="${col(p)}" opacity="${d < now && !cur ? .25 : .85}"`) : ""}
        ${h.charge ? `<rect x="${i * W + 4}" y="${y0 + 3}" width="${W - 8}" height="3" rx="1.5" fill="var(--batt)"/>` : ""}
        ${h.export ? `<rect x="${i * W + 4}" y="${y0 + 3}" width="${W - 8}" height="3" rx="1.5" fill="var(--grid)"/>` : ""}
        ${carBar(h, i)}
        ${d.getHours() % 6 === 0 ? `<text class="ax" x="${i * W + W / 2}" y="${H - 3}">${String(d.getHours()).padStart(2, "0")}</text>` : ""}
        ${d.getHours() === 0 && i ? `<line x1="${i * W}" x2="${i * W}" y1="${top}" y2="${y0}" class="day"/>` : ""}`;
    }).join("");
    const pts = (k) => hrs.map((h, i) => h[k] != null ? `${(i * W + W / 2).toFixed(1)},${(y0 - (h[k] / emax) * ph).toFixed(1)}` : null).filter(Boolean);
    const soc = hrs.map((h, i) => h.soc != null ? `${(i * W + W / 2).toFixed(1)},${(y0 - (h.soc / 100) * ph).toFixed(1)}` : null).filter(Boolean);
    const L = t.leg, dot = (c, x) => `<span><i style="background:${c}"></i>${x}</span>`;
    this._planTip = hrs.map((h) => ({ t: h.t, price: h.price, q: h.q, charge: h.charge, export: h.export,
      cars: Object.keys(h.car_by || {}).filter((k) => h.car_by[k] > 0).map(carName).filter(Boolean), car: !!h.car }));
    const legend = `<div class="lg">${dot("linear-gradient(90deg,hsl(150 70% 52%),hsl(0 70% 60%))", L.price)}${dot("var(--sun)", L.sun)}${dot("var(--ep-house)", L.house)}${soc.length > 1 ? dot("var(--batt)", L.soc) : ""}${parts.length ? parts.map((p) => dot(carCol(p), esc(carName(p) || L.car))).join("") : hrs.some((h) => h.car) ? dot("var(--car)", L.car) : ""}${hrs.some((h) => h.export) ? dot("var(--grid)", L.export) : ""}</div>`;
    const sun = pts("sun"), house = pts("house"), nx = ni >= 0 ? ni * W + (now.getMinutes() / 60) * W : null;
    const ck = CHEAP_T[lang(this._hass)] || CHEAP_T.en, today = new Date().toDateString();
    const cheap = (a.cheapest || []).slice(0, 3).map((c) => new Date(c)).sort((x, y) => x - y);
    const cday = cheap.length ? (cheap.every((d) => d.toDateString() === today) ? ck[1] : cheap.every((d) => d.toDateString() !== today) ? ck[2] : "") : "";
    const cprices = cheap.map((d) => hrs.find((h) => new Date(h.t).getTime() === d.getTime())?.price).filter((x) => x != null);
    const crange = cprices.length ? ` (${this._n(Math.min(...cprices), 2)}${Math.max(...cprices) - Math.min(...cprices) > 0.005 ? "–" + this._n(Math.max(...cprices), 2) : ""})` : "";
    const cheapTxt = cheap.length ? `${ck[0]}${cday ? " " + cday : ""}: ${cheap.map((d) => String(d.getHours()).padStart(2, "0")).join(" · ")}${crange}` : "";
    const pn = this._priceNow();
    const nowRow = pn ? `<div class="pnow"><i style="background:${pn.col};color:${pn.col}"></i><b style="color:${pn.col}">${this._n(pn.v, 2)}</b><span>${pn.unit ? esc(pn.unit) + " · " : ""}${esc(ck[3])}</span></div>` : "";
    return `<div class="${inline ? "sec" : "pad"}"><div class="eyebrow">${t.plan}<span>${esc(cheapTxt)}</span></div>${nowRow}
      <div class="pw"><svg width="${width}" height="${H}" viewBox="0 0 ${width} ${H}"><defs><linearGradient id="s${this._uid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#f5b544" stop-opacity=".35"/><stop offset="1" stop-color="#f5b544" stop-opacity="0"/></linearGradient></defs>
        ${bars}${sun.length > 1 ? `<polygon points="${sun[0].split(",")[0]},${y0} ${sun.join(" ")} ${sun[sun.length - 1].split(",")[0]},${y0}" fill="url(#s${this._uid})"/><polyline points="${sun.join(" ")}" fill="none" stroke="#f5b544" stroke-width="1.8"/>` : ""}
        ${house.length > 1 ? `<polyline points="${house.join(" ")}" fill="none" stroke="var(--ep-house)" stroke-width="1.4" stroke-dasharray="4 3" opacity=".8"/>` : ""}
        ${soc.length > 1 ? `<polyline points="${soc.join(" ")}" fill="none" stroke="var(--batt)" stroke-width="2.2" stroke-linejoin="round"/>` : ""}
        ${nx != null ? `<line x1="${nx}" x2="${nx}" y1="2" y2="${y0}" stroke="var(--primary-text-color)" stroke-width="1.3"/>` : ""}
        ${hrs.map((h, i) => `<rect class="hit" data-ph="${i}" x="${i * W}" y="0" width="${W}" height="${H}" fill="transparent"/>`).join("")}</svg><div class="ptip" hidden></div></div>${legend}</div>`;
  }

  _wire() {
    const r = this.shadowRoot, h = this._hass;
    r.querySelectorAll("[data-toggle]").forEach((b) => b.onclick = () => { const on = !b.classList.contains("on"); b.classList.toggle("on", on); h.callService("input_boolean", on ? "turn_on" : "turn_off", { entity_id: b.dataset.toggle }); });
    r.querySelectorAll("[data-to]").forEach((b) => b.onclick = () => h.callService("number", "set_value", { entity_id: b.dataset.to, value: Number(b.dataset.v) }));
    r.querySelectorAll("[data-sw]").forEach((b) => b.onclick = () => { const on = !b.classList.contains("on"); b.classList.toggle("on", on); h.callService("switch", on ? "turn_on" : "turn_off", { entity_id: b.dataset.sw }); });
    r.querySelectorAll("[data-sel]").forEach((i) => i.onchange = () => h.callService("select", "select_option", { entity_id: i.dataset.sel, option: i.value }));
    r.querySelectorAll("[data-awaydate]").forEach((i) => i.onchange = () => i.value && h.callService("date", "set_value", { entity_id: i.dataset.awaydate, date: i.value }));
    r.querySelectorAll("[data-ttime]").forEach((i) => i.onchange = () => h.callService("time", "set_value", { entity_id: i.dataset.ttime, time: i.value + ":00" }));
    r.querySelectorAll("[data-num]").forEach((i) => { i.oninput = () => (r.getElementById(i.dataset.lbl).textContent = `${i.value} kWh`); i.onchange = () => h.callService("number", "set_value", { entity_id: i.dataset.num, value: Number(i.value) }); });
    r.querySelectorAll("[data-time]").forEach((i) => i.onchange = () => h.callService("input_datetime", "set_datetime", { entity_id: i.dataset.time, time: i.value + ":00" }));
    r.querySelectorAll("[data-cap]").forEach((i) => { i.oninput = () => (r.getElementById("capv").textContent = `${i.value} kWh`); i.onchange = () => h.callService("input_number", "set_value", { entity_id: i.dataset.cap, value: Number(i.value) }); });
    // The plan opens at the time now, not at midnight. The card is often drawn before Home Assistant shows it
    // (no width yet), so it waits until it has one.
    const toNow = (tries = 0) => {
      const pw = r.querySelector(".pw"), nl = pw?.querySelector("line[stroke-width='1.3']");
      if (!pw || !nl) return;
      if (!pw.clientWidth) { if (tries < 40) setTimeout(() => toNow(tries + 1), 150); return; }
      const svg = pw.querySelector("svg"), vb = svg?.viewBox?.baseVal, scale = vb && vb.width ? svg.getBoundingClientRect().width / vb.width : 1;
      pw.scrollLeft = Math.max(0, Number(nl.getAttribute("x1")) * scale - pw.clientWidth / 3);
    };
    requestAnimationFrame(() => toNow());
    // A tap or the mouse on an hour: its time, its price (the quarter's when it has quarters) and what the plan does
    const tip = r.querySelector(".ptip"), pwEl = r.querySelector(".pw");
    if (tip && pwEl) {
      const ck = CHEAP_T[lang(h)] || CHEAP_T.en, L = this.t.leg;
      const show = (el) => {
        const x = (this._planTip || [])[Number(el.dataset.ph)];
        if (!x) return;
        const d = new Date(x.t), hh = String(d.getHours()).padStart(2, "0");
        const what = [...x.cars.map((n) => `${n} ${ck[4]}`), ...(x.car && !x.cars.length ? [L.car] : []),
          ...(x.charge ? [ck[5]] : []), ...(x.export ? [L.export] : [])];
        const unit = this._priceNow()?.unit || "";
        tip.innerHTML = `<b>${hh}:00</b>${x.price != null ? ` · <b>${this._n(x.price, 2)}</b> ${esc(unit)}` : ""}${what.length ? `<br>${esc(what.join(" · "))}` : ""}`;
        tip.hidden = false;
        const box = pwEl.getBoundingClientRect(), b = el.getBoundingClientRect();
        const sl = pwEl.scrollLeft;  // (the box lives in the scrolled strip: kept inside what is seen)
        tip.style.left = `${Math.max(sl + 4, Math.min(sl + box.width - tip.offsetWidth - 4, b.left - box.left + sl + b.width / 2 - tip.offsetWidth / 2))}px`;
      };
      pwEl.querySelectorAll(".hit").forEach((el) => { el.onpointerenter = () => show(el); el.onclick = () => show(el); });
      pwEl.onpointerleave = (e) => { if (e.pointerType === "mouse") tip.hidden = true; };
    }
  }
}

const CSS = `.muted2{opacity:.7;font-size:13px;margin:6px 0 10px}.chips2{display:flex;gap:8px;flex-wrap:wrap}.chipx{display:inline-flex;gap:6px;align-items:center;padding:6px 10px;border-radius:999px;background:color-mix(in srgb,currentColor 8%,transparent);font-size:13px}

  :host { display:block; --ep-house: var(--primary-text-color); --house: var(--primary-text-color); --sun:#f5b544; --batt:#a78bfa; --grid:#6ea8fe; --car:#f472b6; }
  .lane { fill:none; stroke-width:1.2; stroke-opacity:.18; }
  .node .halo { fill:var(--nc); opacity:0; } .node.on .halo { animation:halo 3s ease-in-out infinite; }
  @keyframes halo { 0%,100% { opacity:.05; r:36px; } 50% { opacity:.16; r:42px; } }
  .spin { animation:spin 18s linear infinite; transform-origin:12px 12px; } @keyframes spin { to { transform:rotate(360deg); } }
  ha-card { overflow:hidden; padding:4px 0; }
  .title { font-size:16px; font-weight:600; padding:12px 16px 0; }
  .ic { stroke:currentColor; fill:none; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; vertical-align:-3px; }
  .pwrap { position:relative; container-type:inline-size; }
  .pnow { display:flex; align-items:baseline; gap:6px; margin:2px 0 6px; } .pnow i { width:7px; height:7px; border-radius:50%; box-shadow:0 0 8px currentColor; align-self:center; }
  .pnow b { font-size:20px; font-weight:750; font-variant-numeric:tabular-nums; } .pnow span { font-size:12px; color:var(--secondary-text-color); }
  .pw { position:relative; } .pw .hit { cursor:pointer; }
  .ptip { position:absolute; top:6px; z-index:3; pointer-events:none; padding:6px 9px; border-radius:10px; background:var(--card-background-color, #1c1f26);
    border:1px solid var(--divider-color, rgba(127,127,127,.3)); box-shadow:0 4px 14px rgba(0,0,0,.25); font-size:12px; line-height:1.35; white-space:nowrap; }
  .ptip b { font-variant-numeric:tabular-nums; }
  .ptag { position:absolute; top:clamp(8px, 3cqw, 12px); left:clamp(10px, 3.5cqw, 14px); z-index:2; pointer-events:none; line-height:1.1; }
  .ptag .ptl { display:flex; align-items:center; gap:6px; font-size:clamp(9px, 2.7cqw, 10.5px); font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:var(--secondary-text-color); }
  .ptag .ptl i { width:7px; height:7px; border-radius:50%; box-shadow:0 0 8px currentColor; }
  .ptag.pk { left:auto; right:clamp(10px, 3.5cqw, 14px); text-align:right; } .ptag.pk .ptl, .ptag.pk .ptv { justify-content:flex-end; }
  .ptag .ptv { margin-top:4px; display:flex; align-items:baseline; gap:4px; } .ptag .ptv b { font-size:clamp(17px, 6.2cqw, 24px); font-weight:750; font-variant-numeric:tabular-nums; }
  .ptag .ptv span { font-size:clamp(10px, 3cqw, 12px); font-weight:600; color:var(--secondary-text-color); }
  .flow { padding:8px 10px 0; position:relative; overflow:hidden; } .flow svg.dia { width:100%; height:auto; display:block; overflow:visible; position:relative; }
  .flow > svg.scene { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; }
  .sc-twinkle { animation:sctw 3.2s ease-in-out infinite; } @keyframes sctw { 50% { opacity:.25; } }
  .sc-breathe { animation:scbr 4s ease-in-out infinite; } @keyframes scbr { 50% { opacity:.12; } }
  .sc-fall { animation:scfall 12s linear infinite; } @keyframes scfall { from { transform:translate(0,0) rotate(var(--r,0deg)); } to { transform:translate(30px,420px) rotate(calc(var(--r,0deg) + 200deg)); } }
  .sc-rain { animation:scrain 1.1s linear infinite; } @keyframes scrain { to { transform:translate(-14px,390px); } }
  /* rain and snow over the scene (weatherFx / ep-weather): one canvas, like Dash Pilot's */
  .flow > .scfx { position:absolute; inset:0; pointer-events:none; overflow:hidden; display:block; }
  .sc-rise { animation:scrise 9s ease-out infinite; } @keyframes scrise { from { transform:translate(0,0); opacity:.8; } to { transform:translate(18px,-300px); opacity:0; } }
  .sc-float { animation:scfl 12s ease-in-out infinite alternate; } @keyframes scfl { to { transform:translate(22px,-16px); } }
  .sc-drift { animation:scdr 30s ease-in-out infinite alternate; } @keyframes scdr { to { transform:translateX(40px); } }
  .sc-burst { animation:scbu 2.8s ease-out infinite; opacity:0; } @keyframes scbu { 0% { transform:scale(.1); opacity:0; } 12% { opacity:1; } 70% { transform:scale(1); opacity:.8; } 100% { transform:scale(1.1); opacity:0; } }
  .sc-flash { opacity:0; animation:scfla 9s linear infinite; } @keyframes scfla { 0%,93%,100% { opacity:0; } 94% { opacity:.4; } 96% { opacity:.25; } }
  @media (prefers-reduced-motion: reduce) { .sc-twinkle, .sc-breathe, .sc-fall, .sc-rain, .sc-rise, .sc-float, .sc-drift, .sc-burst, .sc-flash { animation:none !important; } .sc-burst { opacity:.8; } }
  .nbg { fill:var(--secondary-background-color, rgba(127,127,127,.12)); }
  .val { font:650 17px var(--paper-font-body1_-_font-family, system-ui); fill:var(--primary-text-color); text-anchor:middle; letter-spacing:-.02em; }
  .unit { font-size:11px; font-weight:500; fill:var(--secondary-text-color); }
  .cap { font:600 10.5px system-ui; fill:var(--secondary-text-color); text-anchor:middle; letter-spacing:.08em; }
  .base { fill:none; stroke:var(--divider-color, rgba(127,127,127,.25)); stroke-width:1.5; }
  .beam { fill:none; stroke-width:2.2; stroke-linecap:round; stroke-dasharray:14 46; animation:beam var(--d) linear infinite; }
  .beam.rev { animation-direction:reverse; } @keyframes beam { to { stroke-dashoffset:-60; } }
  .status { display:flex; gap:12px; align-items:center; margin:6px 16px 4px; padding:12px; border-radius:14px; background:color-mix(in srgb, var(--c) 10%, transparent); }
  .sic { width:34px; height:34px; border-radius:10px; display:grid; place-items:center; color:var(--c); background:color-mix(in srgb, var(--c) 16%, transparent); flex:none; }
  .status b { display:block; font-weight:600; } .status span { font-size:13px; color:var(--secondary-text-color); }
  .pad { padding:14px 16px; } .sec { padding:14px 16px; border-top:1px solid var(--divider-color); margin-top:6px; }
  .saveline { display:flex; align-items:center; gap:8px; padding:10px 12px; border-radius:12px; background:color-mix(in srgb, #3ddc97 10%, transparent); color:var(--primary-text-color); }
  .saveline svg { color:#3ddc97; } .saveline span { flex:1; color:var(--secondary-text-color); font-size:13px; } .saveline b { font-size:16px; color:#3ddc97; font-variant-numeric:tabular-nums; }
  .bigsave { font-size:38px; font-weight:750; color:#3ddc97; letter-spacing:-.02em; margin:4px 0 12px; font-variant-numeric:tabular-nums; }
  .stiles { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
  .stiles.three { grid-template-columns:repeat(auto-fit, minmax(90px, 1fr)); }
  .billnow { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 14px; border-radius:14px; background:color-mix(in srgb, var(--c) 16%, transparent); border:1px solid color-mix(in srgb, var(--c) 45%, transparent); }
  .billnow span { display:block; font-size:12px; color:var(--secondary-text-color); } .billnow b { font-size:26px; font-weight:750; font-variant-numeric:tabular-nums; }
  .billnow em { font-style:normal; font-weight:650; color:var(--c); text-align:right; font-size:14px; }
  .billrow { display:flex; justify-content:space-between; align-items:baseline; padding:6px 0; } .billrow span { color:var(--secondary-text-color); } .billrow b { font-variant-numeric:tabular-nums; }
  .billrow small { font-weight:500; color:var(--secondary-text-color); } .billrow.big { border-top:1px solid var(--divider-color); margin-top:4px; padding-top:10px; } .billrow.big b { font-size:20px; }
  .stile { padding:10px 12px; border-radius:12px; background:var(--secondary-background-color, rgba(127,127,127,.12)); }
  .stile span { display:block; font-size:12px; color:var(--secondary-text-color); } .stile b { font-size:15px; font-variant-numeric:tabular-nums; }
  .eyebrow { display:flex; align-items:center; gap:6px; font-size:11px; font-weight:650; text-transform:uppercase; letter-spacing:.09em; color:var(--secondary-text-color); margin-bottom:8px; }
  .eyebrow span { margin-left:auto; letter-spacing:.02em; text-transform:none; font-weight:600; }
  .big { font-size:28px; font-weight:650; letter-spacing:-.03em; } .big small { font-size:13px; color:var(--secondary-text-color); font-weight:500; }
  .big em { font-style:normal; font-size:13px; font-weight:500; color:var(--secondary-text-color); margin-left:8px; letter-spacing:0; }
  .rt { margin-top:10px; font-size:13px; color:var(--secondary-text-color); line-height:1.35; } .rt b { color:var(--primary-text-color); font-weight:600; }
  .rt.st { margin-top:6px; padding:7px 10px; border-radius:10px; background:color-mix(in srgb, var(--warning-color, #f5a623) 14%, transparent); color:var(--primary-text-color); }
  .bar { height:4px; border-radius:2px; background:var(--secondary-background-color); margin-top:10px; overflow:hidden; } .bar span { display:block; height:100%; background:#a78bfa; border-radius:2px; transition:width 1s; }
  .ctl input[type=date] { font:inherit; font-size:14px; color:var(--primary-text-color); background:var(--secondary-background-color, rgba(127,127,127,.15)); border:1px solid var(--divider-color); border-radius:9px; padding:6px 8px; }
  .ctl { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:10px 0 0; margin-top:10px; border-top:1px solid var(--divider-color); }
  .ctl b { font-weight:600; font-size:14px; }
  .tg { width:46px; height:28px; border-radius:14px; border:0; background:var(--dp-off, var(--disabled-color, #bbb)); position:relative; cursor:pointer; flex:none; }
  .tg::after { content:""; position:absolute; top:2px; left:2px; width:24px; height:24px; border-radius:50%; background:#fff; transition:.2s; box-shadow:0 1px 3px rgba(0,0,0,.3); }
  .tg.on { background:var(--dp-accent, #f472b6); } .tg.on::after { left:20px; }
  /* a dashboard's design (Dash Pilot) or the HA theme, never a white box on a dark card */
  .ctl select { font:inherit; font-size:14px; color:var(--primary-text-color); background:var(--dp-field, var(--secondary-background-color, transparent));
    border:1px solid var(--divider-color, rgba(127,127,127,.3)); border-radius:var(--dp-radius-s, 10px); padding:6px 10px; }
  .ctl select option { color:initial; }
  input.mactime { width:4.6em; text-align:center; }
  input[type=time], input.mactime { font:600 16px system-ui; color:var(--primary-text-color); background:var(--secondary-background-color); border:0; border-radius:10px; padding:6px 8px; }
  .rg { display:flex; align-items:center; gap:10px; flex:1; max-width:60%; } .rg input { flex:1; accent-color:var(--dp-accent, #f472b6); } .rg i { font-style:normal; font-weight:600; min-width:56px; text-align:right; font-size:14px; }
  .evb { position:relative; height:7px; border-radius:5px; background:var(--secondary-background-color, rgba(127,127,127,.2)); margin:2px 0 10px; } .evb span { position:absolute; inset:0 auto 0 0; border-radius:5px; background:var(--car); }
  .evb i { position:absolute; top:-4px; width:2px; height:15px; margin-left:-1px; background:var(--primary-text-color); }
  .seg { display:inline-flex; gap:2px; background:var(--secondary-background-color, rgba(127,127,127,.15)); border-radius:9px; padding:2px; } .seg button { border:0; background:transparent; color:var(--secondary-text-color); padding:5px 8px; border-radius:7px; font:inherit; font-size:12px; font-weight:600; cursor:pointer; } .seg button.on { background:var(--primary-color, #03a9f4); color:var(--text-primary-color, #fff); }
  .lg { display:flex; flex-wrap:wrap; gap:4px 12px; margin-top:8px; font-size:11px; color:var(--secondary-text-color); } .lg span { display:flex; align-items:center; gap:5px; } .lg i { width:10px; height:3px; border-radius:2px; display:inline-block; }
  .pw { overflow-x:auto; scrollbar-width:none; margin:0 -16px; padding:0 16px; } .pw::-webkit-scrollbar { display:none; }
  .ax { font:500 10px system-ui; fill:var(--secondary-text-color); text-anchor:middle; } .day { stroke:var(--divider-color); stroke-dasharray:2 4; }
  .empty { display:flex; gap:10px; align-items:center; padding:20px; color:var(--secondary-text-color); }
  @media (prefers-reduced-motion: reduce) { .beam { animation:none; } }
`;

// A car not on the list (#352): shown as a guest, in the card's language
const GUEST_T = { da: "Gæst", en: "Guest", de: "Gast", nl: "Gast", fr: "Invité", sv: "Gäst", nb: "Gjest", it: "Ospite", pl: "Gość" };
const guestName = (h) => GUEST_T[lang(h)] || GUEST_T.en;
const VIS_T = { da: ["Vis bil", "Alle biler"], en: ["Show car", "All cars"], de: ["Auto zeigen", "Alle Autos"], nl: ["Auto tonen", "Alle auto's"],
  sv: ["Visa bil", "Alla bilar"], nb: ["Vis bil", "Alle biler"], fr: ["Voiture", "Toutes"], it: ["Auto", "Tutte"], pl: ["Auto", "Wszystkie"] };
class EnergipilotCardEditor extends HTMLElement {
  setConfig(c) { this._config = c || {}; this._render(); }
  set hass(h) { this._hass = h; this._render(); }
  _render() {
    if (!this._hass || !this._config) return;
    const t = TX[lang(this._hass)];
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (e) => {
        const config = { ...e.detail.value }; Object.keys(config).forEach((k) => (config[k] === "" || config[k] == null) && delete config[k]);
        this._config = config;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    const [designLabel, ...designLabels] = DESIGN_T[language(this._hass)] || DESIGN_T.en;
    const VB = VIS_T[lang(this._hass)] || VIS_T.en, choices = this._hass.states[SENSOR]?.attributes?.ev?.car?.choices || [];
    this._form.computeLabel = (s) => ({ view: t.view, title: t.title, design: designLabel, price: (PTAG_T[lang(this._hass)] || PTAG_T.en)[1], car: VB[0] })[s.name];
    this._form.hass = this._hass;
    this._form.data = { view: "overview", design: "standard", price: true, ...this._config };
    this._form.schema = [
      { name: "view", selector: { select: { mode: "list", options: Object.entries({ ...t.views, savings: (SAVE_T[lang(this._hass)] || SAVE_T.en).view, status: (STAT_T[lang(this._hass)] || STAT_T.en).view, bill: (BILL_T[lang(this._hass)] || BILL_T.en).view }).map(([value, label]) => ({ value, label })) } } },
      { name: "design", selector: { select: { mode: "list", options: DESIGN_KEYS.map((value, i) => ({ value, label: designLabels[i] })) } } },
      { name: "price", selector: { boolean: {} } },
      ...(this._config.view === "car" && choices.length > 1 ? [{ name: "car", selector: { select: { mode: "dropdown",
        options: [{ value: "", label: VB[1] }, ...choices.map((c) => ({ value: c.id, label: c.name || c.id }))] } } }] : []),
      { name: "title", selector: { text: {} } },
    ];
  }
}

if (!customElements.get("energipilot-card")) {
  customElements.define("energipilot-card", EnergipilotCard);
  customElements.define("energipilot-card-editor", EnergipilotCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "energipilot-card", name: "Energy Pilot", preview: true,
    description: "Energy flow, today's plan, the car and the battery - only what you have." });
}
