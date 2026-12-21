import pytest

from omx_loading import sets as s

SETS = {
    'A': {'follower_board': 'AAA1', 'leader_board': 'AAA2',
          'cameras': {'top': 'usb-CamTop', 'wrist': 'usb-CamWrist'}, 'exposure': {'top': 'auto', 'wrist': 300}},
    'B': {'follower_board': 'bbb1', 'leader_board': 'BBB2',
          'cameras': {'top': 'usb-CamTopB', 'wrist': 'usb-CamWristB'}},
}
CAMS = {'usb-CamTop': '/v/top', 'usb-CamWrist': '/v/wrist', 'usb-Integrated': '/v/laptop'}


def test_board_and_camera_names():
    assert s.board_serial('/dev/serial/by-id/usb-ROBOTIS_OpenRB-150_82acFC01-if00') == '82ACFC01'
    assert s.board_serial('/dev/serial/by-id/usb-FTDI_something-if00') is None
    assert s.camera_name('/dev/v4l/by-id/usb-Jieli_X-video-index0') == 'usb-Jieli_X'
    assert s.camera_name('/dev/v4l/by-id/usb-Jieli_X-video-index1') is None


def test_detect_one_set():
    name, values = s.detect(SETS, {'AAA1': '/p/f', 'AAA2': '/p/l'}, CAMS)
    assert name == 'A'
    assert values['OMX_FOLLOWER_PORT'] == '/p/f' and values['OMX_LEADER_PORT'] == '/p/l'
    assert values['OMX_CAM_TOP'] == '/v/top' and values['OMX_CAM_WRIST'] == '/v/wrist'
    assert values['OMX_EXPOSURE_WRIST'] == '300' and values['OMX_EXPOSURE_TOP'] == 'auto'


def test_detect_is_case_insensitive_and_defaults_exposure():
    cams = {'usb-CamTopB': '/v/t', 'usb-CamWristB': '/v/w'}
    name, values = s.detect(SETS, {'BBB1': '/p/f', 'BBB2': '/p/l'}, cams)
    assert name == 'B' and values['OMX_EXPOSURE_TOP'] == 'auto'


@pytest.mark.parametrize('boards, message', [
    ({}, '보이지 않습니다'),
    ({'ZZZ': '/p/z'}, '등록되지 않은 보드'),
    ({'AAA1': '/p/f', 'BBB2': '/p/l'}, '섞여'),
    ({'AAA1': '/p/f', 'ZZZ': '/p/z'}, '등록되지 않은 보드'),
    ({'AAA1': '/p/f'}, '조종용 팔'),
])
def test_detect_problems(boards, message):
    with pytest.raises(s.SetError, match=message):
        s.detect(SETS, boards, CAMS)


def test_detect_missing_camera():
    with pytest.raises(s.SetError, match='wrist 카메라'):
        s.detect(SETS, {'AAA1': '/p/f', 'AAA2': '/p/l'}, {'usb-CamTop': '/v/top'})


def test_env_lines_quote_values():
    assert s.env_lines({'X': "a b'c"}) == "export X='a b'\"'\"'c'"


def test_names():
    known = set(SETS)
    assert s.set_of('load_easy_A', known) == 'A'
    assert s.set_of('load_easy', known) is None
    assert s.set_of('act_load_easy_mon1_B', known) == 'B'
    assert s.set_of('_A', known) is None
    # 등록하지 않은 쌍의 이름도 알아봐야 다른 쌍의 데이터에 덧붙이지 않는다
    assert s.set_of('load_easy_C', known) == 'C'
    assert s.set_of('load_easy_mon1', known) is None
    with pytest.raises(s.SetError, match='섞지 않습니다'):
        s.record_name('load_easy_C', 'A', known)
    with pytest.raises(s.SetError, match='allow-other-set'):
        s.robot_name('act_x_C', 'A', known)
    assert s.record_name('load_easy', 'A', known) == 'load_easy_A'
    assert s.record_name('load_easy_A', 'A', known) == 'load_easy_A'
    with pytest.raises(s.SetError, match='섞지 않습니다'):
        s.record_name('load_easy_B', 'A', known)
    assert s.robot_name('act_x', 'A', known) == 'act_x_A'
    with pytest.raises(s.SetError, match='allow-other-set'):
        s.robot_name('act_x_B', 'A', known)
    assert s.robot_name('act_x_B', 'A', known, allow_other=True) == 'act_x_B'


def test_train_name_finds_folder(tmp_path):
    known = set(SETS)
    (tmp_path / 'one_A').mkdir()
    (tmp_path / 'both_A').mkdir()
    (tmp_path / 'both_B').mkdir()
    (tmp_path / 'plain').mkdir()
    assert s.train_name('one', known, tmp_path) == 'one_A'
    assert s.train_name('plain', known, tmp_path) == 'plain'
    assert s.train_name('both_B', known, tmp_path) == 'both_B'
    with pytest.raises(s.SetError, match='여러 쌍'):
        s.train_name('both', known, tmp_path)
    with pytest.raises(s.SetError, match='없습니다'):
        s.train_name('none', known, tmp_path)


def test_save_sets_keeps_header(tmp_path):
    path = tmp_path / 'sets.yaml'
    path.write_text('# 머리말\n# 둘째 줄\n\nsets:\n  A: {}\n', encoding='utf-8')
    sets = s.load_sets(path)
    sets['B'] = {'follower_board': 'X1', 'leader_board': 'X2'}
    s.save_sets(sets, path)
    text = path.read_text(encoding='utf-8')
    assert text.startswith('# 머리말\n# 둘째 줄\n\nsets:')
    assert s.load_sets(path)['B']['leader_board'] == 'X2'


def test_bad_set_name(tmp_path):
    path = tmp_path / 'sets.yaml'
    path.write_text('sets:\n  A-1: {}\n', encoding='utf-8')
    with pytest.raises(s.SetError, match='대문자 한 글자'):
        s.load_sets(path)


def test_repo_sets_file_is_valid():
    sets = s.load_sets()
    assert 'A' in sets
    for cfg in sets.values():
        if cfg:
            assert {'follower_board', 'leader_board', 'cameras'} <= set(cfg)


def test_merge_names(tmp_path):
    known = {'A', 'B'}
    for name in ('charge_plug_20261226_A', 'charge_plug_20261228_A', 'charge_plug_20261226_B', 'old.data'):
        (tmp_path / name).mkdir()
    # 쌍 이름을 빼도 폴더로 찾고, 새 이름에는 같은 쌍을 붙인다
    assert s.merge_names('charge_plug_all', ['charge_plug_20261228', 'charge_plug_20261226_A'], known, tmp_path) == \
        ('charge_plug_all_A', ['charge_plug_20261228_A', 'charge_plug_20261226_A'])
    with pytest.raises(s.SetError, match='쌍이 다른'):
        s.merge_names('x', ['charge_plug_20261228_A', 'charge_plug_20261226_B'], known, tmp_path)
    with pytest.raises(s.SetError, match='새 이름'):
        s.merge_names('x_B', ['charge_plug_20261228_A', 'charge_plug_20261226_A'], known, tmp_path)
    with pytest.raises(s.SetError, match='이미 있습니다'):
        s.merge_names('charge_plug_20261226', ['charge_plug_20261228_A', 'charge_plug_20261226_A'], known, tmp_path)
    with pytest.raises(s.SetError, match='둘 이상'):
        s.merge_names('x', ['charge_plug_20261228_A'], known, tmp_path)
    with pytest.raises(s.SetError, match='두 번'):
        s.merge_names('x', ['charge_plug_20261228_A', 'charge_plug_20261228'], known, tmp_path)
    with pytest.raises(s.SetError, match='어느 쌍'):
        s.merge_names('x', ['charge_plug_20261228_A', 'old.data'], known, tmp_path)
