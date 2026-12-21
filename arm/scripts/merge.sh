#!/usr/bin/env bash
# 데이터셋 여러 개를 하나로 합칩니다. 로봇이 필요 없습니다. 원래 데이터셋은 그대로 둡니다.
# 사용: scripts/merge.sh <새 이름> <데이터셋> <데이터셋> [...]
# 예: scripts/merge.sh charge_plug_20261228 charge_plug_20261226 charge_plug_20261228b
# 시연이 모자라 다른 날 더 모았을 때, 합친 것으로 다시 학습합니다(scripts/train.sh act <새 이름>).
# 쌍 이름은 빼도 됩니다. 쌍이 다른 데이터셋은 합치지 않습니다. 새 이름도 작업 종류(charge_plug_ 등)로 시작해야
# 추론할 때 작업 문장이 맞습니다. 합칠 데이터셋은 같은 배치(팔, 거치대, 카메라 자리)에서 모은 것이어야 합니다.
set -eu
export OMX_NO_ROBOT=1
source "$(dirname "$0")/env.sh"
[ $# -ge 3 ] || { sed -n '2,4p' "$0" >&2; exit 2; }
mapfile -t names < <(omx_sets merge-names "$@")
[ ${#names[@]} -ge 3 ] || exit 1
new="${names[0]}"; ids=""; roots=""
for name in "${names[@]:1}"; do
  ids="$ids${ids:+, }'local/$name'"; roots="$roots${roots:+, }'$OMX_DATA_ROOT/$name'"
done
echo "합칩니다: ${names[*]:1} → $new"
lerobot-edit-dataset \
  --new_repo_id="local/$new" --new_root="$OMX_DATA_ROOT/$new" --push_to_hub=false \
  --operation.type=merge --operation.repo_ids="[$ids]" --operation.roots="[$roots]"
echo "합친 데이터셋: $OMX_DATA_ROOT/$new (시연 $(python3 -m omx_loading.dataset state "$OMX_DATA_ROOT/$new")개)"
