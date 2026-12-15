#!/usr/bin/env bash
# 학습용 PC의 속도와 GPU 메모리를 잽니다. 공개 데이터로 ACT와 Diffusion Policy를 짧게 돌립니다.
# 인터넷이 필요합니다(데이터를 내려받습니다). 로봇은 필요 없습니다.
# 사용: scripts/train_trial.sh
# 결과는 화면과 trial_<날짜시각>/ 아래에 나옵니다. 끝나면 그 폴더는 지워도 됩니다.
set -u
out="trial_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$out"
run() {
  name="$1"; shift
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -l 2 > "$out/$name.mem" & mon=$!
  timeout 900 lerobot-train --dataset.repo_id=lerobot/svla_so101_pickplace \
    --policy.push_to_hub=false --policy.device=cuda \
    --output_dir="$out/$name" --job_name="$name" --save_freq=100000 --log_freq=50 --num_workers=4 "$@" \
    > "$out/$name.log" 2>&1
  code=$?; kill "$mon" 2>/dev/null
  speed=$(tr '\r' '\n' < "$out/$name.log" | grep -oE '[0-9.]+(step/s|s/step)' | tail -1)
  oom=$(grep -c "OutOfMemory" "$out/$name.log")
  echo "$name: 끝남=$code 속도=${speed:-없음} 최대메모리=$(sort -n "$out/$name.mem" | tail -1)MiB 메모리부족=$oom"
}
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
run act_b8 --policy.type=act --steps=200 --batch_size=8
run diffusion_b8 --policy.type=diffusion --steps=100 --batch_size=8
run diffusion_b4 --policy.type=diffusion --steps=100 --batch_size=4
echo "이 줄들을 docs/setup.md 5장의 표에 적습니다."
