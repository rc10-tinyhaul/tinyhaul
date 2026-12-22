"""관제 화면의 HTTP 쪽: 정적 파일, 상태를 흘려보내는 이벤트, 명령 받기. ROS 를 쓰지 않는다.

    GET  /                  화면 (web/ 폴더의 파일)
    GET  /api/base          기지 배치 (base.yaml 을 JSON 으로)
    GET  /api/events        Server-Sent Events. 붙으면 마지막 값을 먼저 보낸다
                              state  /mission/state 의 내용 그대로
                              poses  {"pinky1": {"x", "y", "yaw", "plan": [[x, y], ...]}} (m, rad, 기지 좌표)
                              link   {"mission": true}  임무 관리자의 상태가 오고 있는지
    POST /api/command       {"cmd": "order"} 처럼 /mission/command 와 같은 꼴. 화면에서 쓰는 명령만 받는다
"""

import json
import os
import queue
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# 화면에서 보낼 수 있는 명령과 꼭 있어야 하는 항목. 그 밖의 명령(go, charge 등)은 터미널 도구로 보낸다
COMMANDS = {'order': (), 'stop': (), 'resume': (), 'cancel': ('mission',), 'ack': ('truck',)}
OPTIONAL = {'order': ('count', 'item', 'to'), 'ack': ('skip',)}
TYPES = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml'}


def check(command):
    """화면이 보낸 명령을 확인해, 임무 관리자에게 넘길 항목만 남겨 돌려준다. 받지 않는 것이면 ValueError."""
    if not isinstance(command, dict) or command.get('cmd') not in COMMANDS:
        raise ValueError('받지 않는 명령입니다')
    cmd = command['cmd']
    clean = {'cmd': cmd}
    for key in COMMANDS[cmd]:
        if not isinstance(command.get(key), str) or not command[key]:
            raise ValueError(f'{cmd} 에는 {key} 가 있어야 합니다')
        clean[key] = command[key]
    for key in OPTIONAL.get(cmd, ()):
        if command.get(key) is not None:
            clean[key] = command[key]
    return clean


class Hub:
    """마지막 값을 들고 있다가, 붙어 있는 화면 모두에게 새 값을 나눠 준다."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last = {}                            # 이벤트 이름 -> 마지막 값 (JSON 글)
        self._listeners = set()

    def publish(self, event, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        with self._lock:
            self._last[event] = text
            listeners = list(self._listeners)
        for q in listeners:
            try:
                q.put_nowait((event, text))
            except queue.Full:                     # 느린 화면은 건너뛴다. 다음 값이 곧 온다
                pass

    def listen(self):
        q = queue.Queue(maxsize=200)
        with self._lock:
            for item in self._last.items():
                q.put_nowait(item)
            self._listeners.add(q)
        return q

    def leave(self, q):
        with self._lock:
            self._listeners.discard(q)


def make_handler(hub, send, web_dir, base, beat=10.0):
    """send(명령 dict): 확인을 통과한 명령을 임무 관리자에게 보낸다. base: 기지 배치(dict)."""
    files = {name for name in os.listdir(web_dir) if os.path.splitext(name)[1] in TYPES}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *args):              # 요청마다 한 줄씩 찍지 않는다
            pass

        def _reply(self, status, body, kind='application/json; charset=utf-8'):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split('?')[0]
            if path == '/api/base':
                return self._reply(HTTPStatus.OK, base)
            if path == '/api/events':
                return self._events()
            name = 'index.html' if path == '/' else path.lstrip('/')
            if name not in files:                  # 폴더에 있는 파일 이름만 받는다 (경로를 따라가지 않는다)
                return self._reply(HTTPStatus.NOT_FOUND, {'error': '없는 주소입니다'})
            with open(os.path.join(web_dir, name), 'rb') as f:
                self._reply(HTTPStatus.OK, f.read(), TYPES[os.path.splitext(name)[1]])

        def do_POST(self):
            if self.path != '/api/command':
                return self._reply(HTTPStatus.NOT_FOUND, {'error': '없는 주소입니다'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
                command = check(json.loads(self.rfile.read(min(length, 4096)) or b'null'))
            except ValueError as error:            # JSON 이 아니어도 ValueError
                return self._reply(HTTPStatus.BAD_REQUEST, {'error': str(error)})
            send(command)
            self._reply(HTTPStatus.OK, {'sent': command})

        def _events(self):
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            q = hub.listen()
            try:
                while True:
                    try:
                        event, text = q.get(timeout=beat)
                        self.wfile.write(f'event: {event}\ndata: {text}\n\n'.encode())
                    except queue.Empty:
                        self.wfile.write(b': beat\n\n')   # 끊긴 연결을 알아채려고 가끔 한 줄 보낸다
                    self.wfile.flush()
            except OSError:                        # 화면이 닫혔다
                pass
            finally:
                hub.leave(q)

    return Handler


def serve(hub, send, web_dir, base, host='0.0.0.0', port=8080):
    """서버를 만들어 돌려준다. 부르는 쪽이 serve_forever() 를 스레드에서 돌리고 shutdown() 으로 끈다."""
    server = ThreadingHTTPServer((host, port), make_handler(hub, send, web_dir, base))
    server.daemon_threads = True
    return server
