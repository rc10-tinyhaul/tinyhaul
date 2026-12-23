"""Shared robot spawning for loading_station.launch.py: one way to bring up each robot type.

Each robot's own values (namespace, place, options) live in config/robots/<name>.yaml, one file per
robot, so team members each edit their own file; the code here is shared by all robots of a type:
    arm_actions(cfg)    OMX-F + wrist camera (type: omx)
    pinky_actions(...)  Pinky Pro, optionally pulling the trailer (type: pinky)
"""

import math
import os
import re

import yaml
from ament_index_python.packages import get_package_share_directory
from launch.actions import RegisterEventHandler
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
import xacro

TRAILER_JOINTS = '/world/loading_station/model/{model}/joint_state'   # gz topic of the trailer's hitch angle
HITCH_X = -0.090                             # hitch point behind the Pinky axle
TRAILER_BED_X = -0.125                       # body centre behind the hitch (models/trailer.sdf: tongue 40 + half body 85);
                                             # the top opening (rear 100 mm) is centred 0.0325 further back
BED_OFFSET = HITCH_X + TRAILER_BED_X         # bed centre behind the Pinky axle, coupled straight
SPAWN_Z = 0.003                              # Pinky and trailer drop together from here
ROBOTS = ('pinky1', 'pinky2', 'omx1', 'omx2', 'omx3')   # config/robots/<name>.yaml


def share(pkg):
    return get_package_share_directory(pkg)


def load_base():
    """config/base.yaml, the base layout (mm, degrees; origin = south-west corner of the board).
    The world, the Nav2 map and the drawings are generated from it (scripts/make_base.py)."""
    with open(os.path.join(share('loading_sim'), 'config', 'base.yaml')) as f:
        return yaml.safe_load(f)


def metres(pose):
    """A layout pose [x mm, y mm, yaw deg] as [x m, y m, yaw deg]."""
    return [pose[0] / 1000.0, pose[1] / 1000.0, pose[2]]


def load_robot(name, place=None):
    """config/robots/<name>.yaml as a dict, with pose: x, y [m], yaw [deg]. The file names where
    the robot stands in the base layout (place: for a Pinky, station: for an arm); an explicit
    pose: still works. place: start a Pinky at another place of the base layout instead
    (pinkyN_at:=<place>)."""
    with open(os.path.join(share('loading_sim'), 'config', 'robots', f'{name}.yaml')) as f:
        cfg = yaml.safe_load(f)
    cfg['name'] = name
    base = load_base()
    if place:
        if place not in base['places']:
            raise RuntimeError(f'{name}_at:= unknown place {place!r}; known: {", ".join(base["places"])}')
        cfg['place'] = place
    if 'place' in cfg:
        cfg['pose'] = metres(base['places'][cfg['place']])
    elif 'station' in cfg:
        cfg['pose'] = metres(base['stations'][cfg['station']]['arm'])
    return cfg


def arm_actions(cfg, cameras=True):
    """omx_f + wrist camera on a tilt joint (urdf/omx_f_station.urdf.xacro), from a robot config
    (config/robots/omxN.yaml): everything under /<namespace> (/omx1, /omx2, /omx3), TF frames
    <namespace>/<link>."""
    ns, model, pose = cfg['namespace'], cfg['model'], cfg['pose']
    rest = dict(zip(['joint1', 'joint2', 'joint3', 'joint4', 'joint5'], cfg['rest']))
    desc = xacro.process_file(
        os.path.join(share('loading_sim'), 'urdf', 'omx_f_station.urdf.xacro'),
        mappings={'use_sim': 'true', 'camera': str(cameras).lower()},
    ).toprettyxml(indent='  ')
    # ROBOTIS marks the ros2_control system async (for the real Dynamixel bus). In Gazebo
    # that runs the controllers on the wall clock, so with the sim slower than real time a
    # 1 s trajectory took 3-4 s of sim time. Run them in the sim loop instead.
    desc = desc.replace('is_async="true"', 'is_async="false"')
    # [사용자 지정, 2026-12-15] spawn folded down (ROBOTIS omx_f "home", = pickplace.HOME),
    # not straight out at all zeros: gz_ros2_control starts each joint at its initial_value
    # (only inside <ros2_control>: the URDF's <transmission> blocks also have <joint name="jointN">)
    a = desc.index('<ros2_control'); b = desc.index('</ros2_control>', a)
    block = desc[a:b]
    for j, v in rest.items():
        block, n = re.subn(rf'(<joint name="{j}">\s*(?:<[^>]*/>\s*)*?)<state_interface name="position"/>',
                           rf'\1<state_interface name="position"><param name="initial_value">{v}</param></state_interface>',
                           block, count=1)
        assert n == 1, j
    desc = desc[:a] + block + desc[b:]
    cam = '/omx'
    if ns:
        # gz topics of the wrist camera and tilt are absolute in the xacro: give them the namespace,
        # and run this arm's controller manager under it (the controller yaml uses /** keys)
        cam = f'/{ns}'
        desc = desc.replace('/omx/', f'/{ns}/')
        desc = desc.replace('</parameters>', f'</parameters>\n      <ros><namespace>/{ns}</namespace></ros>', 1)

    rsp = Node(
        package='robot_state_publisher', executable='robot_state_publisher', namespace=ns or None,
        parameters=[{'robot_description': desc, 'use_sim_time': True,
                     **({'frame_prefix': f'{ns}/'} if ns else {})}],
        output='screen',
    )
    x, y, yaw = pose[0], pose[1], math.radians(pose[2])
    spawn = Node(
        package='ros_gz_sim', executable='create', output='screen',
        arguments=['-string', desc, '-name', model,
                   '-x', str(x), '-y', str(y), '-z', '0.0', '-Y', str(yaw)],
    )
    cm = f'/{ns}/controller_manager' if ns else '/controller_manager'

    def spawner(name):
        return Node(package='controller_manager', executable='spawner',
                    arguments=[name, '--controller-manager', cm],
                    output='screen')

    tag = ns or 'omx'
    camera = [
        *([Node(package='ros_gz_image', executable='image_bridge', name=f'{tag}_camera_bridge',
                arguments=[f'{cam}/wrist_camera/image_raw'],
                parameters=[{'use_sim_time': True}], output='screen')] if cameras else []),
        Node(package='ros_gz_bridge', executable='parameter_bridge', name=f'{tag}_camera_tilt_bridge',
             arguments=[f'{cam}/camera_tilt@std_msgs/msg/Float64]gz.msgs.Double',
                        f'{cam}/wrist_camera/camera_info@sensor_msgs/msg/CameraInfo[gz.msgs.CameraInfo'],
             parameters=[{'use_sim_time': True}], output='screen'),
    ]

    jsb = spawner('joint_state_broadcaster')
    return [
        rsp, spawn, *camera,
        RegisterEventHandler(OnProcessExit(target_action=spawn, on_exit=[jsb])),
        RegisterEventHandler(OnProcessExit(
            target_action=jsb,
            on_exit=[spawner('arm_controller'), spawner('gripper_controller')])),
    ]


def pinky_actions(name, x, y, yaw, trailer, cameras=True):
    ns = name + '/'
    trailer_model = f'{name}_trailer'
    desc = ParameterValue(Command([
        'xacro ', os.path.join(share('loading_sim'), 'urdf', 'pinky_truck.urdf.xacro'),
        ' namespace:=', ns, ' is_sim:=true', ' trailer:=', str(trailer).lower(),
        ' trailer_model:=', trailer_model, ' camera:=', str(cameras).lower(),
    ]), value_type=str)

    bridge_topics = [
        f'/{name}/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist',
        f'/{name}/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry',
        f'/{name}/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan',
        f'/{name}/joint_states@sensor_msgs/msg/JointState[gz.msgs.Model',
        f'/{name}/camera/camera_info@sensor_msgs/msg/CameraInfo[gz.msgs.CameraInfo',
        f'/{name}/imu_raw@sensor_msgs/msg/Imu[gz.msgs.IMU',
    ]
    trailer_actions = []
    bridge_remaps = []
    if trailer:
        bridge_topics += [
            f'/{name}/trailer/detach@std_msgs/msg/Empty]gz.msgs.Empty',
            f'/{name}/trailer/attach@std_msgs/msg/Empty]gz.msgs.Empty',
            f'/{name}/trailer/state@std_msgs/msg/String[gz.msgs.StringMsg',
            f'{TRAILER_JOINTS.format(model=trailer_model)}@sensor_msgs/msg/JointState[gz.msgs.Model',
        ]
        bridge_remaps = [(TRAILER_JOINTS.format(model=trailer_model), f'/{name}/trailer/joint_state')]
        # Spawned with its hitch exactly on the Pinky's hitch point; the
        # DetachableJoint in the Pinky model couples them at that pose.
        trailer_actions.append(Node(
            package='ros_gz_sim', executable='create', output='screen',
            arguments=['-file', os.path.join(share('loading_sim'), 'models', 'trailer.sdf'),
                       '-name', trailer_model,
                       '-x', str(x + HITCH_X * math.cos(yaw)),
                       '-y', str(y + HITCH_X * math.sin(yaw)),
                       '-z', str(SPAWN_Z), '-Y', str(yaw)],
        ))

    return [*trailer_actions,
        Node(
            package='robot_state_publisher', executable='robot_state_publisher',
            namespace=name,
            parameters=[{'robot_description': desc, 'frame_prefix': ns, 'use_sim_time': True}],
            output='screen',
        ),
        Node(
            package='ros_gz_sim', executable='create', output='screen',
            arguments=['-name', name, '-topic', f'/{name}/robot_description',
                       '-x', str(x), '-y', str(y), '-z', str(SPAWN_Z), '-Y', str(yaw)],
        ),
        Node(
            package='ros_gz_bridge', executable='parameter_bridge', name=f'{name}_bridge',
            arguments=bridge_topics,
            remappings=bridge_remaps,
            parameters=[{'use_sim_time': True}],
            output='screen',
        ),
        *([Node(
            package='ros_gz_image', executable='image_bridge', name=f'{name}_image_bridge',
            arguments=[f'/{name}/camera/image_raw'],
            parameters=[{'use_sim_time': True}],
            output='screen',
        )] if cameras else []),
        # odom frame starts where the truck was spawned (off when Nav2 localizes)
        Node(
            package='tf2_ros', executable='static_transform_publisher',
            name=f'{name}_odom_tf',
            arguments=['--x', str(x), '--y', str(y), '--yaw', str(yaw),
                       '--frame-id', 'world', '--child-frame-id', f'{ns}odom'],
            parameters=[{'use_sim_time': True}],
            condition=IfCondition(LaunchConfiguration('odom_tf')),
        ),
    ]
