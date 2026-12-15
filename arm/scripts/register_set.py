"""새 OMX 쌍을 config/sets.yaml 에 등록합니다. 그 쌍을 처음 꽂은 PC 에서 한 번만 실행합니다.

팔을 움직이지 않습니다. 모터 번호로 작업용 팔과 조종용 팔의 보드를 찾고, 카메라마다 사진을 찍어
어느 것이 전체(top)이고 어느 것이 손목(wrist)인지 고르게 한 뒤 쌍 목록에 적습니다.
등록한 뒤 config/sets.yaml 을 커밋해 올리면 다른 PC 들도 그 쌍을 알아봅니다.

LeRobot 가상환경에서 실행합니다.
    python scripts/register_set.py
"""
import os
import sys
import tempfile

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from check_arms import which_arm  # noqa: E402
from omx_loading import sets as omx_sets  # noqa: E402

BUILTIN_CAMERA_WORDS = ('Integrated', 'Integrated_Camera', 'Internal')


def find_arms():
    """{'follower': 일련번호, 'leader': 일련번호}"""
    found = {}
    for serial, port in omx_sets.connected_boards().items():
        if not os.access(port, os.R_OK | os.W_OK):
            raise omx_sets.SetError(f'{port} 를 열 권한이 없습니다. scripts/setup_host.sh 로 권한 규칙을 넣습니다 (docs/setup.md).')
        arm, bus = which_arm(port)
        if bus:
            bus.disconnect(disable_torque=False)
        if arm:
            found[arm] = serial
    return found


def snapshot(path, out_dir, name):
    cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    image = None
    for _ in range(10):
        ok, frame = cap.read()
        if ok:
            image = frame
    cap.release()
    if image is None:
        return None
    file = os.path.join(out_dir, f'{name}.jpg')
    cv2.imwrite(file, image)
    return file


def ask(prompt, valid=None):
    while True:
        answer = input(prompt).strip()
        if not valid or answer in valid:
            return answer
        print(f'  {", ".join(valid)} 중에서 고릅니다.')


def main():
    sets = omx_sets.load_sets()
    print(f'등록된 쌍: {", ".join(sets) or "없음"}')

    arms = find_arms()
    if set(arms) != {'follower', 'leader'}:
        print(f'두 팔을 모두 찾지 못했습니다({", ".join(arms) or "없음"}). python scripts/check_arms.py 로 확인합니다.')
        return 1
    for name, cfg in sets.items():
        if str(cfg.get('follower_board', '')).upper() in arms.values():
            print(f'이 보드는 이미 쌍 {name} 으로 등록되어 있습니다. 다시 등록하려면 config/sets.yaml 에서 지운 뒤 실행합니다.')
            return 1
    print(f'작업용 팔 보드 {arms["follower"]}, 조종용 팔 보드 {arms["leader"]}')

    cameras = {n: p for n, p in omx_sets.connected_cameras().items()
               if not any(w in n for w in BUILTIN_CAMERA_WORDS)}
    if len(cameras) < 2:
        print(f'카메라가 두 대 보이지 않습니다({", ".join(cameras) or "없음"}). USB 를 확인합니다.')
        return 1
    out_dir = tempfile.mkdtemp(prefix='omx_cameras_')
    names = list(cameras)
    print('\n카메라마다 사진을 찍었습니다. 사진을 열어 보고 고릅니다.')
    for i, name in enumerate(names, 1):
        file = snapshot(cameras[name], out_dir, f'{i}_{name}')
        print(f'  {i}. {name}\n     사진: {file or "찍지 못함"}')
    if len(set(names)) != len(names):
        print('같은 이름의 카메라가 있어 구분할 수 없습니다. arm/docs/hardware.md 의 "두 쌍과 여러 PC" 를 봅니다.')
        return 1
    choices = [str(i) for i in range(1, len(names) + 1)]
    top = names[int(ask('전체를 보는 카메라(top) 번호: ', choices)) - 1]
    wrist = names[int(ask('손목 카메라(wrist) 번호: ', [c for c in choices if names[int(c) - 1] != top])) - 1]

    set_name = ask('\n쌍 이름(대문자 한 글자, 예: B). 팔과 보드에 붙인 스티커와 같게: ').upper()
    if not omx_sets.SET_NAME_RE.match(set_name) or set_name in sets:
        print(f'"{set_name}" 은 쓸 수 없습니다(이미 있거나 대문자 한 글자가 아님).')
        return 1

    sets[set_name] = {
        'follower_board': arms['follower'],
        'leader_board': arms['leader'],
        'cameras': {'top': top, 'wrist': wrist},
        'exposure': {'top': 'auto', 'wrist': 'auto'},
    }
    omx_sets.save_sets(sets)
    print(f'\n쌍 {set_name} 을 {omx_sets.SETS_FILE} 에 적었습니다.')
    print('다음: source scripts/env.sh 로 쌍을 알아보는지 확인하고, python scripts/camera_setup.py --check 로')
    print('노출을 맞춰 config/sets.yaml 의 exposure 에 적은 뒤 커밋해 올립니다.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except omx_sets.SetError as error:
        print(error)
        sys.exit(1)
    except KeyboardInterrupt:
        print()
        sys.exit(1)
