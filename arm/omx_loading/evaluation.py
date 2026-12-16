"""평가 기록 도구.

시도마다 조건, 성공 여부, 걸린 시간, 실패 종류를 CSV 한 줄로 남기고,
정책과 위치별 성공률을 표로 낸다. 조건표는 omx_loading 저장소의 docs/sessions/2_sat.md 와 같다.
"""
import argparse
import csv
import sys
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

FIELDS = ['time', 'policy', 'position', 'round', 'success', 'failure', 'seconds', 'note']

# 평가 위치: 적재함 가운데를 기준 자리에서 옮기는 양 (앞뒤 mm, 좌우 mm, 돌림 도)
POSITIONS = OrderedDict([
    ('A', (0, 0, 0)),
    ('B', (60, 0, 0)),
    ('C', (0, -60, -10)),
    ('D', (-45, 45, 10)),
    ('E', (30, -30, 5)),
])

# 실패 종류 (omx_loading 저장소의 docs/trd.md EVL-3)
FAILURES = OrderedDict([
    ('1', '못 집음'),
    ('2', '떨어뜨림'),
    ('3', '적재함 밖에 놓음'),
    ('4', '멈춤'),
    ('5', '충돌'),
])


def schedule(rounds, positions=None):
    """위치를 한 번씩 도는 것을 rounds 번 반복하는 순서를 돌려준다."""
    names = list(positions or POSITIONS)
    return [(r, name) for r in range(1, rounds + 1) for name in names]


def append_row(path, row):
    path = Path(path)
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            writer.writeheader()
        writer.writerow(row)


def read_rows(path):
    with Path(path).open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def done_keys(rows, policy):
    """이미 기록한 (회차, 위치). 중간에 끊겼다가 이어서 할 때 쓴다."""
    return {(int(r['round']), r['position']) for r in rows if r['policy'] == policy}


def summarize(rows):
    """정책별로 위치마다 (성공, 시도), 전체, 평균 시간, 실패 종류별 횟수를 센다."""
    out = OrderedDict()
    for r in rows:
        s = out.setdefault(r['policy'], {'by_position': OrderedDict(), 'ok': 0, 'n': 0,
                                         'seconds': [], 'failures': OrderedDict()})
        ok = r['success'] == '1'
        cell = s['by_position'].setdefault(r['position'], [0, 0])
        cell[0] += ok
        cell[1] += 1
        s['ok'] += ok
        s['n'] += 1
        if r.get('seconds'):
            s['seconds'].append(float(r['seconds']))
        if not ok and r.get('failure'):
            s['failures'][r['failure']] = s['failures'].get(r['failure'], 0) + 1
    return out


def format_summary(summary, positions=None):
    """마크다운 표로 만든다. 보고서에 그대로 붙일 수 있다."""
    names = list(positions or POSITIONS)
    lines = ['| 정책 | ' + ' | '.join(names) + ' | 합계 | 성공률 | 평균 시간 [s] |',
             '|---|' + '---|' * (len(names) + 3)]
    for policy, s in summary.items():
        cells = []
        for name in names:
            ok, n = s['by_position'].get(name, (0, 0))
            cells.append(f'{ok}/{n}' if n else '')
        rate = f"{100 * s['ok'] / s['n']:.0f}%" if s['n'] else ''
        mean = f"{sum(s['seconds']) / len(s['seconds']):.1f}" if s['seconds'] else ''
        lines.append(f"| {policy} | " + ' | '.join(cells) + f" | {s['ok']}/{s['n']} | {rate} | {mean} |")
    fails = [(p, s['failures']) for p, s in summary.items() if s['failures']]
    if fails:
        lines += ['', '| 정책 | 실패 종류 |', '|---|---|']
        for policy, f in fails:
            lines.append(f'| {policy} | ' + ', '.join(f'{k} {v}회' for k, v in f.items()) + ' |')
    return '\n'.join(lines)


def record(path, policy, rounds, ask=input, clock=time.monotonic, out=print):
    """조건표 순서대로 묻고 한 줄씩 적는다. 이미 적은 시도는 건너뛴다."""
    path = Path(path)
    skip = done_keys(read_rows(path), policy) if path.exists() else set()
    plan = [(r, name) for r, name in schedule(rounds) if (r, name) not in skip]
    out(f'정책 {policy}: 남은 시도 {len(plan)}회 (이미 기록 {len(skip)}회). q 를 누르면 멈춥니다.')
    for i, (rnd, name) in enumerate(plan, 1):
        dx, dy, yaw = POSITIONS[name]
        out(f'\n[{i}/{len(plan)}] {rnd}회차 위치 {name}: 앞뒤 {dx:+d} mm, 좌우 {dy:+d} mm, 돌림 {yaw:+d}°')
        if ask('  트럭 모형과 화물을 놓고 Enter (실행을 시작할 때 누릅니다): ').strip() == 'q':
            return False
        start = clock()
        keys = ', '.join(f'{k} {v}' for k, v in FAILURES.items())
        while True:
            answer = ask(f'  끝나면 결과: s 성공 / {keys} : ').strip()
            if answer in ('s', 'q') or answer in FAILURES:
                break
        if answer == 'q':
            return False
        seconds = clock() - start
        note = ask('  메모 (없으면 Enter): ').strip()
        append_row(path, {
            'time': datetime.now().isoformat(timespec='seconds'), 'policy': policy,
            'position': name, 'round': rnd, 'success': int(answer == 's'),
            'failure': '' if answer == 's' else FAILURES[answer],
            'seconds': f'{seconds:.1f}', 'note': note})
    out('\n' + format_summary(summarize([r for r in read_rows(path) if r['policy'] == policy])))
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description='평가 기록 도구')
    sub = parser.add_subparsers(dest='command', required=True)
    rec = sub.add_parser('record', help='시도를 차례로 기록')
    rec.add_argument('policy', help='정책 이름 (예: act100, diffusion100, replay)')
    rec.add_argument('--out', default='results/eval.csv')
    rec.add_argument('--rounds', type=int, default=5, help='위치마다 몇 회 (기본 5)')
    summ = sub.add_parser('summary', help='성공률 표')
    summ.add_argument('--out', default='results/eval.csv')
    sub.add_parser('positions', help='평가 위치 표')
    args = parser.parse_args(argv)
    if args.command == 'record':
        record(args.out, args.policy, args.rounds)
    elif args.command == 'summary':
        print(format_summary(summarize(read_rows(args.out))))
    else:
        for name, (dx, dy, yaw) in POSITIONS.items():
            print(f'{name}: 앞뒤 {dx:+d} mm, 좌우 {dy:+d} mm, 돌림 {yaw:+d}°')
    return 0


if __name__ == '__main__':
    sys.exit(main())
