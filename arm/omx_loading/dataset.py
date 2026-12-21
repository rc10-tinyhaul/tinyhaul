"""기록하려는 이름의 데이터셋 폴더가 이미 있는지 보고, 있으면 옆으로 치웁니다.

LeRobot 은 같은 이름의 폴더가 있으면 기록을 시작하지 않고 긴 오류로 끝납니다. scripts/record.sh 가
이 파일로 폴더의 상태를 보고, 이어서 기록할지 덮어쓸지 사람에게 묻습니다.

    python3 -m omx_loading.dataset state ROOT        new | empty | unknown | <시연 수>
    python3 -m omx_loading.dataset set-aside ROOT    폴더를 ROOT.old-<시각> 으로 옮기고 그 경로를 알림
    python3 -m omx_loading.dataset steps ROOT [에폭] [배치]
                                                     학습 스텝 수와 저장 간격을 "스텝 간격 프레임" 으로 알림

scripts/train.sh 는 --steps 를 받지 않았을 때 steps 로 데이터셋 크기에 맞는 값을 정합니다. LeRobot 의 기본값은
데이터셋 크기와 상관없이 100,000 스텝이라, 시연 50개에는 몇 배나 깁니다.

LeRobot 없이 돕니다.
"""
import json
import math
import os
import sys
import time


def state(root):
    """'new'(폴더 없음), 'empty'(시연 0개), 'unknown'(시연 수를 읽을 수 없음), 또는 시연 수(1 이상)."""
    if not os.path.exists(root):
        return 'new'
    try:
        with open(os.path.join(root, 'meta', 'info.json'), encoding='utf-8') as f:
            episodes = int(json.load(f)['total_episodes'])
    except (OSError, ValueError, KeyError, TypeError):
        # 정보 파일이 없는 빈 폴더는 잃을 것이 없습니다. 다른 파일이 있으면 무엇인지 모르므로 사람에게 묻습니다.
        return 'empty' if os.path.isdir(root) and not os.listdir(root) else 'unknown'
    return 'empty' if episodes <= 0 else episodes


def set_aside(root, now=None):
    """폴더를 지우지 않고 ROOT.old-<월일-시분초> 로 옮깁니다. 옮긴 경로를 돌려줍니다."""
    root = root.rstrip('/')
    stamp = time.strftime('%m%d-%H%M%S', time.localtime(now))
    target = f'{root}.old-{stamp}'
    number = 1
    while os.path.exists(target):
        number += 1
        target = f'{root}.old-{stamp}-{number}'
    os.rename(root, target)
    return target


def frames(root):
    """데이터셋의 전체 프레임 수. 읽지 못하면 None."""
    try:
        with open(os.path.join(root, 'meta', 'info.json'), encoding='utf-8') as f:
            count = int(json.load(f)['total_frames'])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return count if count > 0 else None


def steps(total_frames, epochs=5, batch=8, saves=4):
    """(학습 스텝 수, 저장 간격). 스텝 = 에폭 × 프레임 ÷ 배치, 100 단위로 올림. 저장은 saves 번."""
    count = max(100, math.ceil(epochs * total_frames / batch / 100) * 100)
    return count, max(1, count // saves)


def main(argv):
    if argv and argv[0] == 'steps' and 2 <= len(argv) <= 4:
        try:
            epochs = float(argv[2]) if len(argv) > 2 else 5
            batch = int(argv[3]) if len(argv) > 3 else 8
            assert epochs > 0 and batch > 0
        except (ValueError, AssertionError):
            print('에폭과 배치는 0보다 큰 수입니다.', file=sys.stderr)
            return 2
        total = frames(argv[1])
        if total is None:
            print(f'{argv[1]} 의 프레임 수를 읽지 못했습니다(meta/info.json).', file=sys.stderr)
            return 1
        count, save = steps(total, epochs, batch)
        print(count, save, total)
        return 0
    if len(argv) != 2 or argv[0] not in ('state', 'set-aside'):
        print(__doc__, file=sys.stderr)
        return 2
    command, root = argv
    if command == 'state':
        print(state(root))
    else:
        print(set_aside(root))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
