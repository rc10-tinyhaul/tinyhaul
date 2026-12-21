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


def test_steps_follow_the_dataset_size(tmp_path):
    root = tmp_path / 'charge_plug_20261226_A'
    os.makedirs(root / 'meta')
    (root / 'meta' / 'info.json').write_text(json.dumps({'total_episodes': 50, 'total_frames': 30000}))
    assert d.frames(root) == 30000
    assert d.steps(30000) == (18800, 4700)                # 5 × 30000 ÷ 8 = 18750 → 100 단위로 올림
    assert d.steps(30000, epochs=10, batch=4) == (75000, 18750)
    assert d.steps(10) == (100, 25)                        # 아주 작은 데이터셋도 100 스텝은 돌림


def test_steps_command(tmp_path, capsys):
    root = tmp_path / 'x'
    os.makedirs(root / 'meta')
    (root / 'meta' / 'info.json').write_text(json.dumps({'total_frames': 896}))
    assert d.main(['steps', str(root)]) == 0
    assert capsys.readouterr().out.split() == ['600', '150', '896']
    assert d.main(['steps', str(root), '5', '0']) == 2      # 배치 0
    assert d.main(['steps', str(tmp_path / 'none')]) == 1   # 프레임 수를 읽지 못함
    assert d.frames(tmp_path / 'none') is None
