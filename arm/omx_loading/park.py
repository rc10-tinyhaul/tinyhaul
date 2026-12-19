"""작업용 팔을 쉬는 자세로 천천히 내리는 경로를 계산합니다(scripts/park.py 가 씁니다).

조종·기록·재생·추론이 끝나면 LeRobot 은 팔의 힘을 바로 풀어, 떠 있던 팔이 떨어집니다. 그래서 끝날 때
힘을 유지하게 하고, 저장해 둔 쉬는 자세까지 천천히 움직인 뒤에 힘을 풉니다.

값은 모터의 원값(한 바퀴 4096칸)입니다. LeRobot 없이 돕니다.
"""
import os

import yaml

JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll']
TICKS_PER_DEGREE = 4096 / 360
REST_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config', 'rest_pose.yaml')


class ParkError(Exception):
    pass


def load_rest(path=REST_FILE):
    """{관절: 원값}. 파일이 없으면 None."""
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        pose = (yaml.safe_load(f) or {}).get('rest')
    if not isinstance(pose, dict) or set(pose) != set(JOINTS):
        raise ParkError(f'{path}: rest 에 관절 {", ".join(JOINTS)} 의 값이 있어야 합니다.')
    return {joint: int(pose[joint]) for joint in JOINTS}


def save_rest(pose, path=REST_FILE):
    text = ('# 작업용 팔의 쉬는 자세(모터 원값). 조종·기록·재생·추론이 끝나면 팔이 이 자세로 천천히 내려간 뒤 힘이 풀립니다.\n'
            '# 팔을 손으로 쉬는 자세에 내려놓고 python scripts/park.py --save 로 다시 저장합니다.\n')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text + yaml.safe_dump({'rest': {joint: int(pose[joint]) for joint in JOINTS}}, sort_keys=False))


def far_joints(start, goal, limit_deg):
    """한 바퀴 넘게 어긋난 값처럼, 움직일 거리가 한도를 넘는 관절과 그 각도."""
    return {joint: (goal[joint] - start[joint]) / TICKS_PER_DEGREE for joint in JOINTS
            if abs(goal[joint] - start[joint]) / TICKS_PER_DEGREE > limit_deg}


def path(start, goal, speed_deg_s=30.0, hz=50, min_seconds=1.0):
    """start 에서 goal 까지의 목표값 목록. 가장 많이 도는 관절이 speed_deg_s 를 넘지 않습니다.

    처음과 끝을 부드럽게(속도 0 에서 시작해 0 으로 끝남) 잇고, 마지막 값은 goal 과 같습니다.
    """
    farthest = max(abs(goal[joint] - start[joint]) for joint in JOINTS) / TICKS_PER_DEGREE
    # 부드러운 곡선은 가운데에서 평균의 1.5배로 빨라지므로 그만큼 시간을 늘립니다
    seconds = max(min_seconds, 1.5 * farthest / speed_deg_s)
    count = max(1, round(seconds * hz))
    steps = []
    for i in range(1, count + 1):
        t = i / count
        ease = t * t * (3 - 2 * t)
        steps.append({joint: round(start[joint] + (goal[joint] - start[joint]) * ease) for joint in JOINTS})
    return steps

