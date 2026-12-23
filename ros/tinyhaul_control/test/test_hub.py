"""게이트웨이의 HTTP 쪽. ROS 없이 돈다."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from tinyhaul_control.hub import Hub, check, serve


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'index.html').write_text('<title>관제</title>', encoding='utf-8')
    (tmp_path / 'app.js').write_text('// app', encoding='utf-8')
    (tmp_path / 'secret.txt').write_text('no', encoding='utf-8')
    hub, sent = Hub(), []
    server = serve(hub, sent.append, str(tmp_path), {'board': {'width': 2500}}, '127.0.0.1', 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_address[1]}', hub, sent
    server.shutdown()
    server.server_close()


def post(url, body):
    request = urllib.request.Request(url + '/api/command', data=body, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=3) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_check_keeps_only_known_fields():
    assert check({'cmd': 'order', 'count': 2, 'extra': 1}) == {'cmd': 'order', 'count': 2}
    assert check({'cmd': 'ack', 'truck': 'pinky1', 'skip': True}) == {'cmd': 'ack', 'truck': 'pinky1', 'skip': True}
    assert check({'cmd': 'resume'}) == {'cmd': 'resume'}


@pytest.mark.parametrize('command', [None, [], {}, {'cmd': 'go', 'truck': 'pinky1', 'place': 'dock'},
                                     {'cmd': 'ack'}, {'cmd': 'cancel', 'mission': 7}])
def test_check_refuses_what_the_screen_may_not_send(command):
    with pytest.raises(ValueError):
        check(command)


def test_pages_and_base(site):
    url, _, _ = site
    with urllib.request.urlopen(url + '/', timeout=3) as r:
        assert '관제' in r.read().decode() and r.headers['Content-Type'].startswith('text/html')
    with urllib.request.urlopen(url + '/app.js', timeout=3) as r:
        assert r.headers['Content-Type'].startswith('text/javascript')
    with urllib.request.urlopen(url + '/api/base', timeout=3) as r:
        assert json.loads(r.read()) == {'board': {'width': 2500}}
    for path in ('/secret.txt', '/../hub.py', '/nothing'):
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(url + path, timeout=3)
        assert error.value.code == 404


def test_command_is_passed_on_or_refused(site):
    url, _, sent = site
    assert post(url, b'{"cmd": "stop"}') == (200, {'sent': {'cmd': 'stop'}})
    assert post(url, b'{"cmd": "go", "truck": "pinky1", "place": "dock"}')[0] == 400
    assert post(url, b'not json')[0] == 400
    assert sent == [{'cmd': 'stop'}]


def test_events_send_the_last_value_first_then_new_ones(site):
    url, hub, _ = site
    hub.publish('state', {'stopped': False})
    hub.publish('state', {'stopped': True})          # 마지막 값만 남는다
    with urllib.request.urlopen(url + '/api/events', timeout=3) as r:
        assert r.headers['Content-Type'].startswith('text/event-stream')
        assert r.readline() == b'event: state\n'
        assert json.loads(r.readline().decode().removeprefix('data: ')) == {'stopped': True}
        r.readline()
        hub.publish('poses', {'pinky1': {'x': 1.0, 'y': 2.0, 'yaw': 0.0, 'plan': []}})
        assert r.readline() == b'event: poses\n'
        assert json.loads(r.readline().decode().removeprefix('data: '))['pinky1']['x'] == 1.0
