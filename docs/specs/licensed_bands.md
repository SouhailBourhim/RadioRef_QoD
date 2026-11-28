# Spec: `dbt/seeds/licensed_bands.csv` (your task, M1)

## Purpose
List the frequency blocks each mobile operator is licensed to use, dated, from ARCEP decisions. The radio model compares the blocks declared to ANFR against this list:

- **RAD_001, M2:** "unlicensed band": an operator declares a block it doesn't hold.
- **RAD_014, M4:** consistency of the pooled carriers.

The CSV is in the repo with only its header. `dbt build` works with it empty, but RAD_001 needs it filled.

## Columns (one row per operator × technology × block)

| Column | Type | Content |
|---|---|---|
| `adm_id` | int | ANFR operator ID: 6 Bouygues Telecom, 23 Orange, 137 SFR, 240 Free Mobile |
| `operator` | text | Operator name, for readability |
| `technology` | text | `GSM`, `UMTS`, `LTE` or `NR`. One row per technology allowed on the block: technology neutrality means one block may carry several. |
| `band_3gpp` | text | Band code as in `dbt/seeds/band_3gpp.csv` (`B20`, `n78`…) |
| `duplex` | text | `FDD`, `TDD` or `SDL` |
| `ul_start_mhz`, `ul_end_mhz` | numeric | Uplink block (FDD); empty for TDD and SDL |
| `dl_start_mhz`, `dl_end_mhz` | numeric | Downlink block (FDD or SDL), or the TDD block |
| `sharing` | text | `own` (the operator's licence) or `pooled_4op` (a 4-operator pooled carrier on New Deal / DCC sites) |
| `valid_from`, `valid_to` | date | Validity of the authorisation; `valid_to` empty if still valid |
| `source_url` | text | The ARCEP decision or page you took it from |
| `source_date` | date | Date of that decision |
| `note` | text | Anything uncertain, e.g. "edges from ANFR, ARCEP decision not found" |

## Rules
- **Use the licence edges, not the ANFR values.** Where they differ (e.g. ANFR 880.1–889.9 against a licence 880–890), the check allows a tolerance. Note any difference.
- **Pooled carriers:** add one `pooled_4op` row per operator for each of the LTE 700 and LTE 800 pooled blocks.
- **Dating:**
  - **Reassigned licences:** licences of the 900, 1800 and 2100 MHz bands are being renewed or reassigned. Find the ARCEP decisions and date both the old and the new blocks.
  - **Dates to cover:** the model compares each release's extract date with `valid_from` / `valid_to`, so both loaded releases (2026-09-30 and 2026-10-31) must be covered.
- **Uncertainty:** flag anything you can't confirm in `note` rather than guessing (brief §15). In particular:
  1. **1900–1920 MHz TDD (B33):** Bouygues 1900.1–1905.1, Orange 1910.1–1915.1, SFR 1915.1–1920.1, all labelled "UMTS 2100". Are these licences still valid?
  2. **4-operator 1800 MHz downlinks:** at about 80 supports, each operator declares all four operators' 1800 MHz downlink blocks (1805–1880). Is this a pooling agreement? Is there an ARCEP decision?
  3. **Orange 3400–3800 MHz:** 201 emitters, against Orange's usual 3710–3800. Possibly experimental or temporary.

## Where to look (ARCEP)
- **Frequency allocation decisions by band:** arcep.fr → "Les fréquences" → mobile bands (700, 800, 900, 1800, 2100, 2600, 3.5 GHz). Each band page links to its attribution decisions.
- **New Deal mobile / DCC:** arcep.fr → "Le New Deal mobile". It covers the 4-operator pooled sites and carriers.
- **Reassignment of the 900 / 1800 / 2100 licences:** the ARCEP consultations and decisions of 2025–2026.

Never fill a row from memory: every row needs a `source_url`.

## Expected results (blocks declared to ANFR, 2026-10-31)
Your CSV must cover every block below, either as the same block or as a wider licensed block containing it. The tables show the dominant blocks, with at least 500 rows nationally. `p` marks a 4-operator pooled carrier.

The first two tables give UL / DL in MHz for each FDD band.

**Low bands**

| Operator | B28 (700) | B20 (800) | B8 (900) |
|---|---|---|---|
| Bouygues (6) | 718–723 / 773–778 · p 705.5–725.5 / 760.5–780.5 | 832–842 / 791–801 · p 834.5–854.5 / 793.5–813.5 | 880.1–889.9 / 925.1–934.9 |
| Orange (23) | 708–718 / 763–773 · p | 852–862 / 811–821 · p | 889.9–898.6 / 934.9–943.6 |
| SFR (137) | 703–708 / 758–763 · p | 842–852 / 801–811 · p | 906.2–914.9 / 951.2–959.9 |
| Free (240) | 723–733 / 778–788 · p | p only (never in service) | 897.5–906.2 / 942.5–951.2 |

**Mid bands**

| Operator | B3 (1800) | B1 (2100) | B7 (2600) |
|---|---|---|---|
| Bouygues (6) | 1765–1785 / 1860–1880 | 1935.3–1950.1 / 2125.3–2140.1 | 2535–2550 / 2655–2670 |
| Orange (23) | 1710–1730 / 1805–1825 | 1964.9–1979.7 / 2154.9–2169.7 | 2515–2535 / 2635–2655 |
| SFR (137) | 1730–1750 / 1825–1845 | 1920.5–1935.3 / 2110.5–2125.3 and 1959.9–1964.9 / 2149.9–2154.9 | 2500–2515 / 2620–2635 |
| Free (240) | 1750–1765 / 1845–1860 | 1950.1–1964.9 / 2140.1–2154.9 | 2550–2570 / 2670–2690 |

**TDD**

| Operator | n78 (3500) |
|---|---|
| Bouygues (6) | 3570–3640 |
| Orange (23) | 3710–3800 |
| SFR (137) | 3490–3570 |
| Free (240) | 3640–3710 |

NR 700 (n28) and NR 2100 (n1) reuse the operator's 700 and 2100 MHz blocks (DSS). Add NR rows for them.

**Check query:** run this in DBeaver after `make dbt-build`. It must return no rows:

```sql
-- Declared blocks (expected band) not inside any licensed block of the operator, valid at the release date
select cb.adm_id, cb.band_3gpp, cb.direction, cb.f_start_mhz, cb.f_end_mhz, count(*) as blocks
from ref.carrier_block cb
where cb.release_id = '2026-10-31' and cb.match_status = 'expected_band'
  and not exists (
    select 1 from ref.licensed_band l
    where l.adm_id = cb.adm_id and l.band_3gpp = cb.band_3gpp
      and cb.release_id >= l.valid_from and (l.valid_to is null or cb.release_id <= l.valid_to)
      and (   (cb.direction = 'UL' and cb.f_start_mhz >= l.ul_start_mhz - 0.2 and cb.f_end_mhz <= l.ul_end_mhz + 0.2)
           or (cb.direction in ('DL', 'TDD') and cb.f_start_mhz >= l.dl_start_mhz - 0.2 and cb.f_end_mhz <= l.dl_end_mhz + 0.2)))
group by 1, 2, 3, 4, 5
order by blocks desc;
```

What remains in the result:
- blocks you haven't covered yet;
- genuine anomalies, i.e. what RAD_001 will report: for example, the 31 Bouygues "LTE 1800" emitters whose blocks are in band B1, or the blocks declared in kHz as MHz.

## Review
When the file is ready, tell me. I'll review it for:
- coverage of the table above;
- edges against the ARCEP decisions;
- dating;
- the pooled rows.

My review goes in the PR, and I won't edit the file myself unless you ask (brief §15).
