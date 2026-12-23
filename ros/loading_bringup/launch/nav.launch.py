#!/usr/bin/env python3
"""Nav2 for each Pinky in the loading station sim (one ROS domain, namespaced robots).

    ros2 launch loading_bringup loading.launch.py nav:=true      # usual way (with Gazebo)
    ros2 launch loading_bringup nav.launch.py                    # Nav2 only, sim already running
                                                                 # with odom_tf:=false
    ros2 launch loading_bringup nav.launch.py navigation:=false  # localization only (map server
                                                                 # + AMCL, tighter AMCL values):
                                                                 # loading.launch.py drive:=route

The map (maps/nav/base.*) is generated with loading_sim's world from
loading_sim/config/base.yaml (scripts/make_base.py): the border walls and the
buildings. The parameter changes are those of rc10-tinyhaul/pinky_parking
(pinky_parking_navigation/params.py); the base parameters are pinky_navigation's
nav2_params.yaml.

pinky_parking gives every robot its own ROS_DOMAIN_ID with bare frame names.
Here both robots share one domain and one /tf with prefixed frames
(pinky1/odom, pinky1/base_footprint), so this file starts the Nav2 nodes itself
without the /tf -> tf remap and rewrites the frame names and the scan topic:

    world = map  --AMCL-->  pinkyN/odom  --Gazebo diff drive-->  pinkyN/base_footprint

Per robot (N = 1, 2), all under /pinkyN:
    navigate_to_pose, follow_waypoints (actions), goal_pose (RViz 2D Goal Pose),
    initialpose, amcl_pose, plan, map, cmd_vel (out, through the velocity smoother)
"""

import copy
import math
import os
import tempfile
from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from loading_ui.layout import BASE, PINKY_START, TRUCKS

ROBOTS = ('pinky1', 'pinky2')
LOCALIZATION = ['map_server', 'amcl']
NAVIGATION = ['controller_server', 'smoother_server', 'planner_server', 'behavior_server',
              'bt_navigator', 'waypoint_follower', 'velocity_smoother']
# Pinky body about 140 x 130 mm [문서]; the truck's trailer ends 0.300 m behind the
# base (hitch 0.090 + tongue 0.040 + body 0.170) (loading_sim models/trailer.sdf). The trailer swings on its hitch, so this
# straight-back box is only an approximation (same as pinky_parking's vehicles).
TRUCK_FOOTPRINT = [[0.07, 0.065], [0.07, -0.065], [-0.300, -0.065], [-0.300, 0.065]]
FRAME_KEYS = ('base_frame_id', 'odom_frame_id', 'robot_base_frame', 'global_frame',
              'local_frame')


def share(pkg):
    return get_package_share_directory(pkg)


def prefix_frames(node, ns):
    """pinky_navigation's bare frames -> this robot's prefixed ones; /scan -> /pinkyN/scan."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in FRAME_KEYS and value in ('odom', 'base_footprint', 'base_link'):
                node[key] = f'{ns}/base_footprint' if value != 'odom' else f'{ns}/odom'
            elif key == 'topic' and value == '/scan':
                node[key] = f'/{ns}/scan'
            else:
                prefix_frames(value, ns)
    elif isinstance(node, list):
        for item in node:
            prefix_frames(item, ns)


def robot_params(base, ns, pose, footprint=None, goal_tolerance=None, tight=False):
    """pinky_parking_navigation/params.py nav2_params(), as used in its sim, plus frames."""
    params = copy.deepcopy(base)
    prefix_frames(params, ns)
    ros = 'ros__parameters'
    params.setdefault('waypoint_follower', {}).setdefault(ros, {})['stop_on_failure'] = True
    controller = params.setdefault('controller_server', {}).setdefault(ros, {})
    progress = controller.setdefault('progress_checker', {})
    progress['required_movement_radius'] = 0.15
    progress['movement_time_allowance'] = 15.0
    if goal_tolerance is not None:
        controller.setdefault('general_goal_checker', {})['xy_goal_tolerance'] = goal_tolerance
    amcl = params.setdefault('amcl', {}).setdefault(ros, {})
    amcl['set_initial_pose'] = True
    if tight:                                # drive:=route (localization only): 정해진 선을 따라가려면 추정이 더 촘촘해야 한다
        # 기본값(0.15 m, 0.1 rad)은 모퉁이 하나를 도는 동안 한두 번만 고쳐, 트레일러를 끌며 바퀴가 미끄러지면
        # 추정이 몇 cm 밀린다. 정해진 선을 따라가는 주행(tinyhaul_mission 의 route)은 그만큼 길에서 벗어난다
        amcl['update_min_d'] = 0.03
        amcl['update_min_a'] = 0.03
        # 기본 레이저 모델(sigma_hit 0.2 m, z_hit 0.5)은 2.5 m 판에서 1~2 cm 를 가리지 못해 추정이 쉽게 밀리고,
        # 회전할 때 넣는 위치 잡음(alpha4 0.2)이 커서 제자리에서 돌면 추정이 흩어진다 [가정: 시뮬레이션에서 맞춘 값]
        amcl.update({'sigma_hit': 0.04, 'z_hit': 0.9, 'z_rand': 0.1, 'max_beams': 180,
                     'laser_likelihood_max_dist': 0.5, 'alpha2': 0.05, 'alpha3': 0.05, 'alpha4': 0.01})
    x, y, yaw = pose
    amcl['initial_pose'] = {'x': x, 'y': y, 'z': 0.0, 'yaw': yaw}
    if footprint is not None:
        text = '[' + ', '.join(f'[{px:g}, {py:g}]' for px, py in footprint) + ']'
        for costmap in ('local_costmap', 'global_costmap'):
            params.setdefault(costmap, {}).setdefault(costmap, {}).setdefault(ros, {})[
                'footprint'] = text
    return {ns: params}           # keys under the namespace: /pinkyN/amcl, ...


def robot_nodes(ns, params_file, map_file, navigation=True):
    common = {'use_sim_time': True}

    def node(pkg, exe, name, remaps=()):
        return Node(package=pkg, executable=exe, name=name, namespace=ns, output='screen',
                    parameters=[params_file, common], remappings=list(remaps))

    smoothed = [('cmd_vel', 'cmd_vel_nav')]
    localization = [
        Node(package='nav2_map_server', executable='map_server', name='map_server',
             namespace=ns, output='screen',
             parameters=[params_file, common, {'yaml_filename': map_file}]),
        node('nav2_amcl', 'amcl', 'amcl'),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_localization', namespace=ns, output='screen',
             parameters=[common, {'autostart': True, 'node_names': LOCALIZATION}]),
    ]
    if not navigation:
        return localization
    return localization + [
        node('nav2_controller', 'controller_server', 'controller_server', smoothed),
        node('nav2_smoother', 'smoother_server', 'smoother_server'),
        node('nav2_planner', 'planner_server', 'planner_server'),
        node('nav2_behaviors', 'behavior_server', 'behavior_server', smoothed),
        node('nav2_bt_navigator', 'bt_navigator', 'bt_navigator'),
        node('nav2_waypoint_follower', 'waypoint_follower', 'waypoint_follower'),
        node('nav2_velocity_smoother', 'velocity_smoother', 'velocity_smoother',
             smoothed + [('cmd_vel_smoothed', 'cmd_vel')]),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_navigation', namespace=ns, output='screen',
             parameters=[common, {'autostart': True, 'node_names': NAVIGATION}]),
    ]


def setup(context):
    base_file = LaunchConfiguration('params_file').perform(context)
    map_file = LaunchConfiguration('map').perform(context)
    tolerance = LaunchConfiguration('goal_tolerance').perform(context)
    navigation = LaunchConfiguration('navigation').perform(context).lower() == 'true'
    base = yaml.safe_load(Path(base_file).read_text())
    out_dir = Path(tempfile.mkdtemp(prefix='loading_nav_'))
    actions = [
        # the base frame is both Gazebo's world and Nav2's map
        Node(package='tf2_ros', executable='static_transform_publisher', name='world_map_tf',
             arguments=['--frame-id', 'world', '--child-frame-id', 'map'],
             parameters=[{'use_sim_time': True}]),
    ]
    for ns in ROBOTS:
        # pinkyN_at:=<place>: the sim spawned it there, so AMCL starts there too
        place = LaunchConfiguration(f'{ns}_at').perform(context)
        start = PINKY_START[ns]
        if place:
            x, y, yaw = BASE['places'][place]
            start = (x / 1000.0, y / 1000.0, math.radians(yaw))
        params = robot_params(base, ns, start,
                              footprint=TRUCK_FOOTPRINT if ns in TRUCKS else None,
                              goal_tolerance=float(tolerance) if tolerance else None,
                              tight=not navigation)
        path = out_dir / f'{ns}_nav2.yaml'
        path.write_text(yaml.safe_dump(params, sort_keys=False))
        actions += robot_nodes(ns, str(path), map_file, navigation)
    return actions


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value=os.path.join(
            share('loading_bringup'), 'maps', 'nav', 'base.yaml')),
        DeclareLaunchArgument('params_file', default_value=os.path.join(
            share('pinky_navigation'), 'params', 'nav2_params.yaml')),
        # pinky_navigation's 0.25 m would stop a truck outside the 190 mm wide loading stop zone
        *[DeclareLaunchArgument(f'{ns}_at', default_value='',
                                description=f'place where the sim started {ns} (empty: its config file)')
          for ns in ROBOTS],
        # the mission manager follows fixed routes itself (tinyhaul_mission/route.py) and needs only
        # the localization; true also starts Nav2's planner and controller for NavigateToPose goals
        DeclareLaunchArgument('navigation', default_value='true',
                              description='false: localization only (map_server + AMCL), no Nav2 planner or controller'),
        DeclareLaunchArgument('goal_tolerance', default_value='0.05',
                              description='arrival distance [m] (pinky_navigation: 0.25)'),
        OpaqueFunction(function=setup),
    ])
