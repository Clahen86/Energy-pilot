# Inverter and battery catalogue

Made from Energy Pilot's own inverter profiles (`training/compat.py`) – every profile the app can pick, what it can tell the battery, and what to know.

✅ runs in real use · 🧪 built from the integration's own code, waiting for someone with the hardware – run **Test your system** in the app first. How many homes passed the test with your profile is shown in the app under **Control**.

| | Inverter / battery | Home Assistant integration | Keep | Charge | Sell | Good to know |
|---|---|---|---|---|---|---|
| ✅ | Alpha ESS (cloud) | – | ✓ | ✓ | – |  |
| ✅ | Deye (ESPHome, local Modbus) | – | ✓ | ✓ | ✓ |  |
| ✅ | Deye (Solarman) | – | ✓ | ✓ | ✓ |  |
| ✅ | EcoFlow PowerStream | ecoflow_cloud | ✓ | ✓ | ✓ | no charging from the grid |
| ✅ | Fox ESS (Modbus) | – | ✓ | ✓ | ✓ |  |
| ✅ | GoodWe (ET/EH/BT/BH) | – | ✓ | ✓ | ✓ |  |
| ✅ | Growatt (SPH/SPA) | solar_assistant | ✓ | ✓ | ✓ |  |
| ✅ | Huawei SUN2000 / LUNA2000 | – | ✓ | ✓ | ✓ |  |
| ✅ | Kostal Plenticore (Modbus) | – | ✓ | ✓ | ✓ |  |
| ✅ | Marstek Venus | – | ✓ | ✓ | ✓ |  |
| ✅ | Sofar (Solarman) | – | ✓ | ✓ | ✓ |  |
| ✅ | SolaX (Modbus) | – | ✓ | ✓ | ✓ | the floor is written to flash only when it changes |
| ✅ | SolPlanet / AISWEI (local API) | solplanet | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| ✅ | Victron (ESS) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| ✅ | Victron (Home Assistant's Victron GX) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Alpha ESS (Modbus TCP, hillviewlodge package) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Alpha ESS (Modbus, ha-alphaess-modbus) | alphaess_modbus | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Anker SOLIX (official, Modbus) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Anker SOLIX (Solarbank) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Canadian Solar EP Cube (cloud) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Deye / Sunsynk (Sunsynk add-on) | – | ✓ | ✓ | – |  |
| 🧪 | E3DC (RSCP) | – | ✓ | ✓ | ✓ |  |
| 🧪 | EcoFlow PowerOcean (ef_powerocean_tcpmodbus) | ef_powerocean_tcpmodbus | ✓ | ✓ | ✓ |  |
| 🧪 | EcoFlow PowerOcean (local Modbus) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | EcoFlow STREAM (EcoFlow's local integration) | ha_ecoflow_official | ✓ | ✓ | ✓ |  |
| 🧪 | EG4 (EG4 Web Monitor) | eg4_web_monitor | ✓ | ✓ | ✓ | hold up to 90 % |
| 🧪 | Emaldo (cloud) | emaldo | ✓ | ✓ | – | orders sent again on time (the inverter forgets them) |
| 🧪 | Enphase IQ Battery (Envoy) | – | ✓ | ✓ | – |  |
| 🧪 | Ferroamp EnergyHub | ferroamp | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Fox ESS (cloud) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Fronius GEN24 (Modbus control) | fronius | ✓ | ✓ | ✓ |  |
| 🧪 | GivEnergy (GivEnergy Local) | – | ✓ | ✓ | ✓ |  |
| 🧪 | GivEnergy (GivTCP) | – | ✓ | ✓ | ✓ |  |
| 🧪 | GoodWe EMS (experimental integration) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Growatt (cloud, growatt_server) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Growatt (MIN/MOD TL-XH) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Growatt (SolaX Modbus, VPP) | solax_modbus | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Growatt TL-XH (SolaX Modbus) | solax_modbus | ✓ | ✓ | – |  |
| 🧪 | Growatt WIT (Growatt Modbus, VPP) | growatt_modbus | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them); the floor is written to flash only when it changes |
| 🧪 | Hanchu ESS (hanchuess) | hanchuess | ✓ | ✓ | ✓ |  |
| 🧪 | HomeWizard Plug-In Battery | homewizard | ✓ | ✓ | – |  |
| 🧪 | Indevolt | indevolt | ✓ | ✓ | ✓ |  |
| 🧪 | Luxpower (LuxPython) | – | ✓ | ✓ | ✓ | hold up to 90 % |
| 🧪 | Luxpower (lxp_modbus) | – | ✓ | ✓ | ✓ | hold up to 90 % |
| 🧪 | Luxpower / EG4 (MonitorMySolar) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Marstek Venus (local API) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Marstek Venus (local API, jaapp) | marstek_local_api | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Megarevo (SolarAssistant) | – | ✓ | ✓ | – | no charging from the grid |
| 🧪 | myenergi libbi | – | ✓ | ✓ | ✓ |  |
| 🧪 | Off-grid inverter (Growatt SPF / SRNE / Voltronic, ESPHome) | – | ✓ | ✓ | – |  |
| 🧪 | Sigenergy (local Modbus) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Sigenergy (sigenergy2mqtt) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Sofar (SolaX Modbus) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Sofar ME 3000-SP / HYD-ES / ZCS 3000SP (Solarman) | – | ✓ | ✓ | – |  |
| 🧪 | SolarEdge (Modbus Multi) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | SolaX Gen2/Gen3 (Modbus) | solax_modbus | ✓ | ✓ | ✓ |  |
| 🧪 | SolaX Gen4+ (Modbus, remote control) | – | ✓ | ✓ | ✓ | chosen by hand; orders sent again on time (the inverter forgets them) |
| 🧪 | Solinteg (SolaX Modbus) | solax_modbus | ✓ | ✓ | ✓ |  |
| 🧪 | Solis (Solis Modbus) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Solis (SolisCloud) | solis | ✓ | ✓ | ✓ |  |
| 🧪 | Solis before FB00 (SolaX Modbus) | – | ✓ | ✓ | ✓ | orders sent again on time (the inverter forgets them) |
| 🧪 | Solis FB00+ (SolaX Modbus) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Sungrow (Modbus) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Sungrow (sungrow-hass) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Tesla Powerwall (Teslemetry / Fleet) | – | ✓ | ✓ | – | steered through another system |
| 🧪 | Voltronic/Axpert (docker-voltronic MQTT) | – | ✓ | ✓ | – |  |
| 🧪 | Zendure SolarFlow (local: force mode) | – | ✓ | ✓ | ✓ |  |
| 🧪 | Zendure SolarFlow/Hyper (Zendure RestAPI) | zendure_restapi | ✓ | ✓ | ✓ |  |
| 🧪 | Zendure SolarFlow/Hyper (Zendure-HA) | – | ✓ | ✓ | ✓ |  |

Missing yours? Any inverter whose controls are in Home Assistant can be set up by hand under Settings → Battery → *Your own controls*, and shared with one tap so the next owner gets it ready-made.
