#!/usr/bin/env bash
# LeRobot 을 고정한 버전으로 설치한다. 로봇팔 이미지(docker/arm/Dockerfile)와 호스트가 함께 쓴다.
#
#   scripts/setup_lerobot.sh            ~/lerobot 에 받아 ~/lerobot/.venv 에 설치
#   LEROBOT_DIR=/opt/lerobot scripts/setup_lerobot.sh
#
# 보통은 ./run.sh arm 으로 컨테이너를 쓴다. 컨테이너에서 장치가 잡히지 않을 때만 호스트에 직접 설치한다
# (docs/setup.md). Python 3.12 와 git 이 필요하다. sudo 는 쓰지 않는다.
set -euo pipefail

LEROBOT_URL=https://github.com/huggingface/lerobot.git
LEROBOT_COMMIT=b07adcc5e3ce42c26a248236dbb3571f84c28c43   # 0.7.1 (2026-11-24 의 main)
LEROBOT_EXTRAS=dynamixel,core_scripts,training,diffusion

REPO=$(cd "$(dirname "$0")/.." && pwd)
CONSTRAINTS=${LEROBOT_CONSTRAINTS:-$REPO/docker/arm/constraints.txt}
DIR=${LEROBOT_DIR:-$HOME/lerobot}
say() { echo "[setup_lerobot] $*"; }

python3 -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' \
  || { say "Python 3.12 가 필요합니다 (지금: $(python3 -V 2>&1))."; exit 1; }

if [ ! -d "$DIR/.git" ]; then
  mkdir -p "$DIR"
  git -C "$DIR" init -q
  git -C "$DIR" remote add origin "$LEROBOT_URL"
fi
if [ "$(git -C "$DIR" rev-parse HEAD 2>/dev/null)" != "$LEROBOT_COMMIT" ]; then
  if [ -n "$(git -C "$DIR" status --porcelain 2>/dev/null)" ]; then
    say "$DIR 에 고친 파일이 있어 버전을 바꾸지 않습니다. 정리한 뒤 다시 실행하세요."; exit 1
  fi
  say "LeRobot ${LEROBOT_COMMIT:0:7} 을 받습니다."
  git -C "$DIR" fetch -q --depth 1 origin "$LEROBOT_COMMIT"
  git -C "$DIR" checkout -q --detach FETCH_HEAD
fi

[ -x "$DIR/.venv/bin/python" ] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
say "패키지를 설치합니다 (처음에는 수 GB 를 내려받습니다)."
"$DIR/.venv/bin/pip" install -q -c "$CONSTRAINTS" -e "$DIR[$LEROBOT_EXTRAS]"

"$DIR/.venv/bin/python" - <<'PY'
import lerobot, torch
print(f"[setup_lerobot] lerobot {lerobot.__version__}, torch {torch.__version__}, cuda {torch.cuda.is_available()}")
PY
say "설치했습니다. 켜기: source $DIR/.venv/bin/activate"
