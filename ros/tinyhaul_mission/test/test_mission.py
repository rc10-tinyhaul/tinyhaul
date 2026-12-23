"""임무 목록: 주문 나누기, 배정, 취소, 사람이 확인한 뒤 이어가기."""

import pytest

from tinyhaul_mission.mission import Board, OrderError

ITEMS, BINS = {'hazard': 0, 'cold': 1}, ('A', 'B')


def board():
    changes = []
    made = Board(ITEMS, BINS, on_change=lambda: changes.append(1), now=lambda: 100.0)
    return made, changes


def test_order_becomes_one_mission_per_item():
    b, changes = board()
    made = b.order(2, 'cold', 'B')
    assert [m.id for m in made] == ['m-0001', 'm-0002']
    assert {(m.order, m.item, m.slot, m.to, m.state, m.truck) for m in made} == {
        ('o-0001', 'cold', 1, 'B', 'queued', None)}
    assert b.order(1, 'hazard', 'A')[0].id == 'm-0003' and b.missions[-1].order == 'o-0002'
    assert len(changes) == 2


@pytest.mark.parametrize('item, to, count', [
    ('gold', 'A', 1), ('hazard', 'C', 1), ('hazard', 'A', 0), ('hazard', 'A', 11),
    ('hazard', 'A', '2'), ('hazard', 'A', True), (None, None, None)])
def test_bad_order_is_refused_and_adds_nothing(item, to, count):
    b, changes = board()
    with pytest.raises(OrderError):
        b.order(count, item, to)
    assert b.missions == [] and changes == []


def test_order_without_item_and_bin_is_filled_by_the_loading_station():
    b, _ = board()
    mission = b.order(3)[2]
    assert (mission.id, mission.item, mission.slot, mission.to) == ('m-0003', None, None, None)
    assert (mission.order, mission.seq, mission.count) == ('o-0001', 3, 3)
    assert b.fill(mission, 'cold', 'B') == ''
    assert (mission.item, mission.slot, mission.to) == ('cold', 1, 'B')
    assert '화물 종류 gold' in b.fill(mission, 'gold', None) and mission.item == 'cold'
    assert b.fill(mission) == ''


def test_take_gives_the_oldest_waiting_mission_to_the_truck():
    b, _ = board()
    b.order(2, 'hazard', 'A')
    first = b.take('pinky1')
    assert (first.id, first.truck, first.state, first.started) == ('m-0001', 'pinky1', 'to_load', 100.0)
    assert b.of('pinky1') is first and b.of('pinky2') is None and b.waiting()
    assert b.take('pinky2').id == 'm-0002'
    assert b.take('pinky2') is None and not b.waiting()


def test_cancel_only_waiting_or_stuck_missions():
    b, _ = board()
    b.order(3, 'hazard', 'A')
    assert b.cancel('m-0003').state == 'failed'
    running = b.take('pinky1')
    with pytest.raises(OrderError, match='취소할 수 없습니다'):
        b.cancel(running.id)
    b.update(running, state='need_human', stage='loading', note='팔이 실패를 알렸습니다')
    assert b.cancel(running.id).state == 'failed' and b.of('pinky1') is None
    with pytest.raises(OrderError, match='모르는 임무'):
        b.cancel('m-9999')


def test_resume_goes_back_to_the_stage_or_past_it():
    b, _ = board()
    b.order(2, 'hazard', 'A')
    one, two = b.take('pinky1'), b.take('pinky2')
    b.update(one, state='need_human', stage='loading', note='x')
    assert b.resume(one) == 'loading' and (one.stage, one.note, one.attempts) == (None, '', 1)
    b.update(two, state='need_human', stage='loading', note='x')
    assert b.resume(two, skip=True) == 'hauling' and two.attempts == 0
    b.update(two, state='need_human', stage='unloading')
    assert b.resume(two, skip=True) == 'done' and two.finished == 100.0


def test_snapshot_keeps_every_open_mission_and_the_latest_closed_ones():
    b, _ = board()
    b.order(5, 'hazard', 'A')
    for _ in range(4):
        b.update(b.take('pinky1'), state='done')
    listed = b.snapshot(last=3)
    assert [m['id'] for m in listed] == ['m-0003', 'm-0004', 'm-0005']
    assert listed[-1]['state'] == 'queued' and listed[0]['finished'] == 100.0


def test_settle_gives_default_bins_in_turn_only_to_missions_without_a_bin():
    changes = []
    board = Board(ITEMS, BINS, on_change=lambda: changes.append(1), default_bins=('A', 'B'))
    first, second, third = board.order(3)
    chosen = board.order(1, to='B')[0]
    changes.clear()
    assert [board.settle(m) for m in (first, second, third)] == ['A', 'B', 'A']
    assert [m.to for m in (first, second, third)] == ['A', 'B', 'A'] and len(changes) == 3
    assert board.settle(first) is None and first.to == 'A'            # 이미 정해진 칸은 그대로
    assert board.settle(chosen) is None and chosen.to == 'B'          # 주문이 정한 칸도 그대로
    assert len(changes) == 3


def test_settle_without_default_bins_leaves_the_bin_empty():
    board = Board(ITEMS, BINS)
    mission = board.order(1)[0]
    assert board.settle(mission) is None and mission.to is None


def test_default_bins_must_be_known_bins():
    with pytest.raises(ValueError, match='C'):
        Board(ITEMS, BINS, default_bins=('A', 'C'))


def test_default_bins_given_as_one_name_is_one_bin():
    board = Board(ITEMS, BINS, default_bins='B')
    assert board.default_bins == ('B',)
