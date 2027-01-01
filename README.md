# EV Charging Log for Home Assistant

EV Charging Log keeps a record of every home charge of an electric car and works out what the car really uses per 100 km: energy, CO2 and cost, measured at the wall. It works with any charger that gives Home Assistant the sensors listed below, and it needs no connection to the car. The km and the battery % are asked on your phone.

Made by the [Sustainable Power Systems Lab (SPS-L)](https://sps-lab.org).

![The EV charging page with example data](docs/images/page.png)

## What it does

- **Logs each charge by itself.** A session opens when the car is plugged in and closes when it is unplugged. Restarts of Home Assistant do not split a session.
- **Shows how clean the electricity is right now.** A car at the top of the page turns from green to red with the CO2 of its electricity. When it is not charging, the colour shows what starting now would give.
- **Separates solar from grid.** The charged energy is split between the panels and the grid, and the CO2 of the grid part follows the grid intensity at each moment.
- **Asks for what it cannot measure.** The chosen phones are asked for km and % at plug-in and for the % at unplug. You reply inside the notification, for example `45210 34`. A value that looks wrong is refused with the reason.
- **Shows the results.** A page called **EV charging** in the sidebar has the figures, charts and log for a month, a year or the whole life of the log.
- **Follows the battery health** over the years, from the energy needed per battery %.
- **Lets you correct the log.** Any record can be edited, undone or deleted, and charges made away from home can be added. If you delete the charge in progress, a new one is logged when the car stops and starts charging again.

It does not control the charger.

## What you need

- Home Assistant 2026.10 or later.
- One electric car and one charger. More than one of either is not supported.
- These sensors in Home Assistant:
  - whether the car is connected (a binary sensor),
  - the charging power in W,
  - the lifetime energy of the charger in kWh,
  - the solar power in W,
  - the grid power in W, positive for import and negative for export,
  - the CO2 intensity of the grid in gCO2eq/kWh, for example from the Electricity Maps integration.
- The Home Assistant companion app on at least one phone, if you want to be asked there. The values can also be typed on the page.

Costs are in euro.

## Installation

### From the Marketplace (HACS before Home Assistant 2026.11)

1. Open the Marketplace and add this repository as a custom repository of type integration: `https://github.com/SPS-L/ha-ev-charging-log`.
2. Install **EV Charging Log**.
3. Restart Home Assistant.

### By hand

1. Copy the folder `custom_components/ev_charging_log` to `custom_components/ev_charging_log` inside the Home Assistant configuration folder.
2. Restart Home Assistant.

### First setup

1. Open Settings, Devices & services, Add integration, and choose **EV Charging Log**.
2. Choose your sensors, check their readings, and choose the phones to ask and where the electricity price comes from.
3. Open **EV charging** in the sidebar, press **Prices** and enter your electricity price, unless you chose an address that gives it. Without a price, costs stay empty.

## Updates

Each new version is published as a release. If you installed from the Marketplace, Home Assistant shows the new version with its release notes under Settings, and you press **Update** to install it. The Marketplace checks custom repositories about every two days, so a new version can take that long to appear. Restart Home Assistant after an update.

## Settings

All settings can be changed later with the gear button of the integration. It opens a menu with three groups: sensors and units, phones with solar power and battery, and electricity price.

| Setting | Meaning | Units |
|---|---|---|
| Car connected | On while the cable is in the car, also when it is not charging | on/off |
| Charging power | Power going to the car | W, kW, MW |
| Charger lifetime energy | Total energy the charger has ever delivered | Wh, kWh, MWh |
| Solar power | Power from the panels | W, kW, MW |
| Grid power | Above zero while you take from the grid, below zero while you give to it | W, kW, MW |
| CO2 intensity of the grid | For example from Electricity Maps | g/kWh, kg/kWh, kg/MWh |
| Phones to ask | Who gets the questions | |
| Who gets the solar power first | House first, shared in proportion, or car first | |
| CO2 of solar power | 0 by default | g/kWh |
| Usable battery capacity | Optional, needed only for the estimates of battery-side consumption and losses | kWh |
| Lowest and highest charging power | Optional, needed only to compare slow and fast charging on the page | kW |
| Electricity price address | Optional, a web address that gives the current price | €/kWh |
| Grid and solar price sensors | Optional, used instead of the price list | €/kWh, cent/kWh, €/MWh |

The battery capacity changes the estimates of all charges. A change of sensors also applies to the charge in progress. The solar rule and the CO2 of solar power affect new charges only.

### Units

The integration reads the unit that each sensor reports and converts it. After you choose the sensors, the screen **Check the readings** shows what each one reports right now and how it is understood, for example "3.6 kW, read as 3600 W". If a sensor reports no unit or a wrong one, choose the right unit there. Without a usable unit the values are ignored, and a warning is written to the log.

### Electricity price

There are three ways to give the price of electricity:

- **Type it yourself.** This works in every country. Press **Prices** on the page, choose **Add price** and enter the grid price, the solar price and the date they start. Each price applies from its date until the next one, and a change recalculates the charges it covers. Typed prices stay as they are unless you also enter an electricity price address.
- **Read it from a web address.** See the next section.
- **Use a price sensor** of Home Assistant, for prices that change during the day. It replaces the price list for new charges.

### Automatic electricity price

With an **Electricity price address**, the integration reads the current price once, when a charge starts. A changed price is added to the price list from that day, so earlier charges keep their price. The solar price stays as it is.

If a check fails, the last price stays in use and the check is repeated after 10 minutes. If that fails too, a message appears under Settings in Home Assistant and on the page. The next check is at the start of the next charge, and the message disappears when it succeeds.

For Cyprus, use the address of the [Cyprus Electricity Calculator](https://electricity-calculator.cy/), with your own tariff code:

```text
https://electricity-calculator.cy/api/getCurrentRate?tariffCode=01
```

Use a code with one price for the whole day, `01` or `08`. The two-rate tariff `02` changes price during the day and needs a price sensor instead.

Any other address works if it needs no sign-in and answers with JSON that has the price of one kWh in euro as `total`, for example `{"measurement": "€/kWh", "total": 0.3}`. A new price counts from the day it is found. If it was valid earlier, correct its date with **Prices**.

## How the figures are calculated

- **Energy of a session:** difference of the lifetime energy counter between plug-in and unplug.
- **Grid part, house first:** the smaller of the charging power and the grid import. The rest is solar.
- **CO2:** grid kWh × grid intensity at that moment, plus solar kWh × the CO2 set for solar power. The intensity is followed during the whole charge: each stretch of charging uses the value that was valid then, weighted by the grid power.
- **Cost:** grid kWh × grid price + solar kWh × solar price, or the amount typed for the charge.
- **Battery % used:** end % of one charge − start % of the next, plus any external charge in between.
- **kWh per %:** wall kWh ÷ % gained, over the latest home charges that together gain at least 40 points.
- **Consumption:** % used × kWh per % ÷ km × 100. It includes the charging losses.
- **CO2 and cost per 100 km:** the battery is treated as a mixed tank. Each charge adds its CO2 and cost, and driving removes them in proportion to the % used.
- **Month, year and lifetime:** totals divided by total km. A charge counts in the month it starts, and driving counts in the month of the plug-in that ends it.
- **Battery health:** kWh per % over the latest 10 home charges of at least 40 points, compared with the first 10. The energy the car itself uses while charging is removed when the charges vary enough in speed to estimate it.

The page says so when a figure is provisional, estimated or incomplete. Driving with a missing entry, or with a probable missing external charge, is left out of the figures per 100 km until the entry or the charge is added. **Dismiss** removes the warning, but that stretch stays out of the figures if the battery level went up without a recorded charge.

Battery health needs 10 qualifying charges before it shows anything, and a year or more before a trend means something.

## The car at the top of the page

- **Colour:** the CO2 of each kWh that goes into the car. 0 is green, and the highest value of your grid in the last 30 days is red. The value and a word (Clean, Medium, Dirty) are always shown next to it. The car is grey when there is no reading. The small cars in the list of charges use the same colours.
- **While the car is not charging:** the colour shows what starting now would give, from the average solar power and house use of the last 15 minutes, so that a short sunny break or a passing cloud does not decide it. It assumes the average power of your last five home charges. Before the first one it uses the lowest charging power in the settings, or 3.7 kW. It uses your rule for who gets the solar power first.
- **Price now:** the value next to the CO2 is what each kWh into the car costs: the grid part at your grid price and the rest at your solar price.
- **Slowest and fastest charging:** enter the lowest and highest charging power in the settings, and the page compares them when the car is not charging: how much would be solar, the CO2 and the price per kWh if it started now. These figures also use the average of the last 15 minutes. They say nothing about the hours after that: the forecast does.
- **Battery level:** the coloured part of the car is the estimated level during a charge: start % + energy so far ÷ kWh per %. The kWh per % comes from your own charges once they add up to 40 battery points. Until then it comes from the battery capacity in the settings, assuming 10% losses. Without the start % only the added points are shown. An end % that you type replaces the estimate.
- **Forecast:** the expected price or CO2 of charging for each hour until tomorrow night, and the best time to start. It appears when a solar forecast is chosen in the solar panel settings of the Energy dashboard, for example from Solcast, Forecast.Solar or Open-Meteo, and your Home Assistant has at least three days of history.
  - The solar share of an hour is the solar power expected in it, minus what the house usually uses at that hour, divided by the charging power. This is for the "house first" rule; the other rules are followed as well.
  - The use of the house is the average of the last 30 days. It cannot know what you will switch on today.
  - The length of the charge is the average energy of your last five home charges at their average power, up to 12 hours. Before the first charge it is 3 hours.
  - The CO2 of the grid is the usual value of the hour, and the price is the present one.
  - The forecast is used as it is, without corrections. When your panels give much more or much less than it says for this hour (at least 1 kW and half as much again), the page points it out.
- **Usual CO2 by hour:** shown when there is no solar forecast. It is the average of each hour of the day over the last 30 days of your Home Assistant history. It is not a forecast. It appears once there are at least three days of history.

## Sensors

The main figures are also ordinary sensors, for other dashboards and automations: consumption, CO2, cost and solar share for this month and for the lifetime, battery health, energy of the current session, and the number of charges with missing entries.

## Your data

Everything stays in your Home Assistant. The integration sends nothing to SPS-L. It contacts an outside service only if you enter an electricity price address, and then it only asks for the price. Questions to phones go through the Home Assistant companion app.

The log and the prices are in the file `.storage/ev_charging_log` of the Home Assistant configuration folder, and the settings are kept with those of your other integrations. Every backup that includes the Home Assistant settings contains both. An update does not touch them. The log does not depend on the recorder history. Only the forecast, the usual CO2 by hour and the top of the colour scale use it.

**Export CSV** on the page saves all records for a spreadsheet. Removing the integration keeps the log, and adding it again continues with the same records. Anyone who can sign in to your Home Assistant can see and edit the log.

## Development

Run the Python tests:

```bash
uv run pytest
```

Run the page tests, which need Node.js and the Chromium of Playwright:

```bash
npm install
```

```bash
npx playwright install chromium
```

```bash
npm test
```

## Contact

Report problems and ideas in the [issues](https://github.com/SPS-L/ha-ev-charging-log/issues). For anything else, write to [info@sps-lab.org](mailto:info@sps-lab.org).

## Acknowledgements

- [Electricity Maps](https://www.electricitymaps.com/) for the CO2 intensity of the grid, which Home Assistant provides through its Electricity Maps integration.
- [Cyprus Electricity Calculator](https://github.com/gregcy/electricity-calculator.cy) by [gregcy](https://github.com/gregcy) for the electricity prices of Cyprus, worked out from the published tariffs of the Electricity Authority of Cyprus (EAC).

Both are independent services with their own terms. They are not connected with this project or with SPS-L.

## Licence

EV Charging Log is made by the [Sustainable Power Systems Lab (SPS-L)](https://sps-lab.org) and released under the [MIT licence](LICENSE). The SPS-L logo belongs to the Sustainable Power Systems Lab.
