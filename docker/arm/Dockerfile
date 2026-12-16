# tinyhaul 의 로봇팔 환경: Ubuntu 24.04 (Python 3.12) + LeRobot (고정 버전)
# ROS 는 넣지 않는다. 이 저장소는 /tinyhaul 에 연결되고, 로봇팔 코드는 /tinyhaul/arm 이다.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1

# 호스트 사용자와 같은 UID/GID 의 일반 사용자로 실행한다 (ros 이미지와 같은 방식)
ARG USER_UID=1000
ARG USER_GID=1000
RUN groupmod --non-unique --gid $USER_GID ubuntu \
    && usermod --non-unique --uid $USER_UID --gid $USER_GID ubuntu

# 영상(ffmpeg), 카메라 설정(v4l-utils), 화면(X11, rerun 뷰어), 장치 확인(usbutils, udev)
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-venv python3-dev build-essential git ca-certificates curl sudo \
      ffmpeg v4l-utils usbutils udev \
      libgl1 libegl1 libglib2.0-0 libxkbcommon-x11-0 libxcb-cursor0 libvulkan1 mesa-vulkan-drivers \
      speech-dispatcher \
    && echo 'ubuntu ALL=(root) NOPASSWD:ALL' > /etc/sudoers.d/ubuntu \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /opt/lerobot /tinyhaul/arm && chown -R ubuntu:ubuntu /opt/lerobot /tinyhaul

USER ubuntu
ENV LEROBOT_DIR=/opt/lerobot \
    PATH=/opt/lerobot/.venv/bin:$PATH

# LeRobot 은 호스트와 같은 스크립트로 설치한다 (버전은 스크립트와 constraints.txt 에만 적는다)
COPY --chown=ubuntu:ubuntu scripts/setup_lerobot.sh /tmp/setup/scripts/setup_lerobot.sh
COPY --chown=ubuntu:ubuntu docker/arm/constraints.txt /tmp/setup/docker/arm/constraints.txt
RUN /tmp/setup/scripts/setup_lerobot.sh && rm -rf /home/ubuntu/.cache/pip

# 이 저장소의 로봇팔 패키지(omx-eval, omx-station)와 시험 도구. 실행할 때는 저장소가 같은 자리에 연결된다
COPY --chown=ubuntu:ubuntu arm/pyproject.toml /tinyhaul/arm/pyproject.toml
COPY --chown=ubuntu:ubuntu arm/omx_loading /tinyhaul/arm/omx_loading
RUN pip install -q -c /tmp/setup/docker/arm/constraints.txt -e '/tinyhaul/arm[test]'

WORKDIR /tinyhaul/arm
CMD ["bash"]
