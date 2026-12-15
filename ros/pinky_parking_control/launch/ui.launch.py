"""
트럭을 다루는 화면을 하나 골라 띄운다. 시뮬레이션(sim.launch.py)이나 실물 트럭과 따로 실행한다.

  ros2 launch pinky_parking_control ui.launch.py            웹 관제 (기본). 브라우저: http://localhost:8080
  ros2 launch pinky_parking_control ui.launch.py ui:=qt     PyQt 조종판 (loading_ui)
  ros2 launch pinky_parking_control ui.launch.py only:=pinky1

두 화면 모두 트럭에 속도 명령을 낸다. 함께 띄우면 명령이 섞이므로 한 번에 하나만 띄운다.

  web  팀이 함께 보는 화면. 관제 서버가 로봇마다 작업을 하나만 받고, 다른 PC 는 브라우저로 연다.
  qt   혼자 쓰는 디버깅 도구. 이 컨테이너 안에서 트럭에 직접 붙는다.

조종판은 로봇마다 연결 값(ROS_DOMAIN_ID, 이름공간)을 ~/.config/loading_ui/real_pinkies.json 에서
읽는다. qt 로 띄울 때 robots.yaml 의 도메인을 그 파일에 적어 준다. 이 저장소의 트럭은 이름공간을
쓰지 않으므로 이름공간은 비운다. 파일에 있던 다른 값(IP)은 그대로 둔다.
"""
import json
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from ament_index_python.packages import PackageNotFoundError
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import IncludeLaunchDescription
from launch.actions import OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from pinky_parking_bringup.robots import load_robots

QT_SETTINGS = Path.home() / '.config' / 'loading_ui' / 'real_pinkies.json'


def qt_settings(robots, saved):
    """조종판의 연결 값: robots.yaml 의 로봇마다 도메인을 넣고 이름공간을 비운다."""
    settings = dict(saved)
    for robot in robots:
        entry = dict(settings.get(robot['name'], {}))
        entry.setdefault('ip', '')
        entry['domain_id'] = int(robot['domain_id'])
        entry['namespace'] = ''
        settings[robot['name']] = entry
    return settings


def selected_robots(path, only):
    _, robots = load_robots(path)
    names = [n for n in only.split(',') if n]
    if names:
        robots = [r for r in robots if r['name'] in names]
    if not robots:
        raise RuntimeError(f'띄울 로봇이 없습니다 (robots: {path}, only: {only})')
    return robots


def web(context):
    arguments = {key: LaunchConfiguration(key).perform(context)
                 for key in ('robots', 'port', 'only')}
    share = Path(get_package_share_directory('pinky_parking_control'))
    launch_file = share / 'launch/control.launch.py'
    return [IncludeLaunchDescription(PythonLaunchDescriptionSource(str(launch_file)),
                                     launch_arguments=arguments.items())]


def qt(context):
    try:
        get_package_share_directory('loading_ui')
    except PackageNotFoundError:
        raise RuntimeError('loading_ui 가 빌드되어 있지 않습니다. '
                           'colcon build --packages-select loading_ui 뒤 다시 실행합니다.')
    path = LaunchConfiguration('robots').perform(context) or str(
        Path(get_package_share_directory('pinky_parking_bringup')) / 'config/robots.yaml')
    robots = selected_robots(path, LaunchConfiguration('only').perform(context))
    try:
        saved = json.loads(QT_SETTINGS.read_text())
    except (OSError, ValueError):
        saved = {}
    QT_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    QT_SETTINGS.write_text(json.dumps(qt_settings(robots, saved), ensure_ascii=False, indent=2))
    # --trailer 뒤에 이름을 주지 않아 트레일러 없이 그린다 (robots.yaml 의 차종이 T00)
    names = [r['name'] for r in robots]
    station_url = LaunchConfiguration('station_url').perform(context)
    return [Node(package='loading_ui', executable='loading_ui', output='screen',
                 arguments=['--mode', 'real', '--pinkies', *names, '--trailer',
                            '--station-url', station_url])]


def setup(context):
    ui = LaunchConfiguration('ui').perform(context)
    if ui not in ('web', 'qt'):
        raise RuntimeError(f'ui 는 web 이나 qt 입니다: {ui}')
    return web(context) if ui == 'web' else qt(context)


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('ui', default_value='web', description='web: 웹 관제, qt: PyQt 조종판'),
        DeclareLaunchArgument(
            'robots', default_value='', description='로봇 목록 YAML (기본: bringup 의 robots.yaml)'),
        DeclareLaunchArgument(
            'only', default_value='', description='일부 로봇만: 이름을 쉼표로 (예: pinky1)'),
        DeclareLaunchArgument('port', default_value='', description='web: 포트 (기본: control.yaml)'),
        DeclareLaunchArgument('station_url', default_value='http://localhost:8091',
                              description='qt: 로봇팔 제어기(omx-station) 주소'),
        OpaqueFunction(function=setup),
    ])
