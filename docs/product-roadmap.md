# Energy trade and gas supply intelligence

**Product plan · proposed work · English throughout**

Build one desktop platform for two related decisions. The global view helps an analyst choose which trading relationships to investigate. The country monitor tells them when a change in physical flows deserves attention today. Start with Italy and natural gas. Keep the existing desktop icon, local database and globe.

## 1. What a user should be able to do

1. Open the globe, choose natural gas and select Italy. Immediately see who supplies it, who reported the figures, which year is selected and which routes are hidden.
2. Open **Trade Network** to compare suppliers, import shares and changes over time. Open a corridor to inspect both directions and the product mix.
3. Follow **Monitor Italy** to see the most recent completed intervals, which entry points changed, how far other points offset the change and whether the evidence is reliable enough to investigate.
4. Open the evidence behind an alert. See the observations, comparison schedule, known interruptions, publication times and later revisions. Return to the same globe selection in one click.
5. Open **Data & Method** to check coverage, freshness, missing sources and definitions. All views work from the latest verified local snapshot. A stale snapshot is clearly dated.

Keep the globe as the initial landing page until the operational monitor passes its evaluation. Then offer a choice of opening on the globe or the morning brief. Keep the brief inside the monitor.

## 2. Data acquisition decision

**Preload the agreed annual history. Automate updates outside the interface. Leave the app read-only.** A year selector should switch between local results instantly. Filtering must never spend quota or depend on a live API. No download form, job controls or credential entry in the first release.

The existing collection covers available annual HS chapter 27 trade for 2024 and 2025. Its 120 verified batches contain 160,750 detailed records and 34,943 separate chapter controls. Coverage varies by year. Some published chapter totals differ from the sum of their detailed rows. Preserve and display those gaps.

| Area | Proposed policy | Completion check |
|---|---|---|
| First backfill | Add 2022–2023, verify, then add 2020–2021. Keep the same annual HS27 scope, available reporters, all partners, both reporting sides and separate World totals. | Six comparable annual selections from 2020 through 2025, with coverage visible for each. |
| Longer history | After validating the first batch, extend to 2016–2019 in two-year blocks for a ten-year view if the product mappings and storage checks pass. | Classifications, country definitions and any breaks in comparability are documented. |
| New and revised data | Check source availability weekly, including newer years. Queue new or revised reporter-years and refresh affected batches. Recheck older periods periodically. | A revision is traceable. A failed update leaves the previous verified version usable. |
| Other requests | Use the existing configuration and command-line collector for exceptional scopes. Add UI controls only if frequent ad hoc downloads become an actual workflow. | No global monthly backfill or unrelated commodity downloads by default. |

The latest two-year plan estimated 244 requests. The local SQLite file is about 686 MiB including raw data and controls. At similar density, four more years suggest roughly 488 requests and 1.3 GiB of additional space before revisions and backups. At the current local budget of 450 attempts per day, plan for at least two quota days at that estimate. Recalculate from the catalogue before each batch. Country coverage, retries and partition splits can change the estimate. The registered free service documents up to 500 calls per day and 100,000 rows per call. [UN Comtrade subscription details](https://uncomtrade.org/docs/subscriptions/)

Use the [official API](https://comtrade.un.org/en/api-docs) and [release and revision metadata](https://comtrade.un.org/en/data-availability). Reuse existing checkpoints, count reconciliation and version history. Keep a last-verified selection per year so a new partial run cannot silently replace a complete view. Verify that the year list spans all approved batches, including after a restart. On the Mac, run a scheduled background job with catch-up on wake. A sleeping laptop cannot provide continuous monitoring. Consider an always-on host only if uninterrupted service becomes a requirement.

## 3. Improve the existing platform

### English and navigation

Use **Globe**, **Trade Network**, **Italy Gas Monitor** and **Data & Method**. Use English across tabs, controls, tooltips, legends, country and product labels, dates, number formats, loading and error states, keyboard labels, export headings, desktop messages and user documentation. Keep official source identifiers intact. Translate source labels for display while preserving the original reference. Check the normal and compatible renderers in the browser launched by the desktop icon.

### Globe

- Label directions in plain English, for example **Libya → Italy · Reported by Italy**. Make **Reported by buyer / seller** independent of **Incoming / outgoing / both** for the selected country. Default to buyer reports. Never add mirror reports.
- Use arrowheads and short direction labels to show movement. Highlight the selected corridor and dim the rest. Visually separate opposite directions. Keep line thickness for trade value and color for the leading selected product family. Offer a single-product view.
- On hover or click, show the total, a stacked breakdown with amounts and percentages, the reporting side, reverse flow and source year. Allow searching and pinning a route even if it falls below the display limit. Explain when a route is hidden, filtered, missing, unavailable or reported as zero.
- Keep all energy families selected by default, EU27 grouping, the year selector and the top-25 starting view. Show visible value share. Never let the display limit change analytical totals. Label the optional node balance **Observed outgoing minus incoming value**. Keep gross flows visible.
- **Regression example.** In the saved 2025 buyer reports for Libya → EU27, crude accounts for about 95.2% of detailed HS27 value. Gas is about $465 million and petroleum products about $566 million. With every family enabled, the route should use crude's color. Clicking it should reveal all three. Retest against the saved snapshot when revisions arrive.

### Trade Network and Data & Method

Make the network answer **Who relies on whom, and how has that changed?** Start with one selected buyer, ranked suppliers and a trend chart. A graph reveals connections. A sortable table makes small differences legible. Include dollars, supplier share, percentage-point changes and top-three concentration. Add a chart comparing spending with supplier share. Link selections to the globe.

For a country's import exposure, divide that buyer's partner-specific imports by its matching World imports for the same product and year. When the World total is missing or zero, mark the ratio unavailable. Show any unreconciled share. For EU external exposure use a consistent extra-EU denominator with internal flows excluded, and label estimates based on observed partners. Never sum the World total with its components. Compare like products and consistent reporting panels. Keep monetary exposure distinct from consumption, physical volume and supply security.

Use **Data & Method** for per-source timestamps, annual reporter coverage, revision status, missing values, unavailable datasets, failed checks and definition notes. Show whether the current view is verified, partial, stale or offline. Replace a generic success badge with the relevant counts and dates. Preserve an explanation for discrepancies between detailed products and chapter controls.

## 4. Italy Gas Monitor

**Decision:** When an Italian gas entry point falls below its expected intake, are the other monitored points compensating? Which gaps are likely to persist until the end of the gas day?

Italy is a useful first test because it has multiple pipeline and LNG entry points and an operator that publishes physical flow history. Begin with Gela, Mazara del Vallo and Melendugno as candidates. Confirm coverage before choosing the first two or three. Label the result **Monitored points** until all relevant pipeline and LNG entries have been reconciled. Verify the point list for each period. [Snam entry-point inventory](https://www.snam.it/content/dam/snam/pages-attachments/it/i-nostri-business/trasporto/documents/tariffe-di-trasporto/2026/Punti%20di%20entrata%20e%20uscita%20dalla%20rete%20nazionale_2026_ENG.pdf#page=2)

**Bridge from the globe.** For Italy in 2025, the saved buyer declarations show about $17.27 billion in gaseous natural gas imports (HS 271121), including $410 million from Libya, and $8.74 billion in liquefied natural gas imports (HS 271111) from the world. Show these as annual context with their own date. The globe's broader gas family includes other fuels. Do not assign customs dollars to a particular pipe or infer origin from the physical entry point.

### Validate the feeds before building the screen

| Candidate source | Proposed use | Check before relying on it |
|---|---|---|
| [ENTSOG Transparency Platform API](https://transparency.entsog.eu/api/archiveDirectories/8/api-manual/ENTSOG_TP_API_UserManual_v3.0.pdf#page=10) | Discover point and operator identifiers. Pull physical flows, nominations, renominations and planned or unplanned interruptions where published. | Point direction, units, reporting interval, update delay, revision history, request limits and usable history for each indicator. |
| [Snam physical flows](https://www.snam.it/en/our-businesses/transportation/phisical-flows-on-the-national-network.html) | Check hourly readings, gas-day cumulative values and historical values in GWh. | Confirm permitted machine access, timestamps and agreement with the corresponding ENTSOG series. Choose one primary source per point and interval. |
| [Snam commercial flows](https://www.snam.it/it/i-nostri-business/trasporto/flussi-commerciali.html) | Cross-check scheduled volumes and changes to the plan. | Establish whether a value is a whole-day schedule updated hourly or an actual hourly profile. Compare only matching time windows. |

Treat these as candidates. Documentation establishes the indicator types. A live test of point-level coverage is still required. Validate one completed gas day by hand, then test a week and a period with missing or revised data. Record an explicit pass or fallback for each series. If an hourly schedule cannot be reconstructed, compare daily totals at day end and use a separately labelled historical baseline for intraday monitoring. Never divide a daily nomination uniformly across hours without evidence.

### Build the second pipeline

Reuse the existing approach to raw archives, retries, checkpoints, logging and verification. Store operational readings separately from customs records. Start with a separate local SQLite file so hourly writes and retention are independent of annual history. The same local application reads both.

- Initially collect one week for validation, then 90 days if supported. Extend toward at least one full seasonal cycle before evaluating seasonal models. Poll in line with measured publication frequency, starting hourly where appropriate. Refresh recent intervals to capture corrections.
- Store source, operator, point, direction, measure, interval start and end, gas day, original unit, normalized GWh, publication time when available, first observed time, revision and quality flags. Keep raw evidence and distinguish estimated, provisional and final values.
- Use UTC internally, display Italian local time and follow the operator's gas-day boundaries. Test daylight-saving changes. Avoid double counting cumulative and hourly observations, both sides of a border, or the same reading supplied by two sources.
- Hold back a market alert if a feed is stale, incomplete or inconsistent. Surface a data-quality warning instead. A missing reading must never become a zero-flow event.

### What the analyst sees

At the most recent common cutoff, compare cumulative intake at each monitored point with the matching schedule available at the chosen forecast time. Keep the original schedule and later revisions visible separately. Show how much the schedule changed and how much actual intake deviated from it.

**Illustrative alert using invented figures.** At noon, one point is 80 GWh below plan. Other monitored points together are 50 GWh above plan. They offset 62.5% of the drop, leaving a 30 GWh gap across those points. A coincident maintenance notice is relevant evidence. Its existence alone does not prove the cause.

Show a map of points, an actual-versus-expected chart, a bar for each point's contribution and an evidence timeline. The automatically generated morning brief ranks unresolved events by size, persistence and coverage. Each item gives a timestamp, evidence links, the next check and what would resolve the alert. Group repeat observations into one event and close it when it recovers. If everything is quiet, say so and show coverage.

Start with deterministic rules. Require both an absolute and relative deviation, persistence across completed intervals and sufficient data coverage. Calibrate thresholds by point on historical data. Separate **Data delayed**, **Change offset**, **Investigate** and **Resolved**. A gap in imports alone cannot establish a domestic shortage. Add storage, demand, domestic production and exports before attempting a national balance.

### Make it predictive only when it earns its place

At a fixed morning cutoff, estimate whether a material gap will remain at gas-day close. Define the materiality threshold before evaluation. Compare a persistence rule and a seasonal baseline with a simple interpretable model. Use only observations and notices available at the cutoff. Train on earlier days and evaluate on later periods. If original schedules are missing, start saving them now in the implementation phase and defer claims of historical forecasting skill.

Measure missed events, false alarms per week, warning time, calibration and performance by season. Also track collection uptime, delay and the number of alerts suppressed because of unreliable data. Keep the simplest method delivering the best practical results. Later, a language model can summarize linked operator notices in English. Keep calculations deterministic, cite each factual claim and distinguish possible explanations from confirmed causes.

## 5. Implementation handoff

Give a coding model one row at a time. Start with task 1. Run the source feasibility check early so that schedule snapshots can accumulate while the other work proceeds. Each task should leave the desktop app usable.

| Task | Deliverable | Acceptance check |
|---|---|---|
| 1. English pass | Translate the existing interface, display formatters, errors and help. Do not redesign it yet. | Launch from the desktop shortcut. Inspect all three existing tabs, a tooltip, an empty view and the compatible globe. No mixed-language user interface. |
| 2. Italy feasibility | Produce a small evidence table for candidate points, matching series, access and timestamps. | One gas day reconciles manually. Document where a schedule comparison is impossible. |
| 3. Operational archive | Add the independent collector for validated points and schedule snapshots. | Reruns do not duplicate records. A revision preserves the earlier reading. A failed run catches up safely. |
| 4. Globe clarity | Implement the direction, reporting-side, pinning and product details in section 3. | Check the Libya example, reversed routes, hidden routes and totals on both renderers. |
| 5. Annual history | Verify multi-batch year selection, preload 2022–2023, then 2020–2021. Set up external refresh and recovery. | Six local years are selectable offline. A failed refresh preserves the last verified view. No harvesting controls. |
| 6. Network and coverage | Implement exposure comparisons, linked selections, freshness and source-gap explanations. | Verify an Italy share against the source rows. Changing the route limit leaves it unchanged. |
| 7. Italy monitor | Add the country view, evidence timeline, alert rules and morning briefing. | Replay an offset drop, a sustained gap, a later revision and a stale feed. Confirm each produces the appropriate result. |
| 8. Evaluation and portfolio | Replay events chronologically. Publish a concise methodology, results and a recorded end-to-end demonstration using permitted outputs. | Show when an alert helped, when the system stayed quiet and one failure case. State which results are measured and which remain hypothetical. |

**Suggested first prompt for tomorrow**

> Read docs/product-roadmap.md. Implement task 1 only. Keep the existing data, calculations, appearance and navigation. Translate all user-facing content into consistent English, including backend messages displayed in the UI. Check both globe renderers, build the frontend, run relevant tests and report any screens you could not verify. Do not start a download, add a tab or implement later tasks.

For subsequent tasks, refer to the relevant section and acceptance check. Keep changes small and independently reversible, preserve the existing secret checks and keep raw data, credentials and local databases outside Git. Use the [UN Comtrade reuse guidance](https://uncomtrade.org/docs/re-dissemination-of-data/) and each operational source's terms when preparing public examples.

**Portfolio demonstration.** In three minutes, move from an Italian supplier relationship to a timestamped operating event, show how other entry points changed the conclusion, reveal the evidence and finish with measured alert performance. For a commodities audience, emphasize physical interpretation and uncertainty. For consulting and data teams, emphasize the decision, automated collection, recovery, auditability and measurable reduction in manual review. Expand to a second country only after the pilot works end to end.
