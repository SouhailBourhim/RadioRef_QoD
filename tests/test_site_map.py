"""Geometry helpers of the site map (no database)."""

import math

import pytest

from radioref_qod.report.site_map import WEDGE_RADIUS_M, _offset, _wedge


def _dist_m(lat1, lon1, lat2, lon2):
    dy = (lat2 - lat1) * 111_320
    dx = (lon2 - lon1) * 111_320 * math.cos(math.radians(lat1))
    return math.hypot(dx, dy)


@pytest.mark.parametrize("azimuth, dlat_sign, dlon_sign", [(0, 1, 0), (90, 0, 1), (180, -1, 0), (270, 0, -1)])
def test_offset_follows_the_compass(azimuth, dlat_sign, dlon_sign):
    lat, lon = 48.11, -1.68  # Rennes
    lat2, lon2 = _offset(lat, lon, azimuth, 500)
    assert round(_dist_m(lat, lon, lat2, lon2)) == 500
    assert (lat2 > lat) - (lat2 < lat) == dlat_sign if dlat_sign else abs(lat2 - lat) < 1e-9
    assert (lon2 > lon) - (lon2 < lon) == dlon_sign if dlon_sign else abs(lon2 - lon) < 1e-9


def test_wedge_is_closed_and_on_the_radius():
    lat, lon = 48.39, -4.49  # Brest
    pts = _wedge(lat, lon, 120)
    assert pts[0] == pts[-1] == (lat, lon)
    assert all(round(_dist_m(lat, lon, *p)) == WEDGE_RADIUS_M for p in pts[1:-1])
