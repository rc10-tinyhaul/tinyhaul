"""자리 작업 순서 (기술 요구사항 3.3절, 기능명세 INT-2).

트럭이 팔 옆에 선 뒤 팔이 일을 하고 물러날 때까지의 순서다. 자리 이름과 요청 종류만 바꿔
적재소, 하역장, 충전소가 함께 쓴다.

    1. stopped  트럭이 정차 구역 안에 멈췄는지 확인한다. 아니면 팔에 요청하지 않는다
    2. request  로봇팔 제어기에 POST /<kind>
    3. wait     GET /state 를 읽으며 결과를 기다린다. 시간 제한을 넘으면 POST /stop 을 보내고 사람을 부른다
    4. clear    팔이 물러났는지(clear) 확인한다. 아니면 트럭을 출발시키지 않는다
    5. 결과     ok, failed(다시 해 볼 만함), need_human(사람이 봐야 함)

ROS 를 쓰지 않는다. 트럭과 팔은 넘겨받은 객체로만 다룬다(truck.py, arm_client.py). 그래서 가짜
트럭과 가짜 팔로 시험할 수 있다. 결과를 받아 트럭을 출발시킬지는 부르는 쪽(charge.py 등)이 정한다.
"""

import threading
import time
from dataclasses import dataclass

from .arm_client import ArmError

OK, FAILED, NEED_HUMAN = 'ok', 'failed', 'need_human'
STEPS = ('stopped', 'request', 'wait', 'clear')


@dataclass
class Outcome:
    result: str              # ok | failed | need_human
    step: str                # 마지막으로 한 단계 (STEPS)
    note: str = ''           # 실패나 사람 호출의 이유
    job: str = None          # 로봇팔 제어기가 준 작업 번호


class StationStep:
    """한 자리의 작업 순서. run() 은 끝날 때까지 돌아오지 않으므로 따로 스레드에서 부른다.

    place     자리 이름. 트럭에게 섰는지 물을 때와 기록에 쓴다
    kind      로봇팔 요청 종류 (sort, load, unload, charge)
    arm       request(kind, body), state(), stop() 이 있는 객체 (arm_client.ArmClient)
    truck     stopped(name, place) 가 있는 객체 (truck.Truck)
    record    step(...) 이 있는 객체 (record.Record). None 이면 기록하지 않는다
    timeout   팔의 결과를 기다리는 시간 [초]
    stop_wait 트럭이 섰다고 확인될 때까지 기다리는 시간 [초]
    on_step   단계를 시작할 때 부름: on_step(step)
    on_arm    /state 를 읽을 때마다 부름: on_arm(state dict)
    """

    def __init__(self, place, kind, arm, truck, record=None, timeout=60.0, stop_wait=30.0,
                 poll=0.5, on_step=None, on_arm=None, clock=time.monotonic, sleep=time.sleep):
        self.place, self.kind = place, kind
        self.arm, self.truck, self.record = arm, truck, record
        self.timeout, self.stop_wait, self.poll = timeout, stop_wait, poll
        self.on_step = on_step or (lambda step: None)
        self.on_arm = on_arm or (lambda state: None)
        self.clock, self.sleep = clock, sleep

    def run(self, truck, body, cancel=None):
        """truck 이름과 요청 본문으로 한 번 돈다. cancel(threading.Event)이 켜지면 멈추고 사람을 부른다."""
        cancel = cancel or threading.Event()
        self._truck, self._job = truck, None

        # 1. 섰는지 확인
        start = self._begin('stopped')
        deadline = self.clock() + self.stop_wait
        while not self.truck.stopped(truck, self.place):
            if cancel.is_set():
                return self._end('stopped', start, NEED_HUMAN, '전체 정지')
            if self.clock() >= deadline:
                return self._end('stopped', start, FAILED, '트럭이 정차 구역에 서지 않았습니다')
            self.sleep(self.poll)
        self._end('stopped', start, OK)

        # 2. 팔에 요청
        start = self._begin('request')
        try:
            code, answer = self.arm.request(self.kind, body)
        except ArmError as e:
            # 요청이 제어기에 닿지 않았으면 팔은 움직이지 않았다. 닿았는지 모르면 사람이 본다
            return self._end('request', start, NEED_HUMAN if e.reached else FAILED, str(e))
        if code == 409:
            return self._end('request', start, FAILED, '팔이 다른 작업을 하는 중입니다')
        if code != 200 or not answer.get('job'):
            return self._end('request', start, NEED_HUMAN, f'제어기가 거절했습니다 ({code}: {answer})')
        self._job = answer['job']
        self._end('request', start, OK)

        # 3. 결과를 기다림
        start = self._begin('wait')
        deadline = self.clock() + self.timeout
        state, error = None, ''
        while True:
            if cancel.is_set():
                self._stop_arm()
                return self._end('wait', start, NEED_HUMAN, '전체 정지')
            try:
                state, error = self.arm.state(), ''
            except ArmError as e:                # 연결이 끊겨도 트럭은 출발시키지 않고 계속 묻는다
                state, error = None, str(e)
            if state is not None:
                self.on_arm(state)
                if state.get('job') != self._job:
                    return self._end('wait', start, NEED_HUMAN,
                                     f"제어기의 작업이 바뀌었습니다 ({state.get('job')})")
                if state.get('state') in ('stopped', 'error'):
                    return self._end('wait', start, NEED_HUMAN, f"팔이 {state['state']} 상태입니다")
                if state.get('state') == 'idle' and state.get('result'):
                    break
            if self.clock() >= deadline:
                self._stop_arm()
                note = f'{self.timeout:g}초 안에 끝나지 않았습니다'
                return self._end('wait', start, NEED_HUMAN, note + (f' (마지막 오류: {error})' if error else ''))
            self.sleep(self.poll)
        result = state['result']
        if result not in (OK, FAILED, NEED_HUMAN):
            return self._end('wait', start, NEED_HUMAN, f'알 수 없는 결과: {result}')
        self._end('wait', start, result)
        if result == NEED_HUMAN:
            return Outcome(NEED_HUMAN, 'wait', '팔이 사람을 불렀습니다', self._job)

        # 4. 팔이 물러났는지
        start = self._begin('clear')
        if not state.get('clear'):
            return self._end('clear', start, NEED_HUMAN, '팔이 트럭에서 물러나지 않았습니다')
        self._end('clear', start, OK)
        return Outcome(result, 'clear', '' if result == OK else '팔이 실패를 알렸습니다', self._job)

    # ---- 도우미
    def _begin(self, step):
        self.on_step(step)
        return (self.clock(), time.time())

    def _end(self, step, start, result, note=''):
        if self.record is not None:
            self.record.step(truck=self._truck, place=self.place, step=step, result=result,
                             started=start[1], seconds=self.clock() - start[0], job=self._job,
                             note=note)
        return Outcome(result, step, note, self._job)

    def _stop_arm(self):
        try:
            self.arm.stop()
        except ArmError:
            pass                                   # 닿지 않아도 결과는 사람 호출이다
