# tinyhaul 의 ROS 환경: Ubuntu 24.04 + ROS 2 Jazzy + Gazebo Harmonic + Nav2
# 작업공간은 /ws, 이 저장소는 /ws/src/tinyhaul, ROS 2 패키지는 그 아래 ros/ 에 있다.

# 저장소의 package.xml 만 모은다. 코드만 바뀌면 아래 의존성 설치 단계는 캐시를 그대로 쓴다.
FROM osrf/ros:jazzy-desktop AS manifests
COPY ros /src
RUN mkdir /manifests && cd /src && find . -name package.xml -exec cp --parents {} /manifests \;

FROM osrf/ros:jazzy-desktop

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1

# 호스트 사용자와 같은 UID/GID 의 일반 사용자로 실행한다 (이미지의 기본 사용자 ubuntu 를 맞춰 쓴다).
# 연결한 저장소에 컨테이너가 만든 파일이 호스트에서 root 소유가 되지 않는다.
ARG USER_UID=1000
ARG USER_GID=1000
RUN groupmod --non-unique --gid $USER_GID ubuntu \
    && usermod --non-unique --uid $USER_UID --gid $USER_GID ubuntu

# 외부 저장소(Pinky, OMX)를 .repos 에 적힌 고정 버전으로 받는다
COPY tinyhaul.repos /tmp/tinyhaul.repos
RUN mkdir -p /ws/src && cd /ws/src && vcs import --input /tmp/tinyhaul.repos

# 의존성은 package.xml 기준으로 rosdep 이 설치한다. 이 저장소의 패키지와 그것이 기대는
# 외부 패키지만 고른다 (외부 저장소의 나머지 패키지는 받기만 하고 쓰지 않는다).
# 한글 글꼴은 조종판과 Gazebo 창의 한글 표시에 쓴다.
COPY --from=manifests /manifests /ws/src/tinyhaul/ros
RUN apt-get update && rosdep update --rosdistro jazzy && cd /ws \
    && rosdep install -y --rosdistro jazzy --ignore-src --from-paths \
         $(colcon list --paths-only --packages-up-to \
             $(colcon list --names-only --base-paths src/tinyhaul/ros)) \
    && apt-get install -y --no-install-recommends sudo fonts-noto-cjk \
    && echo 'ubuntu ALL=(root) NOPASSWD:ALL' > /etc/sudoers.d/ubuntu \
    && rm -rf /var/lib/apt/lists/* \
    && chown -R ubuntu:ubuntu /ws

# 이 저장소의 ROS 2 패키지와 그것이 기대는 외부 패키지를 빌드한다 (scripts/check.sh 와 같은 범위)
COPY --chown=ubuntu:ubuntu ros /ws/src/tinyhaul/ros
USER ubuntu
RUN . /opt/ros/jazzy/setup.sh && cd /ws \
    && colcon build --symlink-install --event-handlers console_direct- \
         --packages-up-to $(colcon list --names-only --base-paths src/tinyhaul/ros) \
    && rm -rf log \
    && echo 'source /opt/ros/jazzy/setup.bash && source /ws/install/setup.bash' >> /home/ubuntu/.bashrc

COPY docker/ros/entrypoint.sh /entrypoint.sh
WORKDIR /ws
ENTRYPOINT ["/entrypoint.sh"]
CMD ["bash"]
