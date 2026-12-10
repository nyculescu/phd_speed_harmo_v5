"""Plant c4: the field rule for the ramp-split levels. Planted data only."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis" / "c4"))
import ramp_levels as rl     # noqa: E402

XML = """<x><corridor route='A' dir='NB'>
 <r_node name='e1' n_type='Entrance' label='First' lon='0.0' lat='45.0'><detector name='1' category='Passage'/><detector name='2' category='Queue'/><detector name='3' category='Bypass'/></r_node>
 <r_node name='x1' n_type='Exit' lon='0.0' lat='45.002'/>
 <r_node name='s1' n_type='Station' station_id='S1' lon='0.0' lat='45.005'><detector name='10' lane='1'/><detector name='11' lane='2'/><detector name='12' category='Velocity'/></r_node>
 <r_node name='e2' n_type='Entrance' label='Merge only' lon='0.0' lat='45.01'><detector name='4' category='Merge'/></r_node>
 <r_node name='s2' station_id='S2' lon='0.0' lat='45.05'><detector name='20' lane='1'/></r_node>
 <r_node name='e3' n_type='Entrance' label='No detector' lon='0.0' lat='45.06'/>
</corridor></x>"""


def test_a_site_is_an_entrance_with_its_nearest_station_within_reach():
    s = rl.sites(ET.fromstring(XML))
    assert len(s) == 1     # the second entrance's station is over 1.5 km away, the third has no detector
    assert s[0]["ramp"] == ["1", "3"] and s[0]["lanes"] == ["10", "11"] and s[0]["station"] == "S1" and s[0]["exits_between"] == 1
    assert s[0]["km"] == pytest.approx(0.556, abs=0.01)


def test_five_minute_sums_drop_an_interval_with_a_missing_sample():
    x = [1] * 2880
    x[rl.FIRST + 3] = None
    x[rl.FIRST + 25] = -1
    f = rl.five_min(x)
    assert len(f) == (rl.LAST - rl.FIRST) // rl.STEP and f[0] is None and f[1] == 10 and f[2] is None and f[3] == 10


def test_only_busy_valid_intervals_give_a_share():
    ramp = [[30, 30, None, 30]]
    station = [[150, 60, 150, 150], [150, 60, 150, 200]]     # per lane and hour: 1,800, 720, 1,800, 2,100
    assert rl.shares(ramp, station, 2) == [(pytest.approx(0.1), 360.0)]


def test_levels_need_enough_sites_and_round_to_whole_per_cent():
    assert rl.levels([0.1] * 9) is None
    med = [0.01 * i for i in range(1, 12)]     # 0.01 ... 0.11
    assert rl.levels(med) == {"low": 0.02, "normal": 0.06, "high": 0.10}
    assert rl.percentile([1.0, 2.0, 4.0], 75.0) == pytest.approx(3.0)
