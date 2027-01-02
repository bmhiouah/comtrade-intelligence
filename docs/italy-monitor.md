# Italy Gas Monitor

The desktop app compares Snam intake at Gela, Mazara del Vallo and Melendugno. It reads the local operational archive and uses the annual trade database for Italy's supplier context. The three monitored points represent part of the national network.

## A three-minute walkthrough

1. Open **Globe**, choose 2025 and search for Libya. Pin the route to the EU. The product breakdown shows why crude sets the color.
2. Focus on Italy and open **Natural gas suppliers**. Explore the spending and supplier shares for gaseous natural gas. Select a row to see its history. The denominator is Italy's matching World total for the year.
3. Open **Italy Gas Monitor** and choose December 27, 2026. Compare the first published nomination in the archive, the revised plan and actual flows. Expand the evidence panel to see publication times.
4. Switch to **Hourly flows**. Inspect the newest completed hour and its historical reference. A delayed feed suppresses the alert. The map uses approximate town centers.

## An observed event

On December 27, intake at Mazara del Vallo fell 139.88 GWh below its nomination. Higher flows at Melendugno and Gela offset 57.76 GWh. The combined gap was 82.12 GWh. The revised schedule had already fallen to 736.40 GWh. Actual intake reached 738.10 GWh, 1.70 GWh above that revision. The operational question is when the schedule changed and whether the revised plan was met.

In a retrospective review of 90 completed gas days from October 4, 2026 through January 1, 2027, 74 were within the rule's range, 13 had an offsetting change, one was below nomination and two had missing comparison data. Those are descriptive classifications of the archived readings. The system began saving its own snapshots in January 2027, so the review cannot establish how early an alert would have fired.

On December 24, the combined hourly readings were 884.47 GWh and the published daily series was 884.27 GWh. The two series use different update times. The app keeps them separate. The four daily figures in this example are derived from ENTSOG's Snam series. [ENTSOG Transparency Platform](https://transparency.entsog.eu/)

## Method and limitations

- The Italian gas day starts at 06:00 local time. The archive stores timestamps in UTC and checks interval lengths across daylight-saving changes.
- ENTSOG supplied daily nominations and revised schedules. The hourly schedule fields were marked unavailable during the validation week. Hourly comparisons use the median for the same local hour from the preceding 14 days, with at least seven usable observations.
- Daily comparisons use a 10 GWh and 5% threshold. Hourly comparisons use 1 GWh and 5%. These are pilot thresholds. Two consecutive hourly deviations trigger an investigation. The system requires present readings at every monitored point. A stale feed or failed collection overrides the signal.
- The application calculates the gap after offsetting positive deviations against negative ones. A gap warrants investigation of operator notices, other entry points and storage. Supply security also depends on demand and other sources.
- The monitor preserves original responses and later revisions. A 90-day test included a missing hourly observation at Gela on November 11. Missing values appear as dashes. Explicit zero measurements remain zero.
- Forecast evaluation requires a sequence of observations and schedule versions captured at the decision time. Use an out-of-time test with the original snapshot timestamps and compare against simple persistence. No predictive score is reported yet.

## Running the local collector

Use the project's Python environment. The app reads two SQLite databases under the ignored data directory. The hourly job refreshes recent gas readings and catches up on missed periods. The annual job checks pending imports daily, recent releases weekly and older years monthly.

```sh
PYTHONPATH=src python3 -m comtrade_intelligence italy-collect
python3 scripts/install_refresh.py
```

The second command installs two macOS LaunchAgents for the current user. Inspect the job logs under `data/`. The operational archive is `data/italy.sqlite3`. The trade app selects verified responses through the published scope index. If a refresh fails, the previous publication remains readable. To stop either schedule, use `launchctl bootout gui/$(id -u)/org.comtrade-intelligence.italy` or the equivalent trade label.

Sources include [ENTSOG API documentation](https://transparency.entsog.eu/api/archiveDirectories/8/api-manual/ENTSOG_TP_API_UserManual_v3.0.pdf#page=10), [Snam physical flows](https://www.snam.it/en/our-businesses/transportation/phisical-flows-on-the-national-network.html), [Snam commercial flows](https://www.snam.it/it/i-nostri-business/trasporto/flussi-commerciali.html) and [UN Comtrade](https://comtrade.un.org/). Locations use GeoNames municipality references for [Gela](https://www.geonames.org/6541964/gela.html), [Mazara del Vallo](https://www.geonames.org/6541759/) and [Melendugno](https://www.geonames.org/6538975/melendugno.html).
