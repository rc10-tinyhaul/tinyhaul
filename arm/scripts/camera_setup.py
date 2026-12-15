"""카메라의 노출을 고정합니다. 기록, 추론, 조종 스크립트가 시작할 때 부릅니다.

자동 노출을 켜 두면 어두운 곳에서 카메라가 노출 시간을 늘리느라 초당 프레임이 떨어집니다
(손목 카메라에서 30 fps 대신 15 fps). 모방학습은 기록할 때와 추론할 때 화면이 같아야 하므로
노출을 고정하는 편이 낫습니다. 설정은 카메라를 다시 꽂을 때까지 유지됩니다.

    python scripts/camera_setup.py               # env.sh 의 두 카메라에 OMX_EXPOSURE_* 값을 적용
    python scripts/camera_setup.py --check       # 적용하고 카메라마다 fps 와 밝기를 잼

값은 scripts/env.sh 의 OMX_EXPOSURE_TOP, OMX_EXPOSURE_WRIST 에서 정합니다.
auto 로 두면 자동 노출로 되돌립니다. 밝기가 60~160 사이가 되도록 고릅니다.
"""
import os
import sys
import time

import cv2

CAMERAS = [('top', 'OMX_CAM_TOP', 'OMX_EXPOSURE_TOP'), ('wrist', 'OMX_CAM_WRIST', 'OMX_EXPOSURE_WRIST')]
V4L2_MANUAL, V4L2_AUTO = 1, 3  # V4L2 의 exposure_auto 값


def apply(path, exposure, check=False):
    cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
    if not cap.isOpened():
        return f'열리지 않음 ({path})'
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if exposure == 'auto':
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, V4L2_AUTO)
    else:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, V4L2_MANUAL)
        cap.set(cv2.CAP_PROP_EXPOSURE, float(exposure))
    result = f'노출 {exposure}'
    if check:
        for _ in range(15):
            cap.read()
        n, start = 60, time.perf_counter()
        for _ in range(n):
            ok, image = cap.read()
        fps = n / (time.perf_counter() - start)
        result += f', {fps:.1f} fps, 밝기 {image.mean():.0f}' if ok else ', 읽지 못함'
    cap.release()
    return result


def main(argv):
    check = '--check' in argv
    status = 0
    for name, path_var, exposure_var in CAMERAS:
        path = os.environ.get(path_var)
        if not path:
            print(f'{name}: {path_var} 가 없습니다. 먼저 source scripts/env.sh')
            status = 1
            continue
        print(f'{name}: {apply(path, os.environ.get(exposure_var, "auto"), check)}')
    return status


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
