#!/usr/bin/env bash
# 학습. 로봇이 필요 없습니다. 사용: scripts/train.sh <act|diffusion> <데이터셋 이름> [추가 옵션]
# 예: scripts/train.sh act load_easy_sat1_A --steps=20000 --save_freq=5000
# 쌍 이름을 빼면 data/ 에 있는 폴더로 찾습니다. 학습 이름은 <정책>_<데이터셋> 이라 쌍 이름이 끝에 붙습니다.
set -eu
export OMX_NO_ROBOT=1
source "$(dirname "$0")/env.sh"
policy="${1:?act 또는 diffusion}"; name="$(omx_sets train-name "${2:?데이터셋 이름}")"; shift 2
job="${policy}_${name}"
echo "데이터셋 $name 으로 학습합니다. 학습 이름: $job"
lerobot-train \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --policy.type="$policy" --policy.device=cuda --policy.push_to_hub=false \
  --output_dir="$OMX_OUTPUT_ROOT/train/$job" --job_name="$job" "$@"
