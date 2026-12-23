"""로봇팔 클라이언트, 기지 배치 도우미, 설정 파일."""

import json
import math
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from tinyhaul_mission.arm_client import ArmClient, ArmError
from tinyhaul_mission.truck import in_zone, load_base, near, place_pose, zone_box

HERE = os.path.dirname(__file__)
BASE = os.path.join(HERE, '..', '..', 'loading_sim', 'config', 'base.yaml')
STATIONS = os.path.join(HERE, '..', 'config', 'stations.yaml')


@pytest.fixture
def controller():
    """409 를 돌려주는 /charge 와 /state 만 있는 작은 서버."""
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._send(200, {'state': 'busy', 'job': 'j-1', 'result': None, 'clear': False,
                             'phase': 'holding'})

        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            self.rfile.read(length)
            self._send(409 if self.path == '/charge' else 200, {'error': 'busy', 'state': 'stopped'})

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_address[1]}'
    server.shutdown()
    server.server_close()


def test_client_reads_state_and_busy(controller):
    arm = ArmClient(controller)
    assert arm.state()['phase'] == 'holding'
    assert arm.request('charge', {'truck': 'pinky1'}) == (409, {'error': 'busy', 'state': 'stopped'})
    assert arm.stop() == {'error': 'busy', 'state': 'stopped'}


def test_client_refused_means_not_reached():
    with socket.socket() as s:                      # 비어 있는 포트를 하나 얻고 닫는다
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    with pytest.raises(ArmError) as error:
        ArmClient(f'http://127.0.0.1:{port}', timeout=0.5).request('charge', {})
    assert error.value.reached is False


@pytest.mark.parametrize('name, kind, port', [('load', 'load', 8091), ('charge', 'charge', 8093)])
def test_station_place_is_inside_its_zone(name, kind, port):
    base = load_base(BASE)
    with open(STATIONS) as f:
        station = yaml.safe_load(f)[name]
    pose = place_pose(base, station['place'])
    box = zone_box(base, station['zone'])
    assert in_zone(pose, box, pose[2], math.radians(station['yaw_tolerance']))
    assert station['kind'] == kind and station['port'] == port


def test_places_in_the_settings_exist_in_the_base():
    base = load_base(BASE)
    with open(STATIONS) as f:
        stations = yaml.safe_load(f)
    with open(os.path.join(os.path.dirname(STATIONS), 'dispatch.yaml')) as f:
        plan = yaml.safe_load(f)
    named = [plan['wait']]
    for station in stations.values():
        named += [station['place']] + station.get('route', [])
    for garage in plan['garage'].values():
        named += [garage['place']] + garage['route']
    assert [place for place in named if place not in base['places']] == []
    assert stations['unload']['enabled'] is False       # 하차를 쓰지 않는 구성이 기본 (UNL-5)


def test_near_checks_distance_and_heading():
    assert near((1.00, 2.05, 0.0), (1.0, 2.0, 0.0), 0.06, math.radians(20))
    assert not near((1.00, 2.07, 0.0), (1.0, 2.0, 0.0), 0.06)
    assert not near((1.00, 2.00, math.pi / 2), (1.0, 2.0, 0.0), 0.06, math.radians(20))


def test_in_zone_checks_box_and_heading():
    box = (1.0, 2.0, 1.0, 1.5)
    assert in_zone((1.5, 1.2, math.pi), box, -math.pi, math.radians(5))      # 180 도와 -180 도는 같다
    assert not in_zone((1.5, 1.2, math.pi / 2), box, math.pi, math.radians(20))
    assert not in_zone((2.1, 1.2, math.pi), box)
