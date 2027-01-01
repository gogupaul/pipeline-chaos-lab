# Pipeline chaos lab

![Pipeline chaos lab: headline result](docs/banner.png)

**Question: if I break a data feed on purpose, which data quality checks notice, and how often do
they cry wolf?**

The lab takes six months of NYC TLC green taxi trips, treats each pickup day as one batch, injects
17 realistic faults into every evaluation day, and runs eight check strategies on the clean and the
corrupted versions of that day.

```mermaid
flowchart LR
    A[TLC parquet<br/>Jan-Jun 2025] --> B[Daily batches]
    B --> C[Jan-Mar<br/>reference days]
    B --> D[Apr-Jun<br/>evaluation days]
    C --> E[Calibrate thresholds]
    D --> F[Clean copy]
    D --> G[17 injected faults]
    E --> H[Check strategies]
    F --> H
    G --> H
    H --> I[Scorecard, false alarms,<br/>charts]
```

## Run it

Needs [uv](https://docs.astral.sh/uv/). No API key.

```bash
uv sync --locked
uv run chaos-lab       # downloads the six files into data/, writes results/
uv run pytest          # offline, on synthetic data
```

## Strategies

| Strategy | Alerts when |
|---|---|
| schema contract | column names, order or types differ from the reference |
| strict rules | any row is null, out of range, out of order, off the batch day or duplicated |
| tolerant rules | the share of rows breaking one of those rules exceeds the worst reference day |
| volume | row count is an outlier for that weekday (robust z-score above 3.5) |
| drift | median, p95 or null share is an outlier against the frozen reference |
| layered | schema contract, tolerant rules, volume or drift alerts |
| rolling drift | as drift, against the previous 28 clean days |
| contract + rules | schema contract or tolerant rules alerts |

A check that cannot run because a column is missing or has the wrong type counts as an alert.

## Findings

From one run with seed 42: 90 reference days, 91 evaluation days. "Detection" is the unweighted
mean over the 17 faults of the share of days alerted. "False alarms" is the share of the 91
uncorrupted days alerted. "Difference" is detection minus false alarms, as a fraction; higher is
better.

| Strategy | Detection | False alarms | Difference |
|---|---:|---:|---:|
| contract + rules | 75% | 11% | 0.64 |
| tolerant rules | 65% | 11% | 0.54 |
| rolling drift | 62% | 26% | 0.36 |
| schema contract | 24% | 0% | 0.24 |
| volume | 24% | 9% | 0.15 |
| layered | 98% | 84% | 0.15 |
| drift | 90% | 79% | 0.11 |
| strict rules | 100% | 100% | 0.00 |

![Scorecard](results/scorecard.png)

![Detection versus false alarms](results/tradeoff.png)

- **Strict rules are useless on this data.** They alert on every clean day. Null passenger counts
  and fares outside 0-500 (which includes negative fares) occurred on all 91 days.
- **A frozen drift baseline went stale.** The monthly median fare was 13.50-13.58 in January to
  March and 14.20 in April to June. The drift check alerted on 79% of clean days, mostly on median
  fare (68 days). A trailing 28-day baseline lowered that to 26%.
- **The most sensitive combination is not the best one.** Layering everything detects 98% but
  alerts on 84% of clean days, because it inherits the frozen drift check.
- **Range rules cannot see a miles-to-kilometres change.** Tolerant rules alert on 11% of those
  days, the same as on clean days. Rolling drift caught the all-rows version on every day, but only
  43% of days when 20% of rows changed.
- **The same checks do catch dollars-to-cents,** even on 5% of rows, because the values leave the
  plausible range.
- **Missing data is the hardest fault.** With 10% of rows missing, volume alerts on 10% of days
  against 9% on clean days, so it sees essentially nothing. With 50% missing it catches 99%.
- **Only the schema contract catches a renamed column that no rule reads,** and it had no false
  alarms. It catches none of the value-level faults.
- **The raw data has its own problems.** Median trip distance is under 2.1 miles in every month,
  yet the maximum is at least 77,000 miles, which drags the monthly mean to 10-22 miles. Each file
  also holds 10-43 rows dated outside its month (dropped here).

Full numbers: [scorecard.csv](results/scorecard.csv), [summary.csv](results/summary.csv),
[false_alarms.csv](results/false_alarms.csv), [run.json](results/run.json).

**Order of work:** rolling drift and contract + rules were added after the first run showed the
frozen drift check failing. Read their scores as in-sample: they need confirming on later months.

## Design trade-offs

- **Daily batches, not monthly files.** 91 trials per fault instead of 3, at the cost of weekday
  noise, which the volume check handles with per-weekday baselines.
- **Hand-written checks, not Great Expectations or Soda.** Each strategy is a few lines that can be
  read and defended. The lab compares strategies, not products.
- **Thresholds from the worst reference day.** Simple and explainable, but one bad reference day
  loosens a rule for good.
- **Medians and MAD, not means.** The extreme distances above would dominate a mean and standard
  deviation.
- **Seeded faults.** Each (day, fault) pair has its own seed, so adding a fault does not change the
  others.

## Limitations

- "False alarm" means an alert on data I did not corrupt. Some may be real problems in the source;
  I have not investigated them one by one.
- The mean detection figure depends on which faults are in the list and weights them equally.
- A strategy that alerts often also "detects" often by chance. Compare each cell with the clean row.
- Rolling drift assumes the previous 28 days are clean. In production, undetected bad days would
  leak into the baseline.
- One dataset, one split, one seed, one quarter of evaluation. No confidence intervals.
- Faults are injected one at a time and uniformly at random; real incidents combine and cluster.
- The schema contract treats any new column as a fault. Many pipelines would accept additive
  changes, and TLC did add `cbd_congestion_fee` in 2025.
- Late data is modelled as rows missing when the check runs, not as a later backfill.

## Data source and terms

[TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), published by
the NYC Taxi and Limousine Commission. No data is committed to this repository.

- TLC states that the data was collected by authorised technology providers and that it "makes no
  representations as to the accuracy of these data".
- NYC's [Open Data Technical Standards Manual](https://www.nyc.gov/content/dam/nycgov/opendata/downloads/open-data-coordinators/NYC_OpenData_TechnicalStandardsManual.pdf)
  says datasets published to NYC Open Data are available to anyone without restriction or licensing
  requirements.
- The files are downloaded from the TLC page, which carries no licence of its own; the general
  [NYC.gov Terms of Use](https://www.nyc.gov/home/terms-of-use.page) apply to that website.

The MIT [LICENSE](LICENSE) covers the code only.
