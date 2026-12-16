"""Entry point: ros2 run loading_ui loading_ui

    --pinkies pinky1 pinky2     Pinkies to show
    --trailer pinky1            Pinkies that pull a trailer
    --mode sim|real             sim: Gazebo (default). real: real robots; OMX via omx-station
    --station-url URL           omx-station address in real mode (default http://localhost:8091)
    --screenshot out.png        Render the window once to a PNG and exit (preview)
"""

import argparse
import sys

import rclpy
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QApplication

from .ros_backend import RosBackend
from .sim_poses import SimPoses
from .station_client import StationClient
from .window import MainWindow


def main():
    parser = argparse.ArgumentParser(prog='loading_ui')
    parser.add_argument('--pinkies', nargs='+', default=['pinky1', 'pinky2'])
    parser.add_argument('--trailer', nargs='*', default=['pinky1'])
    parser.add_argument('--mode', choices=['sim', 'real'], default='sim')
    parser.add_argument('--station-url', default='http://localhost:8091')
    parser.add_argument('--screenshot')
    args, ros_args = parser.parse_known_args(rclpy.utilities.remove_ros_args(sys.argv)[1:])

    rclpy.init(args=sys.argv)
    backend = RosBackend(args.pinkies, set(args.trailer), real=args.mode == 'real')

    app = QApplication(sys.argv[:1])
    sim_poses = SimPoses() if args.mode == 'sim' else None
    station = StationClient(args.station_url) if args.mode == 'real' else None
    win = MainWindow(backend, args.pinkies, set(args.trailer), args.mode, sim_poses, station)
    win.resize(1480, 720)
    win.show()

    if args.screenshot:
        app.processEvents()
        win.refresh()
        win.grab().save(args.screenshot)
        backend.close_links()
        backend.destroy_node()
        rclpy.shutdown()
        return

    spin = QTimer()
    def spin_all():
        rclpy.spin_once(backend, timeout_sec=0)
        backend.spin_links()
    spin.timeout.connect(spin_all)
    spin.start(10)

    code = app.exec_()
    backend.stop_all()
    rclpy.spin_once(backend, timeout_sec=0.1)
    backend.close_links()
    backend.destroy_node()
    rclpy.shutdown()
    sys.exit(code)


if __name__ == '__main__':
    main()
