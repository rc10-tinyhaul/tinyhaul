#!/usr/bin/env bash
# 두 팔의 포트와 카메라를 찾습니다. 쌍 확인과 등록은 scripts/check_arms.py, scripts/register_set.py 를 씁니다.
set -u
echo "== 시리얼 장치 =="
ls -l /dev/serial/by-id/ 2>/dev/null || echo "(없음. 전원과 USB 를 확인하세요)"
echo
echo "== 권한 =="
id -nG | tr ' ' '\n' | grep -qx dialout && echo "dialout 그룹: 예" || echo "dialout 그룹: 아니오 (docs/setup.md 의 "로봇팔 환경")"
echo
echo "== 카메라 =="
lerobot-find-cameras opencv 2>/dev/null || ls /dev/video* 2>/dev/null
echo
echo "팔을 하나씩 뽑았다 꽂으며 찾으려면: lerobot-find-port"
