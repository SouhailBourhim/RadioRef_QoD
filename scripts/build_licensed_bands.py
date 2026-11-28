"""Generate dbt/seeds/licensed_bands.csv from the ARCEP facts gathered on 2026-11-28.

Usage: python3 scripts/build_licensed_bands.py dbt/seeds/licensed_bands.csv
The facts are written out below (one line per block) so that each row can be reviewed
against its source; the script only expands them per technology and period.

Sources:
  PAT   ARCEP "Le patrimoine de fréquences des opérateurs mobiles" (updated 2026-07-09):
        AUF expiry dates and decision numbers per operator and band.
  CHART ARCEP "Les attributions de fréquences aux opérateurs de réseaux mobiles ouverts au
        public" (bands 700 MHz to 3,4-3,8 GHz): block widths and positions per period
        (until 24/03/2021, 25/03-20/08/2021, 21/08/2021-08/02/2025, from 08/02/2025).
  D35   ARCEP decisions 2020-1254 to 2020-1257 of 12/11/2020, article 2 (3,5 GHz blocks)
        and their validity "à compter du 18 novembre 2020 ... échéance le 17 novembre 2035".
  SHARE ARCEP "Le partage d'infrastructures mobiles" (updated 2026-01-09): 4-operator
        mutualised sites (MOCN, frequencies of each operator pooled); no edges published.
"""
import csv
import sys

PAT = "https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/la-couverture-mobile-en-metropole/le-patrimoine-de-frequences-des-operateurs-mobiles.html"
CHART = "https://www.arcep.fr/fileadmin/cru-1794928860/reprise/dossiers/frequences/attributions-frequences-operateurs-mobiles-metropole-novembre2020.pdf"
SHARE = "https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/le-partage-dinfrastructures-mobiles.html"
D35 = {6: "https://www.arcep.fr/uploads/tx_gsavis/20-1254.pdf", 240: "https://www.arcep.fr/uploads/tx_gsavis/20-1255.pdf",
       23: "https://www.arcep.fr/uploads/tx_gsavis/20-1256.pdf", 137: "https://www.arcep.fr/uploads/tx_gsavis/20-1257.pdf"}
OPS = {6: "Bouygues Telecom", 23: "Orange", 137: "SFR", 240: "Free Mobile"}

# technology -> band code used by system_map / band_3gpp, per band
BAND = {
    "700": {"LTE": "B28", "NR": "n28"},
    "800": {"LTE": "B20"},
    "900": {"GSM": "B8", "UMTS": "B8", "LTE": "B8"},
    "1800": {"GSM": "B3", "LTE": "B3"},
    "2100": {"UMTS": "B1", "LTE": "B1", "NR": "n1"},
    "2600": {"LTE": "B7"},
    "3500": {"NR": "n78"},
    "1900TDD": {"UMTS": "B33"},
}
SPACING = {"700": 55, "800": -41, "900": 45, "1800": 95, "2100": 190, "2600": 120}

rows = []


def fdd(adm, band, ul0, ul1, valid_from, valid_to, url, note, sharing="own", source_date=""):
    for tech, code in BAND[band].items():
        sp = SPACING[band]
        rows.append(dict(adm_id=adm, operator=OPS[adm], technology=tech, band_3gpp=code, duplex="FDD",
                         ul_start_mhz=ul0, ul_end_mhz=ul1, dl_start_mhz=round(ul0 + sp, 1), dl_end_mhz=round(ul1 + sp, 1),
                         sharing=sharing, valid_from=valid_from, valid_to=valid_to, source_url=url,
                         source_date=source_date, note=note))


def tdd(adm, band, f0, f1, valid_from, valid_to, url, note, source_date=""):
    for tech, code in BAND[band].items():
        rows.append(dict(adm_id=adm, operator=OPS[adm], technology=tech, band_3gpp=code, duplex="TDD",
                         ul_start_mhz="", ul_end_mhz="", dl_start_mhz=f0, dl_end_mhz=f1,
                         sharing="own", valid_from=valid_from, valid_to=valid_to, source_url=url,
                         source_date=source_date, note=note))


# 700 MHz: unchanged since the 2015 award. Expiry 07/12/2035 (PAT).
for adm, ul0, ul1, dec in [(137, 703, 708, "2015-1569"), (23, 708, 718, "2015-1568"),
                           (6, 718, 723, "2015-1566"), (240, 723, 733, "2015-1567")]:
    fdd(adm, "700", ul0, ul1, "", "2035-12-07", CHART,
        f"position from ARCEP chart; decision {dec}, expiry from PAT; start date not established (2015 award)")

# 800 MHz: Bouygues, SFR, Orange; Free holds none. Expiry 16/01/2032 (PAT).
for adm, ul0, ul1, dec in [(6, 832, 842, "2012-0037"), (137, 842, 852, "2012-0039"), (23, 852, 862, "2012-0038")]:
    fdd(adm, "800", ul0, ul1, "", "2032-01-16", CHART,
        f"position from ARCEP chart; decision {dec}, expiry from PAT; start date not established (2012 award)")

# 900 MHz: three layouts (CHART). Edges = 880.1 + widths (0.1 MHz guard at each band edge,
# consistent with the 914.9 upper edge declared to ANFR).
EXP900 = {6: "2034-12-08", 23: "2031-03-24", 137: "2031-03-24", 240: "2031-03-24"}
DEC900 = {6: "2018-1390", 23: "2018-1392", 137: "2018-1393", 240: "2018-1391"}
layouts_900 = [
    ("", "2021-03-24", [(6, 9.8), (23, 10), (240, 5), (137, 10)], "layout until 24/03/2021"),
    ("2021-03-25", "2025-02-07", [(6, 9.8), (23, 8.7), (240, 7.6), (137, 8.7)], "layout 25/03/2021-08/02/2025"),
    ("2025-02-08", None, [(6, 8.7), (23, 8.7), (240, 8.7), (137, 8.7)], "layout from 08/02/2025"),
]
for vf, vt, blocks, label in layouts_900:
    f = 880.1
    for adm, w in blocks:
        to = vt or EXP900[adm]
        extra = "; part of Free's block runs to 08/12/2034 (2018-1391)" if adm == 240 and vt is None else ""
        fdd(adm, "900", round(f, 1), round(f + w, 1), vf, to, CHART,
            f"{label}; edges from ARCEP chart widths starting at 880.1 MHz; decision {DEC900[adm]}{extra}")
        f += w

# 1800 MHz: unchanged on all chart pages. Expiries from PAT.
for adm, ul0, ul1, exp, dec in [(23, 1710, 1730, "2031-03-24", "2018-1392"), (137, 1730, 1750, "2031-03-24", "2018-1393"),
                                (240, 1750, 1765, "2031-10-11", "2014-1542"), (6, 1765, 1785, "2034-12-08", "2018-1390")]:
    fdd(adm, "1800", ul0, ul1, "", exp, CHART,
        f"position from ARCEP chart (unchanged since 2020 at least); decision {dec}; start date not established")

# 2.1 GHz FDD: layout until 20/08/2021, then 4 x 14.8 MHz from 21/08/2021 (CHART).
EXP21 = {6: "2032-12-11", 23: "2031-08-20", 137: "2031-08-20", 240: "2031-08-20"}
DEC21 = {6: "2018-1390", 23: "2018-1392", 137: "2018-1393", 240: "2018-1391"}
for adm, ul0, ul1 in [(137, 1920.5, 1935.3), (6, 1935.3, 1950.1), (23, 1950.1, 1954.9),
                      (240, 1954.9, 1959.9), (137, 1959.9, 1964.9), (23, 1964.9, 1979.7)]:
    fdd(adm, "2100", ul0, ul1, "", "2021-08-20", CHART,
        "layout until 20/08/2021 (ARCEP chart); edges consistent with ANFR declarations; start date not established")
for adm, ul0, ul1 in [(137, 1920.5, 1935.3), (6, 1935.3, 1950.1), (240, 1950.1, 1964.9), (23, 1964.9, 1979.7)]:
    fdd(adm, "2100", ul0, ul1, "2021-08-21", EXP21[adm], CHART,
        f"layout from 21/08/2021: 4 x 14.8 MHz (ARCEP chart); decision {DEC21[adm]}, expiry from PAT")

# 1900-1920 MHz TDD (UMTS TDD): Orange and SFR until 20/08/2021, Bouygues until 11/12/2022 (CHART).
tdd(6, "1900TDD", 1900, 1905, "", "2022-12-11", CHART, "UMTS TDD block shown until 11/12/2022 (ARCEP chart footnote)")
tdd(23, "1900TDD", 1910, 1915, "", "2021-08-20", CHART, "UMTS TDD block shown on chart pages up to 20/08/2021 only")
tdd(137, "1900TDD", 1915, 1920, "", "2021-08-20", CHART, "UMTS TDD block shown on chart pages up to 20/08/2021 only")

# 2.6 GHz: unchanged since the 2011 award. Expiry 10/10/2031 (PAT).
for adm, ul0, ul1, dec in [(137, 2500, 2515, "2011-1171"), (23, 2515, 2535, "2011-1170"),
                           (6, 2535, 2550, "2011-1168"), (240, 2550, 2570, "2011-1169")]:
    fdd(adm, "2600", ul0, ul1, "", "2031-10-10", CHART,
        f"position from ARCEP chart; decision {dec}, expiry from PAT; start date not established (2011 award)")

# 3.5 GHz: verbatim from the decisions (article 2), valid 18/11/2020 - 17/11/2035.
for adm, f0, f1, dec in [(137, 3490, 3570, "2020-1257"), (6, 3570, 3640, "2020-1254"),
                         (240, 3640, 3710, "2020-1255"), (23, 3710, 3800, "2020-1256")]:
    tdd(adm, "3500", f0, f1, "2020-11-18", "2035-11-17", D35[adm],
        f"decision {dec} article 2 (verbatim block)", source_date="2020-11-12")

# 4-operator pooled carriers (MOCN on mutualised sites, SHARE). ARCEP publishes no edges:
# these are the edges all four operators declare identically to ANFR on ~7,000 supports.
for adm in (6, 23, 137, 240):
    fdd(adm, "800", 834.5, 854.5, "", "", SHARE,
        "pooled carrier, edges observed in ANFR (not published by ARCEP); MOCN on 4-operator sites; start date not established",
        sharing="pooled_4op")
    rows.append(dict(adm_id=adm, operator=OPS[adm], technology="LTE", band_3gpp="B28", duplex="FDD",
                     ul_start_mhz=705.5, ul_end_mhz=725.5, dl_start_mhz=760.5, dl_end_mhz=780.5,
                     sharing="pooled_4op", valid_from="", valid_to="", source_url=SHARE, source_date="",
                     note="pooled carrier, edges observed in ANFR (not published by ARCEP); MOCN on 4-operator sites; start date not established"))

fields = ["adm_id", "operator", "technology", "band_3gpp", "duplex", "ul_start_mhz", "ul_end_mhz", "dl_start_mhz",
          "dl_end_mhz", "sharing", "valid_from", "valid_to", "source_url", "source_date", "note"]
w = csv.DictWriter(open(sys.argv[1], "w", newline="", encoding="utf-8"), fieldnames=fields, lineterminator="\n")
w.writeheader()
rows.sort(key=lambda r: (r["adm_id"], r["band_3gpp"], r["technology"], r["valid_from"] or "0000", str(r["ul_start_mhz"] or r["dl_start_mhz"])))
w.writerows(rows)
print(len(rows), "rows")
