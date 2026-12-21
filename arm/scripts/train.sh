#!/usr/bin/env bash
# 학습. 로봇이 필요 없습니다. 사용: scripts/train.sh <act|diffusion> <데이터셋 이름> [추가 옵션]
# 예: scripts/train.sh act load_20261219_A
# 쌍 이름을 빼면 data/ 에 있는 폴더로 찾습니다. 학습 이름은 <정책>_<데이터셋> 이라 쌍 이름이 끝에 붙습니다.
# --steps 를 주지 않으면 데이터셋 크기에 맞춰 정합니다: OMX_EPOCHS(기본 5) 에폭, 중간 저장 네 번.
# (LeRobot 의 기본값은 데이터셋 크기와 상관없이 100,000 스텝입니다.) 직접 정하려면 --steps 와 --save_freq 를 줍니다.
set -eu
export OMX_NO_ROBOT=1
source "$(dirname "$0")/env.sh"
policy="${1:?act 또는 diffusion}"; name="$(omx_sets train-name "${2:?데이터셋 이름}")"; shift 2
job="${policy}_${name}"
auto=()
if ! printf '%s\n' "$@" | grep -q '^--steps'; then
  batch="$(printf '%s\n' "$@" | sed -n 's/^--batch_size=//p' | tail -1)"
  read -r steps save frames < <(PYTHONPATH="$OMX_REPO" python3 -m omx_loading.dataset steps \
    "$OMX_DATA_ROOT/$name" "${OMX_EPOCHS:-5}" "${batch:-8}")
  auto=(--steps="$steps")
  printf '%s\n' "$@" | grep -q '^--save_freq' || auto+=(--save_freq="$save")
  echo "${frames}프레임, ${OMX_EPOCHS:-5} 에폭, 배치 ${batch:-8}: ${auto[*]}"
fi
echo "데이터셋 $name 으로 학습합니다. 학습 이름: $job"
lerobot-train \
  --dataset.repo_id="local/$name" --dataset.root="$OMX_DATA_ROOT/$name" \
  --policy.type="$policy" --policy.device=cuda --policy.push_to_hub=false \
  --output_dir="$OMX_OUTPUT_ROOT/train/$job" --job_name="$job" "${auto[@]}" "$@"
