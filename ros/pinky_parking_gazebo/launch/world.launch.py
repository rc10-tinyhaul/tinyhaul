"""
Gazebo 월드를 띄운다 (서버와, gui:=true 면 창).

월드 파일은 이 패키지의 worlds/ 에서 먼저 찾고, 없으면 pinky_gz_sim/worlds 에서 찾는다.

  ros2 launch pinky_parking_gazebo world.launch.py
  ros2 launch pinky_parking_gazebo world.launch.py gui:=false headless:=true
"""
from pathlib import Path
import subprocess

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.actions import OpaqueFunction
from launch.actions import RegisterEventHandler
from launch.actions import SetEnvironmentVariable
from launch.conditions import IfCondition
from launch.event_handlers import OnShutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration


def setup(context):
    share = Path(get_package_share_directory('pinky_parking_gazebo'))
    gz_share = Path(get_package_share_directory('pinky_gz_sim'))
    description_share = Path(get_package_share_directory('pinky_description'))
    gz_sim_launch = PythonLaunchDescriptionSource(
        str(Path(get_package_share_directory('ros_gz_sim')) / 'launch/gz_sim.launch.py'))

    world_name = LaunchConfiguration('world_name').perform(context)
    world = share / 'worlds' / world_name
    if not world.is_file():
        world = gz_share / 'worlds' / world_name
    if not world.is_file():
        raise FileNotFoundError(f'월드 파일이 없습니다: {world_name}')
    # 화면(DISPLAY)이 없는 곳(도커, 원격)에서는 Gazebo 서버가 EGL 로 센서를 그리게 한다
    headless = LaunchConfiguration('headless').perform(context).lower() == 'true'
    server_args = f'-r -s -v3 {"--headless-rendering " if headless else ""}{world}'

    # 이 패키지의 모델(경기장 마커) + 공식 launch_sim.launch.xml 과 같은 모델 경로
    resource_path = ':'.join([
        str(share / 'models'), str(description_share.parent), str(gz_share / 'models'),
        str(Path.home() / '.gazebo/models')])

    def stop_gazebo(event, context):
        # launch 를 내려도 Gazebo 서버와 창이 살아남는다 (신호가 감싼 셸까지만 간다). 남은 서버가 있으면
        # 다음에 띄운 시뮬레이션과 시간(/clock)이 섞이므로 직접 끈다.
        subprocess.run(['pkill', '-f', f'gz sim .*-s .*{world}'], check=False)
        subprocess.run(['pkill', '-f', '^gz sim -g -v3$'], check=False)

    return [
        RegisterEventHandler(OnShutdown(on_shutdown=stop_gazebo)),
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH', resource_path),
        IncludeLaunchDescription(
            gz_sim_launch,
            launch_arguments={'gz_args': server_args, 'on_exit_shutdown': 'true'}.items()),
        # 창은 닫아도 시뮬레이션이 계속 돌게 한다. 위에서 준 on_exit_shutdown 이 launch 설정에 남아
        # 창에도 적용되므로 여기서 꺼 준다. 다시 열 때: gz sim -g
        IncludeLaunchDescription(
            gz_sim_launch,
            launch_arguments={'gz_args': '-g -v3', 'on_exit_shutdown': 'false'}.items(),
            condition=IfCondition(LaunchConfiguration('gui'))),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument(
            'world_name', default_value='arena.world', description='월드 파일 이름'),
        DeclareLaunchArgument('gui', default_value='true', description='Gazebo 창'),
        DeclareLaunchArgument(
            'headless', default_value='false',
            description='화면 없는 환경용 (--headless-rendering). gui:=false 와 함께 쓴다'),
        OpaqueFunction(function=setup),
    ])
