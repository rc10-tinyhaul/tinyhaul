#!/usr/bin/env python3
"""The base in one Gazebo world (worlds/base.sdf, generated from config/base.yaml): OMX-F arms
(omx1 at the loading station, omx2 at the dock, omx3 at the charging spot), and the two Pinky trucks (pinky1, pinky2), each with
its trailer.

    ros2 launch loading_sim loading_station.launch.py
    ros2 launch loading_sim loading_station.launch.py gui:=false            # server only
    ros2 launch loading_sim loading_station.launch.py omx_only:=true        # OMX data collection
    ros2 launch loading_sim loading_station.launch.py robots:=pinky1,omx1   # only some robots

Team layout (2026-12-15): one robot per person. Each robot's values are in its own file
config/robots/<name>.yaml (namespace, place, options); the spawning code for each robot type is
shared in launch/robots.py; this file only holds the world, the station (dock, cameras) and the
launch arguments.

Topics
    omxN    /omxN/arm_controller/joint_trajectory, /omxN/gripper_controller/...,
            /omxN/joint_states, /omxN/wrist_camera/image_raw,
            /omxN/camera_tilt (std_msgs/Float64, rad, + = down); TF frames omxN/<link>
    pinkyN  /pinkyN/cmd_vel, /pinkyN/odom, /pinkyN/scan, /pinkyN/joint_states,
            /pinkyN/camera/image_raw
    trailer /pinky1/trailer/detach, /pinky1/trailer/attach (std_msgs/Empty),
            /pinky1/trailer/state (std_msgs/String)
omx_only:=true: only the Pinky with docked_for_omx (pinky1) with its trailer, parked at the
loading stop (truck:=false: the fixed truck bed models/truck_bed instead), and
an overhead camera /omx1/top_camera/image_raw (models/top_camera), so the sim has the real
recording's cameras (top, wrist) and runs faster than the full station.
TF      omxN/world -> omxN/link0 ... (arm, its own tree), world -> pinkyN/odom -> pinkyN/base_footprint
        odom_tf:=false drops world -> pinkyN/odom (Nav2's AMCL then publishes
        map -> pinkyN/odom; loading_bringup nav:=true does this)
"""

import math
import os
import shutil
import sys
from pathlib import Path

from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, GroupAction, IncludeLaunchDescription,
                            OpaqueFunction, SetEnvironmentVariable)
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import Node

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from robots import (BED_OFFSET, ROBOTS, arm_actions, load_base, load_robot,  # noqa: E402
                    metres, pinky_actions, share)

# Station layout: all from config/base.yaml (the base frame: origin = south-west corner of the
# board, m). Robot places: config/robots/*.yaml name a place or station of that file.
BASE = load_base()
UP = math.pi / 2
# omx_only:=true truck:=true: the Pinky with its trailer at the loading stop (places.load, on the
# west road facing -y, coupled straight).
DOCKED_PINKY = (*metres(BASE['places']['load'])[:2], math.radians(BASE['places']['load'][2]))
# Trailer body centre at that stop: |BED_OFFSET| behind the axle.
DOCK = (DOCKED_PINKY[0] + BED_OFFSET * math.cos(DOCKED_PINKY[2]),
        DOCKED_PINKY[1] + BED_OFFSET * math.sin(DOCKED_PINKY[2]))
# omx_only:=true. Top camera [가정]: 0.45 m up, looking straight down, image width along world y
# (covers about 0.62 m in y, 0.46 m in x [계산]). Centred over the supply bin and the stopped
# trailer, with the arm base and the front of the Pinky in view.
TOP_CAMERA = tuple(v / 1000.0 for v in BASE['stations']['load']['top_camera'])
# side_camera:=true [사용자 지정, 2026-12-15]: sim-only view of the arm's height, not recorded.
# 0.15 m up behind the supply bin, looking along the truck's heading at the arm, bin and trailer.
SIDE_CAMERA = tuple(v / 1000.0 for v in BASE['stations']['load']['side_camera'])


def omx_only_actions(docked):
    """Truck at the dock (`docked` = the Pinky config with docked_for_omx, + trailer; or the fixed
    truck bed with truck:=false) and the overhead camera (omx_only:=true)."""
    models = os.path.join(share('loading_sim'), 'models')
    cx, cy, cz = TOP_CAMERA
    truck = LaunchConfiguration('truck')
    return [
        *([GroupAction(pinky_actions(docked['namespace'], *DOCKED_PINKY, docked['trailer']),
                       condition=IfCondition(truck))] if docked else []),
        Node(package='ros_gz_sim', executable='create', output='screen',
             arguments=['-file', os.path.join(models, 'truck_bed', 'model.sdf'), '-name', 'truck_bed',
                        '-x', str(DOCK[0]), '-y', str(DOCK[1]), '-z', '0', '-Y', str(DOCKED_PINKY[2])],
             condition=UnlessCondition(truck)),
        Node(package='ros_gz_sim', executable='create', output='screen',
             arguments=['-file', os.path.join(models, 'top_camera', 'model.sdf'), '-name', 'top_camera',
                        '-x', str(cx), '-y', str(cy), '-z', str(cz), '-P', str(UP)]),
        Node(package='ros_gz_image', executable='image_bridge', name='omx_top_camera_bridge',
             arguments=['/omx1/top_camera/image_raw'],
             parameters=[{'use_sim_time': True}], output='screen'),
        GroupAction([
            Node(package='ros_gz_sim', executable='create', output='screen',
                 arguments=['-file', os.path.join(models, 'side_camera', 'model.sdf'), '-name', 'side_camera',
                            '-x', str(SIDE_CAMERA[0]), '-y', str(SIDE_CAMERA[1]), '-z', str(SIDE_CAMERA[2]),
                            '-Y', str(DOCKED_PINKY[2])]),
            Node(package='ros_gz_image', executable='image_bridge', name='side_camera_bridge',
                 arguments=['/sim/side_camera/image_raw'],
                 parameters=[{'use_sim_time': True}], output='screen'),
        ], condition=IfCondition(LaunchConfiguration('side_camera'))),
    ]


def nvidia_env():
    """Render on the NVIDIA GPU of a hybrid-graphics laptop (PRIME offload). Without
    this, Gazebo drew the cameras on the integrated GPU and ran about 2x slower."""
    if not shutil.which('nvidia-smi'):
        return []
    return [SetEnvironmentVariable('__NV_PRIME_RENDER_OFFLOAD', '1'),
            SetEnvironmentVariable('__GLX_VENDOR_LIBRARY_NAME', 'nvidia')]


START_ARGS = ('pinky1', 'pinky2')            # pinkyN_at:=<place>


def robot_actions(context):
    """The robots named in robots:= (omx2:=false drops omx2), each from its config file."""
    names = [n.strip() for n in LaunchConfiguration('robots').perform(context).split(',') if n.strip()]
    unknown = [n for n in names if n not in ROBOTS]
    if unknown:
        raise RuntimeError(f'robots:= unknown {unknown}; known: {", ".join(ROBOTS)} (config/robots/)')
    if LaunchConfiguration('omx2').perform(context) != 'true':
        names = [n for n in names if n != 'omx2']
    omx_only = LaunchConfiguration('omx_only').perform(context) == 'true'
    cfgs = [load_robot(n, LaunchConfiguration(f'{n}_at').perform(context) if n in START_ARGS else None)
            for n in names]
    cameras = LaunchConfiguration('cameras').perform(context) == 'true'
    arms = LaunchConfiguration('arms').perform(context) == 'true'
    actions = []
    for c in cfgs:
        if c['type'] == 'omx':
            if arms:
                actions += arm_actions(c, cameras)
        elif c['type'] == 'pinky' and not omx_only:
            x, y, yaw = c['pose']
            actions += pinky_actions(c['namespace'], x, y, math.radians(yaw), c['trailer'], cameras)
    if omx_only:
        docked = next((c for c in cfgs if c['type'] == 'pinky' and c.get('docked_for_omx')), None)
        actions += omx_only_actions(docked)
    return actions


def generate_launch_description():
    gui = LaunchConfiguration('gui')
    world = LaunchConfiguration('world')

    resource_path = ':'.join([
        str(Path(share('open_manipulator_description')).parent),
        str(Path(share('pinky_description')).parent),
        os.path.join(share('pinky_gz_sim'), 'models'),
        os.path.join(share('loading_sim'), 'models'),
        os.path.join(share('open_manipulator_bringup'), 'worlds'),
        os.environ.get('GZ_SIM_RESOURCE_PATH', ''),
    ])

    gz_args = PythonExpression([
        "'-r -v 1 ' + ('' if '", gui, "' == 'true' else '-s --headless-rendering ') + '",
        world, "'",
    ])

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(share('ros_gz_sim'), 'launch', 'gz_sim.launch.py')),
        launch_arguments=[('gz_args', gz_args), ('on_exit_shutdown', 'true')],
    )

    shared_bridge = Node(
        package='ros_gz_bridge', executable='parameter_bridge', name='clock_tf_bridge',
        arguments=['/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock',
                   '/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V'],
        output='screen',
    )

    rviz = Node(
        package='rviz2', executable='rviz2', output='log',
        parameters=[{'use_sim_time': True}],
        condition=IfCondition(LaunchConfiguration('rviz')),
    )

    actions = [
        DeclareLaunchArgument('gui', default_value='true'),
        DeclareLaunchArgument('rviz', default_value='false'),
        DeclareLaunchArgument('odom_tf', default_value='true',
                              description='static world -> pinkyN/odom (false when Nav2 runs)'),
        DeclareLaunchArgument('world', default_value=os.path.join(
            share('loading_sim'), 'worlds', 'base.sdf')),
        DeclareLaunchArgument('omx_only', default_value='false',
                              description='OMX data collection: top camera, truck at the dock, no other Pinkies'),
        DeclareLaunchArgument('truck', default_value='true',
                              description='omx_only: pinky1 + trailer at the dock (false: fixed truck_bed)'),
        DeclareLaunchArgument('side_camera', default_value='false',
                              description='omx_only: sim-only side camera /sim/side_camera/image_raw (arm height)'),
        DeclareLaunchArgument('cameras', default_value='true',
                              description='false: no camera sensors on the trucks and arms (faster sim)'),
        DeclareLaunchArgument('arms', default_value='true',
                              description='false: no arms (each arm costs about as much sim time as a truck)'),
        DeclareLaunchArgument('omx2', default_value='true',
                              description='false: leave omx2 out (same as dropping it from robots:=)'),
        *[DeclareLaunchArgument(f'{n}_at', default_value='',
                                description=f'start {n} at this place of config/base.yaml (empty: its config file)')
          for n in START_ARGS],
        DeclareLaunchArgument('robots', default_value=','.join(ROBOTS),
                              description='robots to spawn, comma separated (config/robots/<name>.yaml)'),
        SetEnvironmentVariable('GZ_SIM_RESOURCE_PATH', resource_path),
        *nvidia_env(),
        gazebo,
        shared_bridge,
        rviz,
        OpaqueFunction(function=robot_actions),
    ]
    return LaunchDescription(actions)
