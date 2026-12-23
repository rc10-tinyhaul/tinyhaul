"""단계 기록 (기능명세 INT-4). 한 단계가 끝날 때마다 JSON 한 줄을 파일 끝에 붙인다.

    {"time": "2026-12-17T14:03:05.120", "truck": "pinky1", "place": "charge", "step": "wait",
     "result": "ok", "seconds": 12.4, "job": "j-3", "note": "", "mission": null}

time 은 그 단계를 시작한 시각이다. 성공률, 단계별 시간, 사람 호출 횟수는 이 파일에서 센다.

mission 은 그 단계가 속한 임무 번호다(충전처럼 임무가 아닌 일은 null). 임무가 끝나거나 사람을 부르면
step 이 "mission" 인 줄이 하나 더 남는다: seconds 는 트럭에 배정된 뒤로 걸린 시간, result 는 ok(끝),
need_human(사람을 부름), failed(취소)다. 한 바퀴의 성공률은 이 줄로 센다.
"""

import json
import os
import threading
from datetime import datetime


class Record:
    def __init__(self, path=''):
        """path 가 비어 있으면 파일에 쓰지 않고 lines 에만 남긴다(시험용)."""
        self.path = os.path.expanduser(path) if path else ''
        self.lines = []
        self._lock = threading.Lock()
        if self.path:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)

    def step(self, truck, place, step, result, started, seconds, job=None, note='', mission=None):
        line = {
            'time': datetime.fromtimestamp(started).isoformat(timespec='milliseconds'),
            'truck': truck, 'place': place, 'step': step, 'result': result,
            'seconds': round(float(seconds), 2), 'job': job, 'note': note, 'mission': mission,
        }
        with self._lock:
            self.lines.append(line)
            if self.path:
                with open(self.path, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(line, ensure_ascii=False) + '\n')
        return line

    def tagged(self, mission):
        """step() 이 남기는 줄마다 임무 번호를 붙이는 기록. 자리 작업 순서(StationStep)에 넘긴다."""
        return _Tagged(self, mission)


class _Tagged:
    def __init__(self, record, mission):
        self.record, self.mission = record, mission

    def step(self, **values):
        return self.record.step(**{'mission': self.mission, **values})
