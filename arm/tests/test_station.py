import json
import threading
import urllib.error
import urllib.request

import pytest

from omx_loading.station import PHASES, FakeExecutor, Station, main, serve


@pytest.fixture
def server():
    made = []

    def start(seconds=0.05, result='ok', kinds=('load',)):
        station = Station(FakeExecutor(seconds, result), kinds)
        httpd = serve(station, '127.0.0.1', 0)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        made.append((station, httpd))
        return station, f'http://127.0.0.1:{httpd.server_address[1]}'

    yield start
    for station, httpd in made:
        station.stop()
        httpd.shutdown()
        httpd.server_close()


def call(url, method='GET', body=None):
    data = json.dumps(body).encode() if body is not None else (b'' if method == 'POST' else None)
    request = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_load_runs_and_reports_ok(server):
    station, url = server()
    assert call(url + '/state') == (200, {'state': 'idle', 'job': None, 'result': None, 'clear': True,
                                         'phase': None})
    code, body = call(url + '/load', 'POST', {'mission': 'm-0001', 'item': 'red', 'slot': 0})
    assert code == 200 and body == {'job': 'j-1'}
    assert station.wait()
    assert call(url + '/state')[1] == {'state': 'idle', 'job': 'j-1', 'result': 'ok', 'clear': True,
                                      'phase': None}


def test_busy_rejects_second_load_and_is_not_clear(server):
    station, url = server(seconds=1.0)
    assert call(url + '/load', 'POST', {})[0] == 200
    state = call(url + '/state')[1]
    assert state['state'] == 'busy' and state['clear'] is False and state['result'] is None
    code, body = call(url + '/load', 'POST', {})
    assert code == 409 and body['error'] == 'busy'


def test_stop_halts_and_needs_human(server):
    station, url = server(seconds=5.0)
    call(url + '/load', 'POST', {})
    assert call(url + '/stop', 'POST') == (200, {'state': 'stopped'})
    assert call(url + '/state')[1] == {'state': 'stopped', 'job': 'j-1', 'result': 'need_human', 'clear': False,
                                      'phase': None}
    # 멈춘 뒤에는 다시 요청할 수 있다 (사람이 확인한 뒤 보낸다)
    assert call(url + '/load', 'POST', {})[1] == {'job': 'j-2'}


def test_failed_result_is_clear_but_need_human_is_not(server):
    station, url = server(result='failed')
    call(url + '/load', 'POST', {})
    station.wait()
    assert call(url + '/state')[1]['result'] == 'failed' and call(url + '/state')[1]['clear'] is True
    station2, url2 = server(result='need_human')
    call(url2 + '/load', 'POST', {})
    station2.wait()
    assert call(url2 + '/state')[1]['clear'] is False


def test_unknown_path_and_bad_json(server):
    station, url = server()
    assert call(url + '/nope')[0] == 404
    request = urllib.request.Request(url + '/load', data=b'{not json', method='POST')
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert error.value.code == 400


def test_charge_reports_phases_in_order(server):
    station, url = server(seconds=0.5, kinds=('charge',))
    assert call(url + '/charge', 'POST', {'truck': 'pinky1'}) == (200, {'job': 'j-1'})
    seen = []
    while station.snapshot()['state'] == 'busy':
        phase = call(url + '/state')[1]['phase']
        if phase and (not seen or seen[-1] != phase):
            seen.append(phase)
    assert seen and list(PHASES['charge'][:len(seen)]) == seen[:len(PHASES['charge'])]
    assert 'holding' in seen
    assert call(url + '/state')[1] == {'state': 'idle', 'job': 'j-1', 'result': 'ok', 'clear': True,
                                      'phase': None}


def test_place_serves_only_its_kinds(server):
    station, url = server(kinds=('charge',))
    assert call(url + '/load', 'POST', {})[0] == 404
    assert call(url + '/charge', 'POST', {})[0] == 200
    station.wait()
    assert call(url + '/charge', 'POST', {})[1] == {'job': 'j-2'}


def test_charge_busy_and_stop_keeps_the_phase(server):
    station, url = server(seconds=5.0, kinds=('charge',))
    call(url + '/charge', 'POST', {'truck': 'pinky1'})
    assert call(url + '/charge', 'POST', {'truck': 'pinky2'})[0] == 409
    assert call(url + '/stop', 'POST') == (200, {'state': 'stopped'})
    state = call(url + '/state')[1]
    assert state['state'] == 'stopped' and state['phase'] == 'inserting' and state['clear'] is False


def test_signal_to_fake_executor_is_not_used_and_bad_body_is_refused(server):
    station, url = server(seconds=1.0, kinds=('charge',))
    call(url + '/charge', 'POST', {'truck': 'pinky1'})
    assert call(url + '/signal', 'POST', {'plug': 'ok'}) == (200, {'accepted': False, 'phase': 'inserting'})
    assert call(url + '/signal', 'POST', {'plug': 'maybe'})[0] == 400
    assert call(url + '/signal', 'POST', {})[0] == 400


def test_policy_executor_without_its_kind_is_an_error(tmp_path):
    from omx_loading.policy_executor import PolicyExecutor
    station = Station(PolicyExecutor({}), ('load',))
    station.load({})
    assert station.wait()
    assert station.snapshot() == {'state': 'error', 'job': 'j-1', 'result': 'need_human', 'clear': False,
                                  'phase': None}


def test_unknown_place_is_refused():
    with pytest.raises(SystemExit):
        main(['--place', 'nowhere'])
