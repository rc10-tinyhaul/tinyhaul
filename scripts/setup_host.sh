#!/usr/bin/env bash
# 호스트에 한 번 해 두는 준비. sudo 가 필요하다.
#
#   scripts/setup_host.sh          빠진 것을 보여 주고 하나씩 물어 가며 설치
#   scripts/setup_host.sh check    보여 주기만 함
#
#   1. docker 그룹        sudo 없이 docker 를 쓴다
#   2. 팔 제어 보드 권한  OMX 의 제어 보드(OpenRB-150, 제조사 번호 2f5d)를 꽂을 때마다 읽고 쓸 수 있게 한다
#   3. NVIDIA Container Toolkit   컨테이너가 NVIDIA GPU 를 쓴다 (GPU 가 있을 때만)
set -euo pipefail
cd "$(dirname "$0")/.."

RULE_FILE=/etc/udev/rules.d/99-omx.rules
RULE='SUBSYSTEM=="tty", ATTRS{idVendor}=="2f5d", MODE="0666"'
ONLY_CHECK=$([ "${1:-}" = check ] && echo 1 || echo 0)
say() { echo "[setup_host] $*"; }
ask() { [ "$ONLY_CHECK" = 0 ] && read -r -p "$1 [y/N] " a && [[ "$a" =~ ^[yY] ]]; }

if ! command -v docker >/dev/null; then
  say "Docker 가 없습니다. 먼저 설치하세요: https://docs.docker.com/engine/install/ubuntu/"; exit 1
fi

if id -nG | tr ' ' '\n' | grep -qx docker; then
  say "docker 그룹: 예"
else
  say "docker 그룹: 아니오"
  if ask "사용자 $USER 를 docker 그룹에 넣을까요?"; then
    sudo usermod -aG docker "$USER"
    say "넣었습니다. 로그아웃하고 다시 로그인해야 적용됩니다."
  fi
fi

if grep -qsF "$RULE" "$RULE_FILE"; then
  say "팔 제어 보드 권한 규칙: 있음"
else
  say "팔 제어 보드 권한 규칙: 없음 (로봇팔을 꽂는 PC 에만 필요합니다)"
  if ask "규칙을 $RULE_FILE 에 넣을까요?"; then
    echo "$RULE" | sudo tee "$RULE_FILE" >/dev/null
    sudo udevadm control --reload-rules && sudo udevadm trigger
    say "넣었습니다. 바로 적용됩니다."
  fi
fi

if ! command -v nvidia-smi >/dev/null || ! nvidia-smi >/dev/null 2>&1; then
  say "NVIDIA GPU: 없음 또는 드라이버가 동작하지 않음 (GPU 없이도 ROS 쪽은 돕니다)"
elif docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'; then
  say "NVIDIA Container Toolkit: 있음"
else
  say "NVIDIA Container Toolkit: 없음"
  if ask "설치할까요? (docker 를 재시작해 실행 중인 컨테이너가 멈춥니다)"; then
    scripts/install_nvidia_toolkit.sh
  fi
fi
