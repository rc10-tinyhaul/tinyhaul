"""Client for omx_loading's station controller (omx-station), standard library only.

API (omx_loading docs/trd.md, chapter 5):
    POST /load   {"mission": "m-0001", "item": "red", "slot": 0} -> {"job": "j-12"}
    GET  /state  -> {"state": "idle|busy|stopped|error", "job", "result", "clear"}
    POST /stop   -> {"state": ...}

A background thread polls /state so the window never waits on the network.
"""

import json
import threading
import time
import urllib.error
import urllib.request


class StationClient:
    def __init__(self, url='http://localhost:8091', poll=0.5, timeout=1.0):
        self.url = url.rstrip('/')
        self.timeout = timeout
        self._lock = threading.Lock()
        self._state = None          # last /state answer
        self._error = '연결 전'
        self._count = 0
        self._running = True
        threading.Thread(target=self._poll, args=(poll,), daemon=True).start()

    # ---- requests
    def _request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:          # 409 busy etc. still carry JSON
            try:
                return e.code, json.loads(e.read() or b'{}')
            except ValueError:
                return e.code, {'error': str(e)}

    def load(self, item, slot):
        """Start one load. Returns (ok, text)."""
        self._count += 1
        body = {'mission': f'ui-{self._count:04d}', 'item': item, 'slot': int(slot)}
        try:
            code, ans = self._request('POST', '/load', body)
        except OSError as e:
            return False, f'연결 실패: {e}'
        if code == 200:
            return True, f"시작 {ans.get('job')} ({body['mission']}, {item}, 칸 {slot})"
        return False, f"거절 {code}: {ans.get('error', ans)}"

    def stop(self):
        try:
            code, ans = self._request('POST', '/stop')
        except OSError as e:
            return False, f'연결 실패: {e}'
        return code == 200, f"멈춤 요청: {ans.get('state', ans)}"

    # ---- state
    def _poll(self, period):
        while self._running:
            try:
                code, ans = self._request('GET', '/state')
                with self._lock:
                    self._state, self._error = (ans, None) if code == 200 else (None, f'HTTP {code}')
            except OSError as e:
                with self._lock:
                    self._state, self._error = None, f'연결 안 됨 ({getattr(e, "reason", e)})'
            time.sleep(period)

    def snapshot(self):
        """(state dict or None, error text or None)."""
        with self._lock:
            return self._state, self._error

    def close(self):
        self._running = False
