"""Control panel window (PyQt5). Talks to the robots only through the backend."""

import ipaddress
import math
import time

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                             QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                             QMessageBox, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget)

from .ros_backend import (ARMS, ARM_JOINTS, CAMERA_TILT_INITIAL, CAMERA_TILT_RANGE, GRIPPER_CLOSED,
                          GRIPPER_JOINT, GRIPPER_OPEN)
from .layout import NAV_PLACES, PINKY_START, TRUCKS
from .scenarios import SCENARIOS, ScenarioRunner
from .viewer import StationView

# Arm presets [예시] - rough values, tune with the sliders and copy them here.
ARM_PRESETS = {
    # Start pose = the pose the sim arms spawn in (loading_sim config/robots/omxN.yaml `rest`,
    # ROBOTIS omx_f home). Keep equal by hand when a worker changes `rest`.
    '처음 자세': [0.0, -1.57, 1.57, 1.57, 0.0],
    '상자 위': [-1.22, 0.6, 0.3, 0.7, 0.0],        # supply bin, below-right of the arm
    '적재함 위': [0.82, 0.6, 0.3, 0.7, 0.0],       # truck bed docked in the fuel zone
}
JOINT_LIMIT = {'joint1': math.pi, 'joint2': 2.0, 'joint3': 2.0, 'joint4': 2.0,
               'joint5': math.pi}
SLIDER_SCALE = 100
SLIDER_SEND_DELAY_MS = 100     # joint sliders send their pose this long after the last change
SLIDER_MOVE_SECONDS = 0.5      # trajectory time of a slider-driven move
CAMERA_SIZE = (256, 144)        # shown size, 16:9 like the 1280 x 720 Pinky camera
OMX_CAMERA_SIZE = (320, 240)    # 4:3 like the 640 x 480 wrist camera
CAMERA_STALE = 2.0              # seconds without a frame -> "영상 없음"
IMAGE_FORMATS = {'rgb8': QImage.Format_RGB888, 'bgr8': QImage.Format_BGR888,
                 'mono8': QImage.Format_Grayscale8, 'rgba8': QImage.Format_RGBA8888}


def to_qimage(msg):
    fmt = IMAGE_FORMATS.get(msg.encoding)
    if fmt is None:
        return None
    return QImage(bytes(msg.data), msg.width, msg.height, msg.step, fmt).copy()


class CameraView(QLabel):
    """Shows the latest frame of a state object with .image / .image_time."""

    def __init__(self, size):
        super().__init__('영상 없음')
        self.setFixedSize(*size)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet('background:#222; color:#bbb')
        self._shown = None

    def show_latest(self, state, attr='image'):
        image, image_time = getattr(state, attr), getattr(state, attr + '_time')
        if image is None or time.monotonic() - image_time > CAMERA_STALE:
            if self._shown is not None:
                self.clear()
                self.setText('영상 없음')
                self._shown = None
            return
        if image is self._shown:
            return
        self._shown = image
        img = to_qimage(image)
        if img is None:
            self.setText(f'형식 미지원: {image.encoding}')
            return
        self.setPixmap(QPixmap.fromImage(img).scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

def lane_text(st):
    """Lane line under the position: detector result, and Gazebo's answer when sent."""
    lane = st.lane
    if lane is None or time.monotonic() - st.lane_time > CAMERA_STALE:
        return ''
    if lane.get('centre_ahead_m') is None:
        text = '\n차선 못 찾음'
    else:
        text = (f"\n앞 {lane['ahead_m'] * 100:.0f} cm 차선 중심 {lane['centre_ahead_m'] * 100:+.1f} cm"
                f"  신뢰 {lane['confidence']:.1f}")
    truth = lane.get('truth')
    if truth and truth.get('centre_ahead_m') is not None:
        text += f"  (실제 {truth['centre_ahead_m'] * 100:+.1f} cm, {truth['lane']}번)"
    return text


FOLLOW_STATES = {'wait': '차선 찾는 중', 'follow': '차선 따라가는 중', 'hold': '선 잠깐 놓침', 'lost': '선 놓쳐 멈춤',
                 'off': '꺼짐'}


def follow_text(follow):
    if not follow:
        return 'lane_follow 없음'
    text = FOLLOW_STATES.get(follow.get('state'), follow.get('state', '-'))
    if follow.get('on'):
        text += f"  {follow.get('v', 0):.2f} m/s  {follow.get('w', 0):+.2f} rad/s"
    return text


def score_text(score):
    """Line gaps right now and the last lap, from lane_score (Gazebo truth)."""
    if not score:
        return ''
    now, laps = score.get('now') or {}, score.get('laps') or []
    text = ''
    if now.get('lane'):
        trailer = now.get('gap_trailer_m')
        text = (f"선까지 여유: 트럭 {now['gap_truck_m'] * 100:+.1f} cm"
                + (f", 트레일러 {trailer * 100:+.1f} cm" if trailer is not None else '')
                + ('  ⚠ 선 밟음' if now.get('touching') else ''))
    if laps:
        lap = laps[-1]
        text += (f"\n{lap['lap']}바퀴: 선 밟은 시간 {lap['touch_ratio'] * 100:.0f}%, "
                 f"최소 여유 {lap['min_gap_truck_m'] * 100:+.1f} cm, "
                 f"평균 벗어남 {lap['mean_abs_offset_m'] * 100:.1f} cm")
    return text


STOP_STYLE = ('QPushButton {background:#c62828; color:white; font-size:18px;'
              ' font-weight:bold; padding:12px; border-radius:6px}'
              'QPushButton:pressed {background:#8e0000}')


class PinkyConnectDialog(QDialog):
    """IP / ROS_DOMAIN_ID / namespace of one real Pinky."""

    def __init__(self, parent, name, settings):
        super().__init__(parent)
        self.setWindowTitle(f'{name} 연결 설정')
        form = QFormLayout(self)
        self.ip = QLineEdit(settings.get('ip', ''))
        self.ip.setPlaceholderText('예: 192.168.0.21 (비우면 자동으로 찾음)')
        self.domain = QSpinBox(minimum=0, maximum=232, value=int(settings.get('domain_id', 0)))
        self.ns = QLineEdit(settings.get('namespace', ''))
        self.ns.setPlaceholderText('비우면 /cmd_vel, /odom (기본 Pinky bringup)')
        form.addRow('Pinky IP', self.ip)
        form.addRow('ROS_DOMAIN_ID', self.domain)
        form.addRow('이름공간', self.ns)
        note = QLabel('포트는 따로 없습니다. ROS 2는 같은 ROS_DOMAIN_ID 안에서 서로를 찾고,\n'
                      '포트도 domain ID로 정해집니다. IP는 자동으로 못 찾는 망에서만 씁니다.')
        note.setStyleSheet('color:#555')
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('연결')
        buttons.button(QDialogButtonBox.Cancel).setText('취소')
        buttons.accepted.connect(self._check)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _check(self):
        ip = self.ip.text().strip()
        if ip:
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                QMessageBox.warning(self, '연결 설정', f'IP 형식이 아닙니다: {ip}')
                return
        self.accept()

    def settings(self):
        return {'ip': self.ip.text().strip(), 'domain_id': self.domain.value(),
                'namespace': self.ns.text().strip().strip('/')}


class PinkyPanel(QGroupBox):
    """Click a direction to keep driving that way; ■ (or another direction) changes it."""

    def __init__(self, backend, name, has_trailer):
        super().__init__(f'{name}' + (' (트럭)' if has_trailer or name in TRUCKS else ''))
        self.backend, self.name = backend, name

        self.lin = QDoubleSpinBox(decimals=2, minimum=0.01, maximum=0.3, singleStep=0.02,
                                  value=0.10, suffix=' m/s')
        self.ang = QDoubleSpinBox(decimals=1, minimum=0.1, maximum=2.0, singleStep=0.1,
                                  value=0.8, suffix=' rad/s')

        self.direction = None            # (lin, ang) signs while driving
        self.dir_buttons = {}
        pad = QGridLayout()
        for text, row, col, lin, ang in [('▲', 0, 1, 1, 0), ('◀', 1, 0, 0, 1),
                                         ('▶', 1, 2, 0, -1), ('▼', 2, 1, -1, 0)]:
            b = QPushButton(text)
            b.setFixedSize(48, 40)
            b.setCheckable(True)
            b.setStyleSheet('QPushButton:checked {background:#4caf50; color:white}')
            b.clicked.connect(lambda _, d=(lin, ang): self._set_direction(d))
            self.dir_buttons[(lin, ang)] = b
            pad.addWidget(b, row, col)
        stop = QPushButton('■')
        stop.setFixedSize(48, 40)
        stop.clicked.connect(self._stop)
        pad.addWidget(stop, 1, 1)
        self.lin.valueChanged.connect(self._resend)
        self.ang.valueChanged.connect(self._resend)

        speeds = QVBoxLayout()
        speeds.addWidget(QLabel('직진 속도'))
        speeds.addWidget(self.lin)
        speeds.addWidget(QLabel('회전 속도'))
        speeds.addWidget(self.ang)
        speeds.addStretch()

        self.camera = CameraView(CAMERA_SIZE)
        cam_box = QVBoxLayout()
        cam_box.addWidget(self.camera)
        self.lane_check = None
        if not backend.real:          # loading_lane runs in sim only for now
            self.lane_check = QCheckBox('차선 검출 표시')
            cam_box.addWidget(self.lane_check)

        top = QHBoxLayout()
        top.addLayout(pad)
        top.addSpacing(12)
        top.addLayout(speeds)
        top.addSpacing(12)
        top.addLayout(cam_box)

        self.status = QLabel()
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.status)

        self.link_label = None
        if backend.real:
            row = QHBoxLayout()
            setup = QPushButton('연결 설정')
            setup.setFixedHeight(26)
            setup.clicked.connect(self._open_connect)
            self.link_label = QLabel('-')
            row.addWidget(setup)
            row.addWidget(self.link_label, 1)
            lay.addLayout(row)

        self.nav_label = None
        if not backend.real:          # Nav2 runs with loading_bringup nav:=true (sim)
            row = QHBoxLayout()
            row.addWidget(QLabel('목적지'))
            self.place = QComboBox()
            self.place.addItems(list(NAV_PLACES))
            row.addWidget(self.place, 1)
            go = QPushButton('가기')
            go.clicked.connect(self._go)
            cancel = QPushButton('취소')
            cancel.clicked.connect(lambda: self.backend.nav_cancel(self.name))
            row.addWidget(go)
            row.addWidget(cancel)
            lay.addLayout(row)
            self.nav_label = QLabel()
            lay.addWidget(self.nav_label)
        self.follow_button = None
        if not backend.real and (has_trailer or name in TRUCKS):
            row = QHBoxLayout()
            self.follow_button = QPushButton('차선 주행 (카메라)')
            self.follow_button.setCheckable(True)
            self.follow_button.setStyleSheet('QPushButton:checked {background:#1976d2; color:white}')
            self.follow_button.clicked.connect(self._toggle_follow)
            row.addWidget(self.follow_button)
            self.follow_label = QLabel('-')
            row.addWidget(self.follow_label, 1)
            lay.addLayout(row)
            self.score_label = QLabel('')
            lay.addWidget(self.score_label)

        if has_trailer:
            row = QHBoxLayout()
            row.addWidget(QLabel('트레일러'))
            for text, attach in [('떼기', False), ('붙이기', True)]:
                b = QPushButton(text)
                b.clicked.connect(lambda _, a=attach: self.backend.trailer(self.name, a))
                row.addWidget(b)
            self.trailer_label = QLabel('-')
            row.addWidget(self.trailer_label)
            lay.addLayout(row)

        self.has_trailer = has_trailer

    def _open_connect(self):
        dlg = PinkyConnectDialog(self, self.name, self.backend.link_settings.get(self.name, {}))
        if dlg.exec_() != QDialog.Accepted:
            return
        self._set_direction(None)
        ok, text = self.backend.connect_pinky(self.name, dlg.settings())
        if not ok:
            QMessageBox.warning(self, f'{self.name} 연결', text)

    def _toggle_follow(self, on):
        self._set_direction(None)
        self.backend.lane_follow(self.name, on)

    def _stop(self):
        self.backend.nav_cancel(self.name)
        self.backend.lane_follow(self.name, False)
        self._set_direction(None)

    def _go(self):
        self._set_direction(None)
        place = self.place.currentText()
        pose = NAV_PLACES[place] or PINKY_START.get(self.name)
        ok, text = self.backend.nav_goal(self.name, *pose)
        if not ok:
            QMessageBox.warning(self, f'{self.name} 목적지', text)

    def _set_direction(self, direction):
        self.direction = direction
        for d, b in self.dir_buttons.items():
            b.setChecked(d == direction)
        self._resend()

    def _resend(self):
        if self.direction is None:
            self.backend.drive(self.name, 0.0, 0.0)
        else:
            lin, ang = self.direction
            self.backend.drive(self.name, lin * self.lin.value(), ang * self.ang.value())

    def refresh_camera(self):
        lane = self.lane_check is not None and self.lane_check.isChecked()
        self.camera.show_latest(self.backend.pinkies[self.name]['state'],
                                'lane_image' if lane else 'image')

    def refresh(self):
        st = self.backend.pinkies[self.name]['state']
        if self.direction is not None and st.cmd == (0.0, 0.0):
            # stopped elsewhere (emergency stop, scenario): clear the latched button
            self.direction = None
            for b in self.dir_buttons.values():
                b.setChecked(False)
        self.status.setText(f'위치 x {st.x:+.3f}  y {st.y:+.3f} m' + lane_text(st))
        if self.link_label is not None:
            link = self.backend.links.get(self.name)
            if link is None:
                self.link_label.setText('연결 안 됨')
                self.link_label.setStyleSheet('color:#c62828')
            else:
                alive = time.monotonic() - st.odom_time < 2.0
                self.link_label.setText(('연결됨 · ' if alive else '응답 없음 · ') + link.describe())
                self.link_label.setStyleSheet('color:#2e7d32' if alive else 'color:#e65100')
        if self.has_trailer:
            self.trailer_label.setText(st.trailer)
        if self.follow_button is not None:
            self.follow_button.setChecked(self.backend.following(self.name))
            self.follow_label.setText(follow_text(st.follow))
            self.score_label.setText(score_text(st.score))
        if self.nav_label is not None:
            ready = self.backend.nav_ready(self.name)
            self.nav_label.setText('Nav2: ' + (st.nav or '대기') if ready
                                   else 'Nav2 없음 (nav:=true로 실행하면 목적지로 갑니다)')


class ArmPanel(QGroupBox):
    """Joint, camera-tilt and gripper control of one sim OMX (arm = its namespace, omx1 / omx2)."""
    def __init__(self, backend, arm='omx1'):
        super().__init__(f'OMX 팔 - {arm}')
        self.backend, self.arm = backend, arm
        lay = QVBoxLayout(self)

        presets = QHBoxLayout()
        # omx2 has no box or bed in front of it yet: only the start pose.
        for name, pos in ARM_PRESETS.items():
            if arm != 'omx1' and name != '처음 자세':
                continue
            b = QPushButton(name)
            b.clicked.connect(lambda _, p=pos: self._go(p))
            presets.addWidget(b)
        lay.addWidget(QLabel('자세 [예시값]'))
        lay.addLayout(presets)

        grid = QGridLayout()
        self.sliders, self.target_labels, self.actual_labels = {}, {}, {}
        grid.addWidget(QLabel('관절'), 0, 0)
        grid.addWidget(QLabel('목표'), 0, 2)
        grid.addWidget(QLabel('현재'), 0, 3)
        for i, j in enumerate(ARM_JOINTS, start=1):
            s = QSlider(Qt.Horizontal)
            lim = int(JOINT_LIMIT[j] * SLIDER_SCALE)
            s.setRange(-lim, lim)
            s.valueChanged.connect(lambda v, jj=j: self._on_slider(jj, v))
            self.sliders[j] = s
            self.target_labels[j] = QLabel('+0.00')
            self.actual_labels[j] = QLabel('-')
            grid.addWidget(QLabel(j), i, 0)
            grid.addWidget(s, i, 1)
            grid.addWidget(self.target_labels[j], i, 2)
            grid.addWidget(self.actual_labels[j], i, 3)
        row_i = len(ARM_JOINTS) + 1
        lo, hi = CAMERA_TILT_RANGE
        self.tilt = QSlider(Qt.Horizontal)
        self.tilt.setRange(int(lo * SLIDER_SCALE), int(hi * SLIDER_SCALE))
        self.tilt.setValue(int(CAMERA_TILT_INITIAL * SLIDER_SCALE))
        self.tilt_label = QLabel()
        self._tilt_text(self.tilt.value())
        self.tilt.valueChanged.connect(self._on_tilt)
        grid.addWidget(QLabel('카메라 각도'), row_i, 0)
        grid.addWidget(self.tilt, row_i, 1)
        grid.addWidget(self.tilt_label, row_i, 2, 1, 2)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        # Sliders start at the spawn pose so the first drag moves from there, not from zero.
        self._send_timer = QTimer(self, singleShot=True, interval=SLIDER_SEND_DELAY_MS)
        self._send_timer.timeout.connect(lambda: self.backend.move_arm(
            self._slider_positions(), SLIDER_MOVE_SECONDS, self.arm))
        self._set_sliders(ARM_PRESETS['처음 자세'])

        row = QHBoxLayout()
        self.seconds = QDoubleSpinBox(decimals=1, minimum=0.5, maximum=10.0, value=2.0,
                                      suffix=' 초')
        copy = QPushButton('현재 자세 가져오기')
        copy.clicked.connect(lambda: self._set_sliders(self.backend.arm_positions(self.arm)))
        row.addWidget(QLabel('자세 버튼 걸리는 시간'))
        row.addWidget(self.seconds)
        row.addStretch()
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(copy)
        lay.addLayout(row2)

        grip = QHBoxLayout()
        grip.addWidget(QLabel('그리퍼'))
        for text, pos in [('열기', GRIPPER_OPEN), ('닫기', GRIPPER_CLOSED)]:
            b = QPushButton(text)
            b.clicked.connect(lambda _, p=pos: self.backend.set_gripper(p, self.arm))
            grip.addWidget(b)
        self.grip_label = QLabel('-')
        grip.addWidget(self.grip_label)
        grip.addStretch()
        lay.addLayout(grip)

    def _tilt_text(self, v):
        self.tilt_label.setText(f'{math.degrees(v / SLIDER_SCALE):+.0f}° (+ 아래)')

    def _on_tilt(self, v):
        self._tilt_text(v)
        self.backend.set_camera_tilt(v / SLIDER_SCALE, self.arm)

    def _slider_positions(self):
        return [self.sliders[j].value() / SLIDER_SCALE for j in ARM_JOINTS]

    def _on_slider(self, joint, v):
        # Moving a slider by hand sends the pose at once (debounced while dragging).
        self.target_labels[joint].setText(f'{v / SLIDER_SCALE:+.2f}')
        self._send_timer.start()

    def _set_sliders(self, positions):
        # Set without sending: presets send their own move, 현재 자세 가져오기 must not move.
        for j, p in zip(ARM_JOINTS, positions):
            s = self.sliders[j]
            s.blockSignals(True)
            s.setValue(int(round(p * SLIDER_SCALE)))
            s.blockSignals(False)
            self.target_labels[j].setText(f'{s.value() / SLIDER_SCALE:+.2f}')

    def _go(self, positions):
        self._set_sliders(positions)
        self.backend.move_arm(positions, self.seconds.value(), self.arm)

    def refresh(self):
        joints = self.backend.arms[self.arm]['state'].joints
        for j in ARM_JOINTS:
            if j in joints:
                self.actual_labels[j].setText(f'{joints[j]:+.2f}')
        if GRIPPER_JOINT in joints:
            g = joints[GRIPPER_JOINT]
            self.grip_label.setText(f'{g:.2f} ({"열림" if g > GRIPPER_OPEN / 2 else "닫힘"})')


STATE_TEXT = {'idle': ('대기', '#2e7d32'), 'busy': ('싣는 중', '#1565c0'),
              'stopped': ('멈춤 - 사람 확인 필요', '#e65100'), 'error': ('오류 - 사람 확인 필요', '#c62828')}


class StationPanel(QGroupBox):
    """Real OMX through omx_loading's station controller (omx-station).

    The real arm is moved by omx_loading's executor (policy or replay), not by
    joint commands, so this panel only sends /load and /stop and shows /state.
    Every /load asks the operator first (omx_loading rule: arm-moving commands
    run only after a person has checked).
    """

    def __init__(self, station):
        super().__init__('OMX 팔 - 실물 (omx-station)')
        self.station = station
        lay = QVBoxLayout(self)

        self.state_label = QLabel('-')
        self.state_label.setStyleSheet('font-size:16px; font-weight:bold')
        self.detail = QLabel('-')
        self.detail.setWordWrap(True)
        lay.addWidget(QLabel(f'주소 {station.url}'))
        lay.addWidget(self.state_label)
        lay.addWidget(self.detail)

        form = QGridLayout()
        self.item = QComboBox()
        self.item.setEditable(True)
        self.item.addItems(['green', 'white', 'red'])
        self.slot = QSpinBox(minimum=0, maximum=9)
        form.addWidget(QLabel('부품'), 0, 0)
        form.addWidget(self.item, 0, 1)
        form.addWidget(QLabel('적재함 칸'), 1, 0)
        form.addWidget(self.slot, 1, 1)
        lay.addLayout(form)

        row = QHBoxLayout()
        load = QPushButton('싣기 (/load)')
        load.setMinimumHeight(36)
        load.clicked.connect(self._load)
        stop = QPushButton('멈춤 (/stop)')
        stop.setMinimumHeight(36)
        stop.clicked.connect(self.stop)
        row.addWidget(load)
        row.addWidget(stop)
        lay.addLayout(row)

        self.last = QLabel('')
        self.last.setWordWrap(True)
        lay.addWidget(self.last)
        lay.addStretch()

    def _load(self):
        ans = QMessageBox.warning(
            self, '실물 OMX 싣기',
            '실물 OMX 팔이 움직입니다.\n\n'
            '- 팔 주변에 사람과 물건이 없는지\n'
            '- 트럭이 정차 자리에 서 있는지\n'
            '- 공급 상자에 부품이 있는지\n\n'
            '확인했으면 "예"를 누르세요.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            self.last.setText('싣기 취소')
            return
        ok, text = self.station.load(self.item.currentText().strip(), self.slot.value())
        self.last.setText(text)

    def stop(self):
        ok, text = self.station.stop()
        self.last.setText(text)

    def refresh(self):
        state, error = self.station.snapshot()
        if state is None:
            self.state_label.setText('omx-station 연결 안 됨')
            self.state_label.setStyleSheet('font-size:16px; font-weight:bold; color:#c62828')
            self.detail.setText(error or '')
            return
        text, color = STATE_TEXT.get(state.get('state'), (state.get('state'), '#333'))
        self.state_label.setText(text)
        self.state_label.setStyleSheet(f'font-size:16px; font-weight:bold; color:{color}')
        self.detail.setText(f"작업 {state.get('job') or '-'} · 결과 {state.get('result') or '-'}\n"
                            f"팔이 트럭에서 비킴: {'예' if state.get('clear') else '아니요'}")


class MainWindow(QMainWindow):
    def __init__(self, backend, pinkies, trailer_pinkies, mode='sim', sim_poses=None,
                 station=None):
        super().__init__()
        self.setWindowTitle('적재소 조종판' + (' - 시뮬레이션' if mode == 'sim' else ' - 실물'))
        self.backend = backend

        central = QWidget()
        lay = QVBoxLayout(central)

        # scenario bar
        self.runner = ScenarioRunner(backend)
        bar = QHBoxLayout()
        for n, sc in SCENARIOS.items():
            b = QPushButton(sc['name'])
            b.setMinimumHeight(36)
            b.clicked.connect(lambda _, k=n: self.runner.start(k))
            bar.addWidget(b)
        halt = QPushButton('시나리오 멈춤')
        halt.setMinimumHeight(36)
        halt.clicked.connect(lambda: self.runner.stop())
        bar.addWidget(halt)
        self.scenario_label = QLabel('시나리오: 대기')
        bar.addWidget(self.scenario_label, 1)
        self.runner.status.connect(self.scenario_label.setText)
        lay.addLayout(bar)

        body = QHBoxLayout()
        left = QVBoxLayout()
        self.pinky_panels = [PinkyPanel(backend, n, n in trailer_pinkies) for n in pinkies]
        for p in self.pinky_panels:
            left.addWidget(p)
        left.addStretch()
        # sim: joint control over ROS. real: /load /stop through omx-station only,
        # so no joint command can reach the real arm from this window.
        self.station = station
        # sim: omx1 and omx2 side by side (omx2 on the right); real: the station panel only
        if mode == 'real':
            self.arm_panels = [StationPanel(station)]
            arm_names = ['omx1']
        else:
            arm_names = list(ARMS)
            self.arm_panels = [ArmPanel(backend, n) for n in arm_names]
        self.view = StationView(backend, pinkies, sim_poses)
        body.addLayout(left)
        body.addWidget(self.view, 1)
        self.omx_cameras = []
        for name, panel in zip(arm_names, self.arm_panels):
            panel.setMaximumWidth(400)
            col = QVBoxLayout()
            cam_box = QGroupBox(f'{name} 손목 카메라')
            cam_lay = QVBoxLayout(cam_box)
            cam = CameraView(OMX_CAMERA_SIZE)
            cam_lay.addWidget(cam, alignment=Qt.AlignHCenter)
            self.omx_cameras.append((name, cam))
            col.addWidget(cam_box)
            col.addWidget(panel, 1)
            body.addLayout(col)
        lay.addLayout(body, 1)

        stop = QPushButton('비상 정지  (Pinky 전부 멈춤 · 팔 그 자리 유지)' if mode == 'sim' else
                           '비상 정지  (Pinky 전부 멈춤 · omx-station /stop)')
        stop.setStyleSheet(STOP_STYLE)
        stop.clicked.connect(self.emergency_stop)
        lay.addWidget(stop)

        self.setCentralWidget(central)
        self.statusBar().showMessage(
            '대상: 시뮬레이션 (Gazebo, loading_sim)' if mode == 'sim'
            else f'대상: 실물 (Pinky ROS 토픽 · OMX {station.url if station else "-"})')

        timer = QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(200)
        view_timer = QTimer(self)
        view_timer.timeout.connect(self._fast_refresh)
        view_timer.start(100)

    def _fast_refresh(self):
        self.view.update()
        for p in self.pinky_panels:
            p.refresh_camera()
        for name, cam in self.omx_cameras:
            cam.show_latest(self.backend.arms[name]['state'])

    def emergency_stop(self):
        self.runner.stop()
        self.backend.stop_all()
        if self.station is not None:
            self.station.stop()

    def refresh(self):
        for p in self.pinky_panels:
            p.refresh()
        for panel in self.arm_panels:
            panel.refresh()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Space, Qt.Key_Escape):
            self.emergency_stop()
        else:
            super().keyPressEvent(event)
