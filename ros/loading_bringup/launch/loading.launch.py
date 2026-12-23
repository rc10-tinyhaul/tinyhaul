#!/usr/bin/env python3
"""Loading station, one command.

    ros2 launch loading_bringup loading.launch.py               # sim:=true  Gazebo + panel
    ros2 launch loading_bringup loading.launch.py sim:=false    # real robots: panel + omx-station
    ros2 launch loading_bringup loading.launch.py ui:=false     # no panel
    ros2 launch loading_bringup loading.launch.py gui:=false    # sim without the Gazebo window
    ros2 launch loading_bringup loading.launch.py lane:=true    # sim with the lane detector (needs lane lines)
    ros2 launch loading_bringup loading.launch.py lane_log:=/tmp/lane.csv   # also write lane CSV
    ros2 launch loading_bringup loading.launch.py nav:=true     # sim + Nav2 for both Pinkies
    ros2 launch loading_bringup loading.launch.py score_log:=/tmp/score.csv  # lane grade CSV
    ros2 launch loading_bringup loading.launch.py nav:=true mission:=true   # + mission manager (orders, one lap, charging)
    ros2 launch loading_bringup loading.launch.py nav:=true mission:=true control:=true   # + control room page, http://localhost:8080

sim:=true   starts loading_sim (Gazebo, OMX, two Pinky trucks with trailers).
            lane:=true adds loading_lane's lane detector on pinky1's front camera;
            it is off by default because the base has no lane lines (it was made
            for the oval track of the earlier arena).
sim:=false  real robots. The real Pinkies run their own bringup on their boards;
            this PC opens the panel on the same ROS network and starts
            omx_loading's station controller (omx-station, port 8091). The panel
            drives the real OMX only through /load and /stop, and asks the
            operator before every /load (omx_loading rule). omx-station has only
            the fake executor for now, so the real arm does not move yet.

    ros2 launch loading_bringup loading.launch.py sim:=false station:=false   # omx-station elsewhere
    ros2 launch loading_bringup loading.launch.py sim:=false omx_loading_dir:=/path/to/tinyhaul/arm
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription,
                            LogInfo, Shutdown)
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node


def default_arm_dir():
    """arm/ of this repository. Found from this file when the workspace was built with
    --symlink-install (this file is then a link into the repository)."""
    here = os.path.dirname(os.path.realpath(__file__))
    arm = os.path.normpath(os.path.join(here, '..', '..', '..', 'arm'))
    if os.path.isdir(os.path.join(arm, 'omx_loading')):
        return arm
    return os.path.expanduser('~/tinyhaul_ws/src/tinyhaul/arm')


def both(a, b):
    return IfCondition(PythonExpression(["'", a, "' == 'true' and '", b, "' == 'true'"]))


def real_and(b, sim):
    return IfCondition(PythonExpression(["'", sim, "' != 'true' and '", b, "' == 'true'"]))


def generate_launch_description():
    sim = LaunchConfiguration('sim')
    ui = LaunchConfiguration('ui')
    station_url = LaunchConfiguration('station_url')

    # pinkyN_at:=<place>: start that Pinky somewhere else than its garage bay (sim only)
    starts = {f'{n}_at': LaunchConfiguration(f'{n}_at') for n in ('pinky1', 'pinky2')}

    simulation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory('loading_sim'), 'launch', 'loading_station.launch.py')),
        launch_arguments={'gui': LaunchConfiguration('gui'),
                          'rviz': LaunchConfiguration('rviz'),
                          'cameras': LaunchConfiguration('cameras'),
                          'arms': LaunchConfiguration('arms'),
                          # with Nav2, AMCL publishes map -> pinkyN/odom instead
                          'odom_tf': PythonExpression(
                              ["'false' if '", LaunchConfiguration('nav'), "' == 'true' else 'true'"]),
                          **starts,
                          }.items(),
        condition=IfCondition(sim),
    )

    navigation = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory('loading_bringup'), 'launch', 'nav.launch.py')),
        # drive:=route (temporary): the mission manager follows fixed routes itself and needs only the
        # localization. Default nav2: the Nav2 servers start, for the mission manager and the panel's goals
        launch_arguments={**starts, 'navigation': PythonExpression(
            ["'false' if '", LaunchConfiguration('drive'), "' == 'route' else 'true'"])}.items(),
        condition=both(sim, LaunchConfiguration('nav')),
    )

    ui_sim = Node(
        package='loading_ui', executable='loading_ui', name='loading_ui',
        arguments=['--mode', 'sim', '--pinkies', 'pinky1', 'pinky2', '--trailer', 'pinky1', 'pinky2'],
        output='screen',
        condition=both(sim, ui),
        on_exit=Shutdown(reason='panel closed'),   # closing the panel ends the whole launch
    )

    lane = Node(
        package='loading_lane', executable='lane_detector', name='pinky1_lane',
        parameters=[{'robot': 'pinky1', 'truth': True,
                     'log': LaunchConfiguration('lane_log')}],
        output='screen',
        condition=both(sim, LaunchConfiguration('lane')),
    )

    # step 2: lane keeping from the camera (starts off; panel button 차선 주행) and its
    # grade from Gazebo's true poses (line gaps of truck and trailer, laps)
    lane_follow = Node(
        package='loading_lane', executable='lane_follow', name='pinky1_lane_follow',
        parameters=[{'robot': 'pinky1', 'use_sim_time': True}],
        output='screen',
        condition=both(sim, LaunchConfiguration('lane')),
    )
    lane_score = Node(
        package='loading_lane', executable='lane_score', name='pinky1_lane_score',
        parameters=[{'robot': 'pinky1', 'use_sim_time': True,
                     'log': LaunchConfiguration('score_log')}],
        output='screen',
        condition=both(sim, LaunchConfiguration('lane')),
    )

    # Real mode: no trailer buttons (the coupling exists only in Gazebo).
    ui_real = Node(
        package='loading_ui', executable='loading_ui', name='loading_ui',
        arguments=['--mode', 'real', '--pinkies', 'pinky1', 'pinky2',
                   '--station-url', station_url, '--trailer'],
        output='screen',
        condition=real_and(ui, sim),
        on_exit=Shutdown(reason='panel closed'),
    )

    # omx_loading is not a ROS package: run its station controller from the repo.
    station = ExecuteProcess(
        cmd=['python3', '-m', 'omx_loading.station', '--port', LaunchConfiguration('station_port')],
        cwd=LaunchConfiguration('omx_loading_dir'),
        name='omx_station',
        output='screen',
        condition=real_and(LaunchConfiguration('station'), sim),
    )

    # Mission manager (tinyhaul_mission): orders, dispatch, one lap, charging. In the sim it drives
    # the trucks through Nav2 when nav:=true (drive:=route: along fixed routes, without Nav2's planner),
    # otherwise a person reports "stopped" (mission_cmd stopped).
    mission = Node(
        package='tinyhaul_mission', executable='mission', name='tinyhaul_mission',
        parameters=[{'truck': PythonExpression(
            ["('route' if '", LaunchConfiguration('drive'), "' == 'route' else 'nav') if '", sim,
             "' == 'true' and '", LaunchConfiguration('nav'), "' == 'true' else 'fake'"])}],
        output='screen',
        condition=IfCondition(LaunchConfiguration('mission')),
    )
    # Control room (tinyhaul_control): browser page on port 8080. Both trucks pull a trailer.
    control = Node(
        package='tinyhaul_control', executable='control', name='tinyhaul_control',
        output='screen',
        condition=IfCondition(LaunchConfiguration('control')),
    )

    # Sim: stand-in arm controllers (fake executor, no arm) on the mission manager's default
    # addresses http://localhost:8091-8093. Real: each station PC runs omx-station --place <place>.
    fake_stations = [
        ExecuteProcess(
            cmd=['python3', '-m', 'omx_loading.station', '--place', place, '--fake-seconds', seconds],
            cwd=LaunchConfiguration('omx_loading_dir'),
            name=f'omx_station_{place}',
            output='screen',
            condition=both(sim, LaunchConfiguration('mission')),
        )
        for place, seconds in (('load', '5'), ('unload', '5'), ('charge', '10'))
    ]

    real_note = LogInfo(
        msg=['[실물 모드] 각 Pinky에서 bringup(ros2 launch pinky_bringup bringup_robot.launch.xml)을 켜고 '
             '같은 ROS_DOMAIN_ID로 맞추세요. OMX는 omx-station(', station_url, ')으로만 움직이며, '
             '조종판의 싣기는 매번 확인을 묻습니다. 지금 omx-station은 가짜 실행기라 실물 팔은 움직이지 않습니다.'],
        condition=UnlessCondition(sim),
    )

    return LaunchDescription([
        DeclareLaunchArgument('sim', default_value='true',
                              description='true: Gazebo simulation, false: real robots'),
        DeclareLaunchArgument('ui', default_value='true', description='open the control panel'),
        DeclareLaunchArgument('gui', default_value='true', description='Gazebo window (sim only)'),
        DeclareLaunchArgument('rviz', default_value='false', description='RViz (sim only)'),
        DeclareLaunchArgument('drive', default_value='nav2',
                              description='with nav:=true mission:=true: nav2 (NavigateToPose goals) or route '
                                          '(temporary: fixed routes by tinyhaul_mission, localization only)'),
        DeclareLaunchArgument('arms', default_value='true',
                              description='false: no arms in the sim (faster; for driving and mission runs with the fake stations)'),
        DeclareLaunchArgument('cameras', default_value='true',
                              description='false: no camera sensors in the sim (faster; lane:=true needs them)'),
        DeclareLaunchArgument('nav', default_value='false',
                              description='Nav2 + base map for pinky1 and pinky2 (sim only)'),
        DeclareLaunchArgument('lane', default_value='false',
                              description='lane detector, lane follow and lane score on pinky1 (sim only)'),
        DeclareLaunchArgument('score_log', default_value='',
                              description='CSV file for the lane grade (line gaps, every 0.05 s)'),
        DeclareLaunchArgument('lane_log', default_value='',
                              description='CSV file for detected vs true lane values (empty: off)'),
        DeclareLaunchArgument('station', default_value='true',
                              description='start omx-station (real only)'),
        DeclareLaunchArgument('station_port', default_value='8091'),
        DeclareLaunchArgument('station_url', default_value='http://localhost:8091',
                              description='omx-station address for the panel (real only)'),
        DeclareLaunchArgument('omx_loading_dir', default_value=default_arm_dir(),
                              description='arm/ folder of this repository'),
        *[DeclareLaunchArgument(f'{n}_at', default_value='',
                                description=f'start {n} at this place of config/base.yaml, '
                                            'e.g. charge (sim only; empty: its garage bay)')
          for n in ('pinky1', 'pinky2')],
        DeclareLaunchArgument('mission', default_value='false',
                              description='mission manager (tinyhaul_mission); in the sim also a '
                                          'stand-in arm controllers on ports 8091-8093'),
        DeclareLaunchArgument('control', default_value='false',
                              description='control room page (tinyhaul_control) on http://localhost:8080; '
                                          'needs mission:=true to show anything'),
        simulation,
        navigation,
        ui_sim,
        lane,
        lane_follow,
        lane_score,
        ui_real,
        station,
        mission,
        control,
        *fake_stations,
        real_note,
    ])
