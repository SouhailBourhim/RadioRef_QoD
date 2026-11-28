"""Folium map of one site, to check the rebuilt sectors by eye.

Draws, from the ref model:
- the site's support, with its role, environment and configuration;
- one wedge per sector (65 degrees wide, centred on the sector azimuth), with its
  antennas and radiating layers;
- one line per antenna along its declared azimuth (an AAS that does not follow its
  panel shows up as a line out of its wedge);
- the operator's other sites within a radius, and the other operators on the support.
"""

from __future__ import annotations

import html
import math
from datetime import date
from pathlib import Path

from radioref_qod.db import connect

SECTOR_COLOURS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#8c564b", "#e377c2", "#17becf"]
WEDGE_RADIUS_M = 400
WEDGE_WIDTH_DEG = 65
ANTENNA_LINE_M = 550


def _offset(lat: float, lon: float, azimuth_deg: float, distance_m: float) -> tuple[float, float]:
    """Point at distance_m along azimuth_deg from (lat, lon); flat-earth, fine below 1 km."""
    a = math.radians(azimuth_deg)
    dlat = distance_m * math.cos(a) / 111_320
    dlon = distance_m * math.sin(a) / (111_320 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def _wedge(lat: float, lon: float, azimuth_deg: float) -> list[tuple[float, float]]:
    half = WEDGE_WIDTH_DEG / 2
    arc = [_offset(lat, lon, azimuth_deg - half + i * WEDGE_WIDTH_DEG / 16, WEDGE_RADIUS_M) for i in range(17)]
    return [(lat, lon), *arc, (lat, lon)]


def _latest_release(conn) -> date:
    return conn.execute("select max(release_id) from ref.site").fetchone()[0]


def load_site(sta_nm_anfr: str, release_id: date | None = None, radius_m: int = 5000) -> dict:
    with connect() as conn:
        release_id = release_id or _latest_release(conn)
        row = conn.execute(
            """
            select s.sta_nm_anfr, s.operator_name, s.adm_id, s.sup_id, s.site_role, s.environment,
                   s.nature_label, s.support_height_m, s.com_code, s.lat, s.lon, c.config
            from ref.site s
            left join ref.site_config c using (release_id, sta_nm_anfr)
            where s.release_id = %s and s.sta_nm_anfr = %s
            """,
            (release_id, sta_nm_anfr),
        ).fetchone()
        if row is None:
            raise LookupError(f"site {sta_nm_anfr} not found in ref.site for release {release_id}")
        cols = ["sta_nm_anfr", "operator", "adm_id", "sup_id", "site_role", "environment",
                "nature", "support_height_m", "com_code", "lat", "lon", "config"]
        site = dict(zip(cols, row))
        site["release_id"] = release_id

        site["sectors"] = conn.execute(
            """
            select se.sector_no, se.sector_id, se.azimuth_deg, se.n_antennas, se.aas_offset_deg,
                   string_agg(distinct c.layer, ' ' order by c.layer) filter (where c.status = 'radiating')
            from ref.sector se
            left join ref.cell c on c.release_id = se.release_id and c.sector_id = se.sector_id
            where se.release_id = %s and se.sta_nm_anfr = %s
            group by 1, 2, 3, 4, 5
            order by 1
            """,
            (release_id, sta_nm_anfr),
        ).fetchall()

        site["antennas"] = conn.execute(
            """
            select a.aer_id, a.antenna_role, a.azimuth_deg, a.height_m, a.antenna_type_label, a.systems,
                   sc.sector_id
            from ref.antenna a
            left join staging.int_sector_clusters sc using (release_id, sta_nm_anfr, aer_id)
            where a.release_id = %s and a.sta_nm_anfr = %s
            order by a.aer_id
            """,
            (release_id, sta_nm_anfr),
        ).fetchall()

        site["neighbours"] = conn.execute(
            """
            select o.sta_nm_anfr, o.site_role, o.lat, o.lon, o.n_sectors,
                   round(st_distance(o.geom_2154, s.geom_2154)) as dist_m
            from ref.site s
            join ref.site o
              on o.release_id = s.release_id and o.adm_id = s.adm_id and o.sta_nm_anfr <> s.sta_nm_anfr
             and st_dwithin(o.geom_2154, s.geom_2154, %s)
            where s.release_id = %s and s.sta_nm_anfr = %s
            order by dist_m
            """,
            (radius_m, release_id, sta_nm_anfr),
        ).fetchall()

        site["co_sited"] = conn.execute(
            """
            select distinct o.sta_nm_anfr, o.operator_name
            from ref.antenna a
            join ref.antenna b on b.release_id = a.release_id and b.sup_id = a.sup_id and b.sta_nm_anfr <> a.sta_nm_anfr
            join ref.site o on o.release_id = b.release_id and o.sta_nm_anfr = b.sta_nm_anfr
            where a.release_id = %s and a.sta_nm_anfr = %s
            order by 2
            """,
            (release_id, sta_nm_anfr),
        ).fetchall()
    return site


def render(site: dict, out: Path) -> Path:
    import folium

    lat, lon = float(site["lat"]), float(site["lon"])
    # The maps are opened as local files: OpenStreetMap's own tile servers refuse requests
    # without a Referer (403 "Access blocked"), and CARTO now needs an API key, so use
    # Esri tiles (no key): a street map and satellite imagery to see the mast itself.
    m = folium.Map(location=[lat, lon], zoom_start=15, tiles=None, control_scale=True)
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
    folium.TileLayer(tiles=esri.format("World_Street_Map"), attr="Tiles &copy; Esri",
                     name="Map (Esri)", max_zoom=19).add_to(m)
    folium.TileLayer(tiles=esri.format("World_Imagery"), attr="Tiles &copy; Esri, Maxar, Earthstar Geographics",
                     name="Satellite (Esri)", max_zoom=19).add_to(m)
    colour = {}

    for i, (no, sector_id, az, n_ant, aas_offset, layers) in enumerate(site["sectors"]):
        colour[sector_id] = SECTOR_COLOURS[i % len(SECTOR_COLOURS)]
        tip = (f"Sector {no} - {float(az):.0f}&deg; - {n_ant} antenna(s)<br>"
               f"{html.escape(layers or 'no radiating cell')}"
               + (f"<br>AAS offset {float(aas_offset):.1f}&deg;" if aas_offset is not None else ""))
        folium.Polygon(_wedge(lat, lon, float(az)), color=colour[sector_id], weight=2,
                       fill=True, fill_opacity=0.25, tooltip=tip).add_to(m)

    for aer_id, role, az, height, type_label, systems, sector_id in site["antennas"]:
        if az is None or role in ("omni", "indoor"):
            continue
        end = _offset(lat, lon, float(az), ANTENNA_LINE_M)
        dash = "6 6" if role == "fh_dish" else None
        folium.PolyLine([(lat, lon), end], color=colour.get(sector_id, "#555555"), weight=2, dash_array=dash,
                        tooltip=html.escape(f"AER {aer_id} - {role} - {float(az):.0f} deg - {height} m - "
                                            f"{type_label} - {systems or ''}")).add_to(m)

    co_sited = ", ".join(f"{op} ({sta})" for sta, op in site["co_sited"]) or "none"
    popup = (f"<b>{site['sta_nm_anfr']}</b> - {html.escape(site['operator'])}<br>"
             f"release {site['release_id']}<br>role {site['site_role']} - {site['environment']}<br>"
             f"{html.escape(site['nature'] or '')}, {site['support_height_m']} m, commune {site['com_code']}<br>"
             f"{html.escape(site['config'] or '')}<br>co-sited: {html.escape(co_sited)}")
    folium.Marker([lat, lon], popup=folium.Popup(popup, max_width=420),
                  icon=folium.Icon(color="black", icon="signal", prefix="fa")).add_to(m)

    for sta, role, nlat, nlon, n_sectors, dist in site["neighbours"]:
        folium.CircleMarker([float(nlat), float(nlon)], radius=5, color="#333333", fill=True, fill_opacity=0.7,
                            tooltip=f"{sta} - {role} - {n_sectors} sector(s) - {int(dist)} m").add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    out.parent.mkdir(parents=True, exist_ok=True)
    m.save(str(out))
    return out
