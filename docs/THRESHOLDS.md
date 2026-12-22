# Why do the thresholds have these values?

*Written by `python scripts/threshold_report.py`; not edited by hand.*

In each table one setting changes and the others keep their default. The bold line with the
arrow is the current value. There are two separate measurements:

- **F1:** 18 labelled scenarios. The same side wrote the scenarios and
  the rules, so this column does not measure success in the real world, only whether a
  threshold stands at a cliff.
- **60 thousand events:** attacks hidden in ordinary office traffic
  (2 seeds × 30 thousand events).

To ask the same question about your own data, without labels:
`phantom-core sensitivity your-file.json`

## Summary

The unbroken range of tried values with the same F1 as today:

| Setting | Today | Same F1 | Place of the current value |
|---|---|---|---|
| `failed_login_threshold` | 3 | 3 – 5 | the next lower value is worse |
| `window_seconds` | 300 | 200 – 300 | the next higher value is worse |
| `spray_distinct_actors` | 5 | 5 – 8 | the next lower value is worse |
| `spray_fleet_distinct_actors` | 8 | 4 – 10 | in the middle |
| `spray_fleet_distinct_assets` | 2 | 2 – 3 | in the middle |
| `spray_benign_success_ratio` | 0.6 | 0.5 – 0.8 | in the middle |
| `lateral_distinct_assets` | 3 | 2 – 3 | the next higher value is worse |
| `lateral_window_seconds` | 600 | 300 – 1800 | in the middle |
| `lateral_rare_max_accesses` | 2 | 2 – 3 | the next lower value is worse |
| `sustained_window_seconds` | 7200 | 5400 – 14400 | in the middle |
| `sustained_threshold` | 15 | 15 – 18 | the next lower value is worse |
| `slow_spray_distinct_actors` | 12 | 5 – 14 | in the middle |

## `correlation.failed_login_threshold`

How many failed logins of one person on one asset make a P-1. **3 is not our choice, it is the value of the contract.** The measurement says that 4 is a little less noisy; the acceptance criterion asks for 3, so 3 it stays.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 2 | 0.722 | 10 | 0 | 34 | none |
| **3** ← | 1.000 | 0 | 0 | 1 | none |
| 4 | 1.000 | 0 | 0 | 0 | none |
| 5 | 1.000 | 0 | 0 | 0 | none |
| 6 | 0.917 | 0 | 2 | 0 | 2 missing |
| 8 | 0.917 | 0 | 2 | 0 | 2 missing |

## `correlation.window_seconds`

The window in which events are counted together; also the value of the contract.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 60 | 0.818 | 0 | 4 | 1 | 1 missing |
| 120 | 0.880 | 1 | 2 | 1 | none |
| 200 | 1.000 | 0 | 0 | 1 | none |
| **300** ← | 1.000 | 0 | 0 | 1 | none |
| 450 | 0.923 | 1 | 1 | 1 | none |
| 600 | 0.923 | 1 | 1 | 2 | none |
| 900 | 0.889 | 2 | 1 | 2 | none |

## `correlation.spray_distinct_actors`

How many different accounts have to fail on one asset for password spraying (P-3).

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 3 | 0.828 | 4 | 1 | 2 | none |
| 4 | 0.889 | 2 | 1 | 1 | none |
| **5** ← | 1.000 | 0 | 0 | 1 | none |
| 6 | 1.000 | 0 | 0 | 1 | none |
| 8 | 1.000 | 0 | 0 | 1 | none |
| 10 | 0.960 | 0 | 1 | 1 | 1 missing |

## `correlation.spray_fleet_distinct_actors`

Number of accounts for a spray over several assets (P-7). The scenarios are clean at 4 too; the difference shows at scale: below 8 there are more false alarms.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 4 | 1.000 | 0 | 0 | 3 | none |
| 5 | 1.000 | 0 | 0 | 3 | none |
| 6 | 1.000 | 0 | 0 | 3 | none |
| 7 | 1.000 | 0 | 0 | 2 | none |
| **8** ← | 1.000 | 0 | 0 | 1 | none |
| 9 | 1.000 | 0 | 0 | 1 | none |
| 10 | 1.000 | 0 | 0 | 1 | none |
| 12 | 0.960 | 0 | 1 | 1 | none |

## `correlation.spray_fleet_distinct_assets`

The fewest assets P-7 has to extend over.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| **2** ← | 1.000 | 0 | 0 | 1 | none |
| 3 | 1.000 | 0 | 0 | 1 | none |
| 4 | 0.960 | 0 | 1 | 1 | none |

## `correlation.spray_benign_success_ratio`

If this share of the failing accounts gets in afterwards, it counts as a shared terminal and not as a spray.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 0.1 | 0.960 | 0 | 1 | 1 | none |
| 0.3 | 0.960 | 0 | 1 | 1 | none |
| 0.5 | 1.000 | 0 | 0 | 1 | none |
| **0.6** ← | 1.000 | 0 | 0 | 1 | none |
| 0.7 | 1.000 | 0 | 0 | 1 | none |
| 0.8 | 1.000 | 0 | 0 | 2 | none |
| 0.9 | 0.963 | 1 | 0 | 10 | none |
| 1 | 0.963 | 1 | 0 | 19 | none |

## `correlation.lateral_distinct_assets`

How many new machines make lateral movement (P-2). On our data 2 stays clean as well; 3 does not rest on the measurement but on two machines being ordinary use.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 2 | 1.000 | 0 | 0 | 1 | none |
| **3** ← | 1.000 | 0 | 0 | 1 | none |
| 4 | 0.917 | 0 | 2 | 1 | none |
| 5 | 0.917 | 0 | 2 | 1 | 2 missing |

## `correlation.lateral_window_seconds`

The window P-2 looks at.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 120 | 0.917 | 0 | 2 | 1 | none |
| 300 | 1.000 | 0 | 0 | 1 | none |
| **600** ← | 1.000 | 0 | 0 | 1 | none |
| 900 | 1.000 | 0 | 0 | 1 | none |
| 1800 | 1.000 | 0 | 0 | 1 | none |

## `correlation.lateral_rare_max_accesses`

Up to how many accesses a machine counts as unusual for this person.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 1 | 0.960 | 0 | 1 | 1 | none |
| **2** ← | 1.000 | 0 | 0 | 1 | none |
| 3 | 1.000 | 0 | 0 | 1 | none |
| 4 | 0.867 | 4 | 0 | 1 | none |
| 5 | 0.867 | 4 | 0 | 3 | none |

## `correlation.sustained_window_seconds`

The long window for slow password guessing (P-6).

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 1800 | 0.960 | 0 | 1 | 1 | none |
| 3600 | 0.960 | 0 | 1 | 1 | none |
| 5400 | 1.000 | 0 | 0 | 1 | none |
| **7200** ← | 1.000 | 0 | 0 | 1 | none |
| 10800 | 1.000 | 0 | 0 | 1 | none |
| 14400 | 1.000 | 0 | 0 | 1 | none |

## `correlation.sustained_threshold`

How many failed logins in the long window make a P-6 (one machine) or P-8 (many).

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 8 | 0.929 | 2 | 0 | 1 | none |
| 10 | 0.929 | 2 | 0 | 1 | none |
| 12 | 0.963 | 1 | 0 | 1 | none |
| **15** ← | 1.000 | 0 | 0 | 1 | none |
| 18 | 1.000 | 0 | 0 | 1 | none |
| 20 | 0.960 | 0 | 1 | 1 | none |
| 25 | 0.917 | 0 | 2 | 1 | none |

## `correlation.slow_spray_distinct_actors`

How many accounts that fail on one machine in the long window, and do not get in, make a P-9.

| Value | F1 | False alarms, scenarios | Missed, scenarios | False alarms, 60k events | Missed, 60k events |
|---|---|---|---|---|---|
| 5 | 1.000 | 0 | 0 | 2 | none |
| 7 | 1.000 | 0 | 0 | 1 | none |
| 8 | 1.000 | 0 | 0 | 1 | none |
| 10 | 1.000 | 0 | 0 | 1 | none |
| **12** ← | 1.000 | 0 | 0 | 1 | none |
| 14 | 1.000 | 0 | 0 | 1 | none |
| 16 | 0.960 | 0 | 1 | 1 | none |
| 20 | 0.960 | 0 | 1 | 1 | none |
