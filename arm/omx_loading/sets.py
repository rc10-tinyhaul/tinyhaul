"""OMX 쌍(작업용 팔 + 조종용 팔 + 카메라 두 대)을 구분합니다.

쌍의 정보는 config/sets.yaml 에 있습니다. 보드 일련번호와 카메라 이름은 PC 가 아니라 장비에 딸린 값이라,
어느 PC 에 꽂아도 같습니다. 실행할 때 꽂혀 있는 보드를 보고 어느 쌍인지 알아냅니다.

데이터셋과 학습 이름 끝에 쌍 이름을 붙여(load_20261219_A) 두 쌍의 데이터가 섞이지 않게 합니다.

명령 (scripts/*.sh 가 부릅니다)
    python3 -m omx_loading.sets env                   꽂힌 쌍을 찾아 셸 변수로 출력
    python3 -m omx_loading.sets record-name NAME      기록할 데이터셋 이름 (쌍 이름을 붙임)
    python3 -m omx_loading.sets robot-name NAME       재생·추론에 쓸 이름. 다른 쌍의 것이면 멈춤
    python3 -m omx_loading.sets train-name NAME       학습할 데이터셋 이름 (로봇 없이, 있는 폴더로 찾음)
    python3 -m omx_loading.sets merge-names NEW NAME NAME...
                                                      합칠 때의 이름. 첫 줄은 새 이름, 다음 줄부터 합칠 데이터셋
"""
import glob
import os
import re
import shlex
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SETS_FILE = ROOT / 'config' / 'sets.yaml'
SERIAL_GLOB = '/dev/serial/by-id/*OpenRB*'
CAMERA_GLOB = '/dev/v4l/by-id/*-video-index0'
BOARD_RE = re.compile(r'usb-ROBOTIS_OpenRB-150_([0-9A-Fa-f]+)-if\d+$')
CAMERA_RE = re.compile(r'^(.*)-video-index0$')
SET_NAME_RE = re.compile(r'^[A-Z]$')  # 쌍 이름은 대문자 한 글자
CAMERA_ROLES = ('top', 'wrist')


class SetError(Exception):
    """사람이 손대야 하는 문제. 메시지를 그대로 보여 줍니다."""


# ---- 쌍 목록

def load_sets(path=SETS_FILE):
    data = yaml.safe_load(Path(path).read_text(encoding='utf-8')) or {}
    sets = data.get('sets') or {}
    for name in sets:
        if not SET_NAME_RE.match(str(name)):
            raise SetError(f'{path}: 쌍 이름 "{name}" 은 대문자 한 글자(A, B, …)로 씁니다')
    return {str(k): (v or {}) for k, v in sets.items()}


def save_sets(sets, path=SETS_FILE):
    """쌍 목록을 씁니다. 파일 맨 위의 주석은 그대로 둡니다."""
    path = Path(path)
    header = []
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('#') or not line.strip():
                header.append(line)
            else:
                break
    body = yaml.safe_dump({'sets': sets}, allow_unicode=True, sort_keys=False, default_flow_style=False)
    path.write_text('\n'.join(header).rstrip() + ('\n\n' if header else '') + body, encoding='utf-8')


# ---- 꽂혀 있는 장치

def board_serial(path):
    """/dev/serial/by-id 의 이름에서 OpenRB-150 일련번호를 꺼냅니다."""
    m = BOARD_RE.search(os.path.basename(path))
    return m.group(1).upper() if m else None


def camera_name(path):
    """/dev/v4l/by-id 의 이름에서 '-video-index0' 앞부분을 꺼냅니다."""
    m = CAMERA_RE.match(os.path.basename(path))
    return m.group(1) if m else None


def connected_boards(pattern=SERIAL_GLOB):
    """{일련번호: 경로}"""
    return {s: p for p in sorted(glob.glob(pattern)) if (s := board_serial(p))}


def connected_cameras(pattern=CAMERA_GLOB):
    """{카메라 이름: 경로}"""
    return {n: p for p in sorted(glob.glob(pattern)) if (n := camera_name(p))}


# ---- 쌍 찾기

def detect(sets, boards, cameras):
    """꽂힌 보드와 카메라로 쌍을 찾아 (쌍 이름, 값들) 을 돌려줍니다. 안 되면 SetError."""
    if not boards:
        raise SetError('팔의 제어 보드(OpenRB-150)가 보이지 않습니다. USB 케이블과 작업용 팔의 전원을 확인합니다.')
    owner = {}
    for name, cfg in sets.items():
        for role in ('follower_board', 'leader_board'):
            if cfg.get(role):
                owner[str(cfg[role]).upper()] = (name, role)
    found = {s: owner.get(s) for s in boards}
    unknown = [s for s, o in found.items() if o is None]
    names = sorted({o[0] for o in found.values() if o})
    if unknown and not names:
        raise SetError(f'등록되지 않은 보드입니다({", ".join(unknown)}). 새 쌍이면 '
                       'python scripts/register_set.py 로 등록합니다.')
    if len(names) > 1:
        detail = ', '.join(f'{s[:8]}…={o[0]}' for s, o in found.items() if o)
        raise SetError(f'두 쌍의 보드가 섞여 꽂혀 있습니다({detail}). 한 PC 에는 한 쌍만 꽂습니다.')
    if unknown:
        raise SetError(f'쌍 {names[0]} 의 보드와 함께 등록되지 않은 보드({", ".join(unknown)})가 꽂혀 있습니다.')
    name = names[0]
    cfg = sets[name]
    roles = {o[1] for o in found.values()}
    missing_arms = [r for r in ('follower_board', 'leader_board') if r not in roles]
    if missing_arms:
        label = {'follower_board': '작업용 팔', 'leader_board': '조종용 팔'}
        raise SetError(f'쌍 {name} 의 {", ".join(label[r] for r in missing_arms)}이 보이지 않습니다. '
                       'USB 케이블(작업용 팔은 12 V 전원도)을 확인합니다.')
    cams = cfg.get('cameras') or {}
    paths = {}
    for role in CAMERA_ROLES:
        want = cams.get(role)
        if not want:
            raise SetError(f'config/sets.yaml 의 쌍 {name} 에 {role} 카메라가 없습니다.')
        if want not in cameras:
            raise SetError(f'쌍 {name} 의 {role} 카메라({want})가 보이지 않습니다. USB 를 확인합니다.')
        paths[role] = cameras[want]
    exposure = cfg.get('exposure') or {}
    return name, {
        'OMX_SET': name,
        'OMX_FOLLOWER_PORT': boards[str(cfg['follower_board']).upper()],
        'OMX_LEADER_PORT': boards[str(cfg['leader_board']).upper()],
        'OMX_CAM_TOP': paths['top'],
        'OMX_CAM_WRIST': paths['wrist'],
        'OMX_EXPOSURE_TOP': str(exposure.get('top', 'auto')),
        'OMX_EXPOSURE_WRIST': str(exposure.get('wrist', 'auto')),
    }


def env_lines(values):
    return '\n'.join(f'export {k}={shlex.quote(v)}' for k, v in values.items())


# ---- 데이터셋과 학습 이름

def set_of(name, known=None):
    """이름 끝의 _<쌍> 을 돌려줍니다. 없으면 None.

    쌍 이름은 대문자 한 글자라, 아직 등록하지 않은 쌍의 이름(예: _B)도 알아봅니다.
    등록 여부로만 판단하면 등록 전의 쌍 이름을 놓쳐 다른 쌍의 데이터에 덧붙이게 됩니다.
    """
    head, sep, tail = name.rpartition('_')
    return tail if sep and head and SET_NAME_RE.match(tail) else None


def with_set(name, set_name, known):
    """쌍 이름이 붙어 있지 않으면 붙입니다."""
    return name if set_of(name, known) else f'{name}_{set_name}'


def record_name(name, set_name, known):
    """기록할 데이터셋 이름. 다른 쌍의 이름으로는 기록하지 않습니다."""
    other = set_of(name, known)
    if other and other != set_name:
        raise SetError(f'"{name}" 은 쌍 {other} 의 데이터셋인데, 지금 꽂힌 것은 쌍 {set_name} 입니다. '
                       '두 쌍의 데이터는 섞지 않습니다.')
    return with_set(name, set_name, known)


def robot_name(name, set_name, known, allow_other=False):
    """재생·추론에 쓸 데이터셋이나 학습 이름. 다른 쌍의 것이면 멈춥니다."""
    full = with_set(name, set_name, known)
    other = set_of(full, known)
    if other != set_name and not allow_other:
        raise SetError(f'"{full}" 은 쌍 {other} 에서 만든 것인데, 지금 꽂힌 것은 쌍 {set_name} 입니다. '
                       '일부러 다른 쌍에서 돌려 보려면 --allow-other-set 을 붙입니다.')
    return full


def train_name(name, known, root):
    """학습할 데이터셋 이름. 로봇이 없어도 되도록, 쌍 이름이 없으면 있는 폴더로 찾습니다."""
    if set_of(name, known):
        return name
    if (Path(root) / name).exists():
        return name
    matches = [f'{name}_{s}' for s in known if (Path(root) / f'{name}_{s}').exists()]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise SetError(f'{root} 에 "{name}" 데이터셋이 없습니다.')
    raise SetError(f'"{name}" 이 여러 쌍에 있습니다({", ".join(matches)}). 쌍 이름까지 적습니다.')


def merge_names(new, names, known, root):
    """데이터셋을 합칠 때의 이름: (새 이름, [합칠 이름]). 쌍이 다른 데이터셋은 합치지 않습니다."""
    if len(names) < 2:
        raise SetError('합칠 데이터셋을 둘 이상 적습니다.')
    sources = [train_name(name, known, root) for name in names]
    if len(set(sources)) != len(sources):
        raise SetError('같은 데이터셋을 두 번 적었습니다.')
    sets = {set_of(name, known) for name in sources}
    if None in sets:
        raise SetError('쌍 이름(_A 등)으로 끝나지 않는 데이터셋이 있어 어느 쌍의 것인지 알 수 없습니다.')
    if len(sets) != 1:
        raise SetError(f'쌍이 다른 데이터셋입니다({", ".join(sorted(sets))}). 두 쌍의 데이터는 섞지 않습니다.')
    set_name = sets.pop()
    other = set_of(new, known)
    if other and other != set_name:
        raise SetError(f'새 이름 "{new}" 의 쌍이 합칠 데이터셋의 쌍 {set_name} 과 다릅니다.')
    full = with_set(new, set_name, known)
    if full in sources or (Path(root) / full).exists():
        raise SetError(f'"{full}" 은 이미 있습니다. 다른 이름을 씁니다.')
    return full, sources


# ---- 명령

def main(argv):
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    command, args = argv[0], argv[1:]
    allow_other = '--allow-other-set' in args
    args = [a for a in args if a != '--allow-other-set']
    try:
        sets = load_sets()
        known = set(sets)
        if command == 'env':
            _, values = detect(sets, connected_boards(), connected_cameras())
            print(env_lines(values))
        elif command == 'record-name':
            print(record_name(args[0], os.environ['OMX_SET'], known))
        elif command == 'robot-name':
            print(robot_name(args[0], os.environ['OMX_SET'], known, allow_other))
        elif command == 'train-name':
            print(train_name(args[0], known, os.environ.get('OMX_DATA_ROOT', 'data')))
        elif command == 'merge-names':
            full, sources = merge_names(args[0], args[1:], known, os.environ.get('OMX_DATA_ROOT', 'data'))
            print('\n'.join([full, *sources]))
        else:
            print(f'모르는 명령: {command}', file=sys.stderr)
            return 2
    except SetError as error:
        print(f'[쌍] {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
