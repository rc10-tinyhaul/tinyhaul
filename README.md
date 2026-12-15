# tinyhaul

두산 로봇팔, Pinky Pro, OMX를 하나의 흐름으로 묶는 최종 프로젝트입니다.

지금은 기획 단계입니다. 통합 전에 정해야 할 것은 [이슈](../../issues)에 있습니다.

## 패키지 (ROS 2 Jazzy, Gazebo Harmonic)

| 패키지 | 내용 |
|---|---|
| [loading_sim](loading_sim) | 적재소 가상 환경: Gazebo 월드, 로봇 설정(`config/robots/*.yaml`, 로봇마다 한 파일), OMX 가상 시연·학습 스크립트(`omx_demo/`) |
| [loading_bringup](loading_bringup) | 전체 런처와 아레나 지도(`maps/`) |
| [loading_ui](loading_ui) | 관제 UI: 2D 지도, Pinky 주행, OMX 팔(omx1, omx2) 조종, 카메라 |
| [loading_lane](loading_lane) | Pinky 차선 카메라: 차선 찾기, 따라가기, 점수 |

`~/ros2_ws/src` 아래에 받아 빌드합니다. 자세한 실행 방법은 패키지마다의 README에 있습니다. 데이터셋과 가중치는 저장소에 넣지 않습니다.

```bash
cd ~/ros2_ws/src && git clone -b dev https://github.com/rc10-tinyhaul/tinyhaul
cd ~/ros2_ws && colcon build --packages-select loading_sim loading_bringup loading_ui loading_lane
```

## 관련 저장소

| 저장소 | 내용 |
|---|---|
| [doosan-gripper-camera-game](https://github.com/coding-haniii/doosan-gripper-camera-game) | 두산 E0509: 카메라로 종이를 보고 펜으로 미로·틱택토를 그림 |
| [pinky_parking](https://github.com/rc10-tinyhaul/pinky_parking) | Pinky Pro 두 대: 자율주행, 주차, 주유 |

## 라이선스

[Apache-2.0](LICENSE)
