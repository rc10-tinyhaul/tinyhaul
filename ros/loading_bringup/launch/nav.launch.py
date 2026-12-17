#!/usr/bin/env python3
"""Nav2 for each Pinky in the loading station sim (one ROS domain, namespaced robots).

    ros2 launch loading_bringup loading.launch.py nav:=true      # usual way (with Gazebo)
    ros2 launch loading_bringup nav.launch.py                    # Nav2 only, sim already running
                                                                 # with odom_tf:=false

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


def robot_params(base, ns, pose, footprint=None, goal_tolerance=None):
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
    x, y, yaw = pose
    amcl['initial_pose'] = {'x': x, 'y': y, 'z': 0.0, 'yaw': yaw}
    if footprint is not None:
        text = '[' + ', '.join(f'[{px:g}, {py:g}]' for px, py in footprint) + ']'
        for costmap in ('local_costmap', 'global_costmap'):
            params.setdefault(costmap, {}).setdefault(costmap, {}).setdefault(ros, {})[
                'footprint'] = text
    return {ns: params}           # keys under the namespace: /pinkyN/amcl, ...


def robot_nodes(ns, params_file, map_file):
    common = {'use_sim_time': True}

    def node(pkg, exe, name, remaps=()):
        return Node(package=pkg, executable=exe, name=name, namespace=ns, output='screen',
                    parameters=[params_file, common], remappings=list(remaps))

    smoothed = [('cmd_vel', 'cmd_vel_nav')]
    return [
        Node(package='nav2_map_server', executable='map_server', name='map_server',
             namespace=ns, output='screen',
             parameters=[params_file, common, {'yaml_filename': map_file}]),
        node('nav2_amcl', 'amcl', 'amcl'),
        node('nav2_controller', 'controller_server', 'controller_server', smoothed),
        node('nav2_smoother', 'smoother_server', 'smoother_server'),
        node('nav2_planner', 'planner_server', 'planner_server'),
        node('nav2_behaviors', 'behavior_server', 'behavior_server', smoothed),
        node('nav2_bt_navigator', 'bt_navigator', 'bt_navigator'),
        node('nav2_waypoint_follower', 'waypoint_follower', 'waypoint_follower'),
        node('nav2_velocity_smoother', 'velocity_smoother', 'velocity_smoother',
             smoothed + [('cmd_vel_smoothed', 'cmd_vel')]),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_localization', namespace=ns, output='screen',
             parameters=[common, {'autostart': True, 'node_names': LOCALIZATION}]),
        Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
             name='lifecycle_manager_navigation', namespace=ns, output='screen',
             parameters=[common, {'autostart': True, 'node_names': NAVIGATION}]),
    ]


def setup(context):
    base_file = LaunchConfiguration('params_file').perform(context)
    map_file = LaunchConfiguration('map').perform(context)
    tolerance = LaunchConfiguration('goal_tolerance').perform(context)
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
                              goal_tolerance=float(tolerance) if tolerance else None)
        path = out_dir / f'{ns}_nav2.yaml'
        path.write_text(yaml.safe_dump(params, sort_keys=False))
        actions += robot_nodes(ns, str(path), map_file)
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
        DeclareLaunchArgument('goal_tolerance', default_value='0.05',
                              description='arrival distance [m] (pinky_navigation: 0.25)'),
        OpaqueFunction(function=setup),
    ])
