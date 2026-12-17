"""로봇팔 제어기에 요청하는 쪽 (기술 요구사항 3.2절). 표준 라이브러리만 쓴다.

    POST /<kind>  {"truck": "pinky1"} 등   -> {"job": "j-14"}   (바쁘면 409)
    GET  /state                           -> {"state", "job", "result", "clear", "phase"}
    POST /stop                            -> {"state": "stopped"}

요청 부분은 조종판의 loading_ui/station_client.py 를 바탕으로 했다. 조종판의 것은 창을 위해
뒤에서 상태를 계속 읽고, 이것은 부를 때마다 한 번 묻는다.
"""

import json
import urllib.error
import urllib.request


class ArmError(Exception):
    """제어기와 주고받지 못함. reached 가 False 이면 요청이 제어기에 닿지 않은 것이 확실하다."""

    def __init__(self, text, reached=True):
        super().__init__(text)
        self.reached = reached


class ArmClient:
    def __init__(self, url, timeout=2.0):
        self.url = url.rstrip('/')
        self.timeout = timeout

    def _call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        if method == 'POST' and data is None:
            data = b''
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:          # 409 busy 등도 JSON 을 담고 온다
            try:
                return e.code, json.loads(e.read() or b'{}')
            except ValueError:
                return e.code, {'error': str(e)}
        except urllib.error.URLError as e:
            refused = isinstance(e.reason, ConnectionRefusedError)
            raise ArmError(f'{self.url} 에 연결할 수 없습니다 ({e.reason})', reached=not refused) from e
        except (OSError, ValueError) as e:            # 시간 초과, 깨진 응답
            raise ArmError(f'{self.url} 응답 오류 ({e})') from e

    def request(self, kind, body):
        """작업 하나를 요청한다. (HTTP 코드, 응답) 을 돌려준다."""
        return self._call('POST', f'/{kind}', body)

    def state(self):
        code, answer = self._call('GET', '/state')
        if code != 200:
            raise ArmError(f'/state 가 {code} 를 돌려줬습니다')
        return answer

    def stop(self):
        return self._call('POST', '/stop')[1]
