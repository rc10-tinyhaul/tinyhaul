import json
import os

from omx_loading import dataset as d


def make(root, episodes=None):
    os.makedirs(root / 'meta')
    if episodes is not None:
        (root / 'meta' / 'info.json').write_text(json.dumps({'total_episodes': episodes}))


def test_state(tmp_path):
    assert d.state(str(tmp_path / 'none')) == 'new'
    make(tmp_path / 'started', 0)                # 시연을 저장하기 전에 끝난 기록
    assert d.state(str(tmp_path / 'started')) == 'empty'
    make(tmp_path / 'full', 30)
    assert d.state(str(tmp_path / 'full')) == 30
    (tmp_path / 'bare').mkdir()
    assert d.state(str(tmp_path / 'bare')) == 'empty'
    make(tmp_path / 'odd')                       # 정보 파일이 없는데 다른 것이 들어 있음
    assert d.state(str(tmp_path / 'odd')) == 'unknown'
    make(tmp_path / 'broken')
    (tmp_path / 'broken' / 'meta' / 'info.json').write_text('{')
    assert d.state(str(tmp_path / 'broken')) == 'unknown'


def test_set_aside_keeps_data(tmp_path):
    make(tmp_path / 'charge_A', 30)
    first = d.set_aside(str(tmp_path / 'charge_A') + '/', now=0)
    assert not (tmp_path / 'charge_A').exists()
    assert first.startswith(str(tmp_path / 'charge_A.old-'))
    assert d.state(first) == 30
    make(tmp_path / 'charge_A', 5)               # 같은 초에 한 번 더 치워도 앞의 것을 덮지 않음
    second = d.set_aside(str(tmp_path / 'charge_A'), now=0)
    assert second != first and d.state(first) == 30 and d.state(second) == 5
