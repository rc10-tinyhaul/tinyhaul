from omx_loading import evaluation as ev


def test_schedule_visits_every_position_each_round():
    plan = ev.schedule(2)
    assert len(plan) == 2 * len(ev.POSITIONS)
    assert [name for _, name in plan[:5]] == list(ev.POSITIONS)
    assert plan[5] == (2, 'A')


def answers(*items):
    it = iter(items)
    return lambda prompt: next(it)


def test_record_writes_rows_and_resumes(tmp_path):
    path = tmp_path / 'eval.csv'
    clock = iter(range(0, 1000, 10))
    # 첫 시도 성공, 둘째 시도 떨어뜨림, 셋째에서 멈춤
    ask = answers('', 's', '', '', 'x', '2', '기울어짐', 'q')
    assert ev.record(path, 'act100', 1, ask=ask, clock=lambda: next(clock), out=lambda *_: None) is False
    rows = ev.read_rows(path)
    assert [(r['position'], r['success'], r['failure']) for r in rows] == [('A', '1', ''), ('B', '0', '떨어뜨림')]
    assert rows[1]['note'] == '기울어짐' and float(rows[0]['seconds']) == 10.0

    # 이어서 하면 남은 세 곳만 묻는다
    ask = answers('', 's', '', '', 's', '', '', '4', '')
    assert ev.record(path, 'act100', 1, ask=ask, clock=lambda: next(clock), out=lambda *_: None) is True
    assert [r['position'] for r in ev.read_rows(path)] == list(ev.POSITIONS)


def test_summary_counts_by_policy_and_position(tmp_path):
    path = tmp_path / 'eval.csv'
    for policy, position, ok, failure in [('replay', 'A', 1, ''), ('replay', 'B', 0, '못 집음'),
                                          ('act100', 'A', 1, ''), ('act100', 'B', 1, '')]:
        ev.append_row(path, {'time': 't', 'policy': policy, 'position': position, 'round': 1,
                             'success': ok, 'failure': failure, 'seconds': '20.0', 'note': ''})
    summary = ev.summarize(ev.read_rows(path))
    assert summary['replay']['by_position']['B'] == [0, 1]
    assert (summary['replay']['ok'], summary['replay']['n']) == (1, 2)
    assert summary['replay']['failures'] == {'못 집음': 1}
    text = ev.format_summary(summary)
    assert '| act100 | 1/1 | 1/1 |' in text and '100%' in text and '못 집음 1회' in text
