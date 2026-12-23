"""노드가 명령을 거절하는 경우. 이 패키지가 설치된 곳(scripts/check.sh 의 colcon test)에서만 돈다.

호스트에서 돌리면 ROS 가 깔려 있어도 이 패키지와 loading_sim 이 설치되어 있지 않아 노드가 설정
파일을 찾지 못하므로 이 파일의 시험만 건너뛴다.

모듈을 불러올 때 pytest.skip 을 부르지 않는다. ROS 의 launch_testing pytest 플러그인이 수집할 때
모듈을 미리 불러 보는데, 그때 건너뛰기 예외가 나면 test 폴더의 다른 시험까지 수집되지 않는다.
"""

import threading
import time

import pytest


def _not_installed():
    """rclpy 가 있고 이 패키지와 loading_sim 이 설치되어 있으면 None, 아니면 그 이유.

    어떤 예외든 종류와 설명을 이유에 남긴다. 예상한 것(ImportError, PackageNotFoundError)이
    아닌 오류도 조용히 묻히지 않고 건너뛴 사유(pytest -rs)에 그대로 보인다.
    """
    try:
        import rclpy  # noqa: F401
        from ament_index_python.packages import get_package_share_directory
        for package in ('tinyhaul_mission', 'loading_sim'):
            get_package_share_directory(package)
    except Exception as e:
        return f'{type(e).__name__}: {e}'
    return None


REASON = _not_installed()
INSTALLED = REASON is None
pytestmark = pytest.mark.skipif(
    not INSTALLED, reason=f'설치된 패키지가 아님 ({REASON}). scripts/check.sh 로 돌립니다')

if INSTALLED:
    import rclpy
    from rclpy.parameter import Parameter
    from tinyhaul_mission.node import AlreadyRunning, MissionNode


@pytest.fixture
def node():
    rclpy.init()
    made = MissionNode(parameter_overrides=[Parameter('only_one', value=0.0)])
    yield made
    made.cancel.set()                               # 남은 일을 멈추고 끝나기를 기다린 뒤 노드를 닫는다
    for thread in made.busy.values():
        thread.join(timeout=3.0)
    made.destroy_node()
    rclpy.shutdown()


def test_second_truck_is_refused_while_the_spot_is_taken(node):
    node._charge('pinky1', {'go': False})          # 가짜 트럭: 아무도 "섰음"을 알리지 않아 자리에서 기다림
    assert node.trucks['pinky1']['state'] in ('to_charge', 'at_charge')
    node._charge('pinky2', {'go': False})
    assert '충전 자리를 pinky1 이 쓰는 중입니다' == node.note
    assert 'pinky2' not in node.busy


def test_resume_does_not_wait_for_a_stopping_job(node):
    hold = threading.Event()
    node.busy['pinky1'] = threading.Thread(target=hold.wait, daemon=True)
    node.busy['pinky1'].start()
    node.cancel.set()
    node._change('pinky1', {**node.trucks['pinky1'], 'state': 'need_human'})
    start = time.monotonic()
    node._resume(None, {})
    assert time.monotonic() - start < 0.5
    assert '멈추는 중' in node.note
    assert node.trucks['pinky1']['state'] == 'need_human' and node.cancel.is_set()
    hold.set()
    node.busy['pinky1'].join(timeout=1.0)
    node._resume(None, {})
    assert node.trucks['pinky1']['state'] == 'idle' and not node.cancel.is_set()


def test_resume_leaves_a_truck_that_failed_before_the_stop(node):
    node._change('pinky1', {**node.trucks['pinky1'], 'state': 'need_human', 'note': '팔이 실패를 알렸습니다'})
    node.cancel.set()
    node._change('pinky2', {**node.trucks['pinky2'], 'state': 'need_human', 'note': '전체 정지'})
    assert node.trucks['pinky1']['why'] == 'fault' and node.trucks['pinky2']['why'] == 'stop'
    node._ack('pinky1', {})                         # 정지 중에는 ack 를 받지 않는다
    assert 'resume' in node.note and node.trucks['pinky1']['state'] == 'need_human'
    node._resume(None, {})
    assert not node.cancel.is_set()
    assert node.trucks['pinky2']['state'] == 'idle' and node.trucks['pinky2']['why'] is None
    assert node.trucks['pinky1']['state'] == 'need_human' and 'pinky1' in node.note
    node._ack('pinky1', {})
    assert node.trucks['pinky1']['state'] == 'idle'


def test_ack_is_refused_for_a_truck_that_is_not_waiting_for_a_person(node):
    node.trucks['pinky1'] = {**node.trucks['pinky1'], 'state': 'parked', 'place': 'garage_a'}
    node._ack('pinky1', {})
    assert node.trucks['pinky1']['state'] == 'parked' and 'ack 할 것이 없습니다' in node.note


def test_released_truck_keeps_the_spot_until_it_moves(node):
    node.trucks['pinky1'] = {**node.trucks['pinky1'], 'state': 'released', 'place': 'charge'}
    node._charge('pinky2', {'go': False})
    assert node.note == '충전 자리를 pinky1 이 쓰는 중입니다' and 'pinky2' not in node.busy
    node._go('pinky1', {'place': 'garage_a_road'})  # 다른 곳으로 떠나면 자리가 풀림
    node.busy['pinky1'].join(timeout=3.0)
    node._charge('pinky2', {'go': False})
    assert node.trucks['pinky2']['place'] == 'charge' and 'pinky2' in node.busy


def test_truck_that_is_not_ready_is_refused_and_takes_no_spot(node):
    node.truck.not_ready.add('pinky2')              # Nav2 가 아직 켜지는 중인 트럭
    node._charge('pinky2', {'go': True})
    assert '준비되지 않았습니다' in node.note and 'pinky2' not in node.busy
    assert node.trucks['pinky2']['state'] == 'idle'
    node._go('pinky2', {'place': 'garage_b_road'})
    assert '준비되지 않았습니다' in node.note and 'pinky2' not in node.busy
    node._charge('pinky1', {'go': False})           # 자리를 차지하지 않았으므로 다른 트럭은 받는다
    assert 'pinky1' in node.busy
    node.truck.not_ready.clear()


def test_state_says_which_truck_is_ready(node):
    import json
    seen = []
    node.state_pub.publish = lambda msg: seen.append(json.loads(msg.data))
    node.truck.not_ready.add('pinky2')
    node._publish()
    assert seen[-1]['trucks']['pinky1']['ready'] is True
    assert seen[-1]['trucks']['pinky2']['ready'] is False


def test_second_manager_does_not_start(node):
    with pytest.raises(AlreadyRunning):
        MissionNode(parameter_overrides=[Parameter('only_one', value=3.0)])


def test_sim_restart_clears_the_remembered_poses(node):
    from nav_msgs.msg import Odometry
    from tinyhaul_mission.ros_truck import RosTruck
    truck = RosTruck(node, ['pinky1'], node.base, node.stations)
    cleared = []
    truck.tf.clear = lambda: cleared.append(True)
    entry = truck.trucks['pinky1']
    for seconds in (20, 21, 0):                     # 시뮬레이션을 다시 띄워 시간이 0 으로 돌아감
        msg = Odometry()
        msg.header.stamp.sec = seconds
        truck._on_odom(entry, msg)
    assert cleared == [True]
    assert truck.ready('pinky1') is False           # Nav2 가 없으면 준비되지 않은 것


def command(node, **body):
    import json
    from std_msgs.msg import String
    node._on_command(String(data=json.dumps(body)))


def test_order_command_adds_missions_and_a_bad_one_is_refused(node):
    command(node, cmd='order', item='hazard', to='A', count=2)
    assert [m.id for m in node.board.missions] == ['m-0001', 'm-0002'] and 'm-0001, m-0002' in node.note
    command(node, cmd='order', item='gold', to='A')
    assert '모르는 화물 종류' in node.note and len(node.board.missions) == 2
    command(node, cmd='order')                      # 버튼 하나: 정해진 개수, 종류와 칸은 적재소가 정한다
    assert len(node.board.missions) == 2 + node.plan['order_count']
    assert node.board.missions[-1].item is None and node.board.missions[-1].to is None
    command(node, cmd='cancel', mission='m-0002')
    assert node.board.missions[1].state == 'failed'


def test_dispatch_gives_the_mission_to_one_truck_and_keeps_the_other_home(node):
    command(node, cmd='order', item='hazard', to='A', count=2)
    node._dispatch()
    assert node.trucks['pinky1']['mission'] == 'm-0001' and node.trucks['pinky1']['place'] == 'load'
    assert 'pinky2' not in node.busy and node.board.missions[1].state == 'queued'
    node._dispatch()                                # 일하는 트럭에게는 다시 주지 않는다
    assert node.board.missions[1].truck is None


def test_dispatch_leaves_trucks_alone_during_an_emergency_stop(node):
    command(node, cmd='order', item='hazard', to='A')
    node.cancel.set()
    node._dispatch()
    assert node.busy == {} and node.board.missions[0].state == 'queued'
    command(node, cmd='order', item='cold', to='B')    # 정지 중에도 주문은 받아 쌓아 둔다
    assert len(node.board.missions) == 6 and '정지를 푼 뒤' in node.note
    command(node, cmd='resume')
    node._dispatch()
    assert 'pinky1' in node.busy


def test_ack_keeps_the_place_and_resumes_the_stuck_mission(node):
    command(node, cmd='order', item='hazard', to='A')
    mission = node.board.take('pinky1')
    node.board.update(mission, state='need_human', stage='loading', note='팔이 실패를 알렸습니다')
    node.trucks['pinky1'] = {**node.trucks['pinky1'], 'state': 'need_human', 'place': 'load'}
    command(node, cmd='ack', truck='pinky1')
    assert node.trucks['pinky1']['state'] == 'idle' and node.trucks['pinky1']['place'] == 'load'
    assert mission.state == 'loading' and 'loading 단계부터' in node.note


def test_state_carries_missions_and_stations(node):
    import json
    seen = []
    node.state_pub.publish = lambda msg: seen.append(json.loads(msg.data))
    command(node, cmd='order', item='cold', to='B')
    node.trucks['pinky2'] = {**node.trucks['pinky2'], 'place': 'charge'}
    node._publish()
    body = seen[-1]
    assert body['missions'][0]['id'] == 'm-0001' and body['missions'][0]['state'] == 'queued'
    assert body['stations']['charge']['truck'] == 'pinky2' and body['stations']['load']['truck'] is None
    assert body['stations']['unload'] == {'place': 'dock', 'enabled': False, 'truck': None, 'arm': None}


class StubArm:
    """정해진 /state 를 돌려주는 제어기. state 가 None 이면 닿지 않는다."""

    def __init__(self, state):
        self.value, self.url = state, 'stub'

    def state(self):
        if self.value is None:
            from tinyhaul_mission.arm_client import ArmError
            raise ArmError('연결 안 됨', reached=False)
        return self.value

    def stop(self):
        return {'state': 'stopped'}


def stopped_at_charge(node, arm_state):
    """충전 자리에서 전체 정지로 멈춘 pinky1 과, arm_state 를 알리는 충전소 제어기."""
    node.arms['charge'] = StubArm(arm_state)
    node.cancel.set()
    node._change('pinky1', {**node.trucks['pinky1'], 'state': 'need_human', 'place': 'charge',
                            'note': '전체 정지'})
    assert node.trucks['pinky1']['why'] == 'stop'


def test_resume_keeps_a_truck_whose_arm_has_not_backed_off(node):
    stopped_at_charge(node, {'state': 'stopped', 'result': 'need_human', 'clear': False, 'phase': 'holding'})
    node._resume(None, {})
    truck = node.trucks['pinky1']
    assert not node.cancel.is_set()                 # 정지는 풀리고, 이 트럭만 남는다
    assert truck['state'] == 'need_human' and truck['why'] == 'fault' and truck['place'] == 'charge'
    assert '물러났는지' in truck['note'] and 'pinky1' in node.note
    node._dispatch()
    assert 'pinky1' not in node.busy
    node._ack('pinky1', {})                         # 사람이 팔을 정리하고 확인하면 풀린다
    assert node.trucks['pinky1']['state'] == 'idle'


def test_resume_keeps_a_truck_whose_arm_does_not_answer(node):
    stopped_at_charge(node, None)
    node._resume(None, {})
    assert node.trucks['pinky1']['state'] == 'need_human' and '응답 없음' in node.trucks['pinky1']['note']


def test_resume_frees_a_truck_whose_arm_is_clear(node):
    stopped_at_charge(node, {'state': 'idle', 'result': None, 'clear': True, 'phase': None})
    node._resume(None, {})
    assert node.trucks['pinky1']['state'] == 'idle' and node.trucks['pinky1']['place'] == 'charge'


def test_ack_is_refused_while_the_arm_is_still_moving(node):
    node.arms['charge'] = StubArm({'state': 'busy', 'result': None, 'clear': False, 'phase': 'removing'})
    node._change('pinky1', {**node.trucks['pinky1'], 'state': 'need_human', 'place': 'charge'})
    node._ack('pinky1', {})
    assert node.trucks['pinky1']['state'] == 'need_human' and '움직이는 중' in node.note
