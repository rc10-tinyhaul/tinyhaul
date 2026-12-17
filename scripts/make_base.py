#!/usr/bin/env python3
"""
기지 만들기: 배치 설정(ros/loading_sim/config/base.yaml) 하나에서 도면, 바닥 그림, Gazebo 월드,
Nav2 지도를 함께 만든다. 이 넷은 손으로 고치지 않는다.

  python3 scripts/make_base.py          # 아래 파일을 다시 쓴다 (PyYAML 만 필요)
    docs/base-plan.svg                          치수 도면
    ros/loading_bringup/maps/base.svg           바닥 그림 (1 mm = 1 단위). 인쇄 원본, 조종판 배경
    ros/loading_sim/worlds/base.sdf             Gazebo 월드
    ros/loading_bringup/maps/nav/base.yaml, base.pgm   Nav2 지도 (가상 전용. 실물은 SLAM 으로 만든다)
  python3 scripts/make_base.py --check  # 치수 검사를 하고, 위 파일이 설정과 맞는지 본다

- 라이다에 보이는 것은 테두리 벽과 건물뿐이다. 지도에는 이 둘만 들어간다.
- 도로, 칸, 건널목, 대기선은 바닥 그림(visual)이다. 정지턱과 가이드도 지금은 그림만 있다.
- 지도 좌표 = 월드 좌표 = 설정의 좌표 (원점은 판의 남서쪽 모서리, m).
- 치수 검사: 판 안에 있는지, 차고 칸과 도크가 트럭보다 긴지, 두 트럭(꺾이는 것, 고정한 것)이
  모퉁이를 도는지, 팔이 적재함에 닿는지, 트럭 치수가 시뮬레이션 모델과 같은지.
"""
import argparse
import math
from pathlib import Path
import re
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / 'ros/loading_sim'
BASE_YAML = SIM / 'config/base.yaml'
OUT_PLAN = ROOT / 'docs/base-plan.svg'
OUT_FLOOR = ROOT / 'ros/loading_bringup/maps/base.svg'
OUT_WORLD = SIM / 'worlds/base.sdf'
OUT_MAP = ROOT / 'ros/loading_bringup/maps/nav/base'

Z = 0.0005             # 바닥 그림 한 겹의 높이 [m] (겹침 깜빡임 방지)
# 가상 시연의 부품 5개: 공급 상자 가운데에서의 자리 [mm] (omx_demo/armio.py 의 PART_HOME 과 같다)
PART_OFFSETS = [(50, -75), (-50, -75), (0, 0), (50, 65), (-50, 75)]

C = {   # 색 (svg, 월드 공통)
    'board': '#dcdcd8', 'asphalt': '#9e9e9e', 'wall': '#8c8073', 'building': '#b9a48c',
    'lane': '#f4f4f0', 'zone': '#e07b1a', 'bay': '#2f9e44', 'wait': '#1c40f2',
    'tape': '#111111', 'bin': '#d92b2b', 'arm': '#2b2b2b', 'ink': '#222222', 'dim': '#555555',
    'truck': '#1b6ec2',
}


def rgb(name):
    h = C[name].lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


# ---------------------------------------------------------------- 도형

def road_rects(base):
    """도로마다 (x0, x1, y0, y1). 모퉁이까지 덮도록 양 끝을 반 폭씩 늘린다."""
    h = base['road_width'] / 2
    out = {}
    for name, r in base['roads'].items():
        if isinstance(r['x'], list):
            out[name] = (r['x'][0] - h, r['x'][1] + h, r['y'] - h, r['y'] + h)
        else:
            out[name] = (r['x'] - h, r['x'] + h, r['y'][0] - h, r['y'][1] + h)
    return out


def box(d):
    return (d['x'][0], d['x'][1], d['y'][0], d['y'][1])


def line_box(d, width=20):
    """x 또는 y 하나가 숫자인 선을 폭이 있는 상자로."""
    if isinstance(d['x'], list):
        return (d['x'][0], d['x'][1], d['y'] - width / 2, d['y'] + width / 2)
    return (d['x'] - width / 2, d['x'] + width / 2, d['y'][0], d['y'][1])


def walls(base):
    w, h, t = base['board']['width'], base['board']['height'], base['wall']['thickness']
    return {'wall_west': (0, t, 0, h), 'wall_east': (w - t, w, 0, h),
            'wall_south': (t, w - t, 0, t), 'wall_north': (t, w - t, h - t, h)}


def crosswalk_boxes(base):
    roads = road_rects(base)
    out = []
    for i, c in enumerate(base['crosswalks']):
        _, _, y0, y1 = roads[c['road']]
        out.append((f'crosswalk_{c["road"]}', c['x'] - c['width'] / 2, c['x'] + c['width'] / 2, y0, y1))
    return out


def body_rects(truck, x, y, yaw_deg, hitch_angle=0.0):
    """트럭을 이루는 사각형들: 각각 네 꼭짓점 [(x, y)]. 방향은 도."""
    th = math.radians(yaw_deg)

    def rect(ox, oy, a, x0, x1, hw):
        ca, sa = math.cos(a), math.sin(a)
        return [(ox + px * ca - py * sa, oy + px * sa + py * ca)
                for px, py in ((x0, -hw), (x1, -hw), (x1, hw), (x0, hw))]

    p, t = truck['pinky'], truck['trailer']
    out = [rect(x, y, th, p['rear'], p['front'], p['width'] / 2)]
    if truck['kind'] == 'fixed':
        out.append(rect(x, y, th, t['rear'], t['front'], t['width'] / 2))
    else:
        hx, hy = x + truck['hitch'] * math.cos(th), y + truck['hitch'] * math.sin(th)
        out.append(rect(hx, hy, th + hitch_angle, t['rear'], t['front'], t['width'] / 2))
    return out


def truck_rear(truck):
    """바퀴 축에서 트럭 뒤끝까지 (음수)."""
    t = truck['trailer']
    return t['rear'] + (truck['hitch'] if truck['kind'] == 'articulated' else 0)


def truck_length(truck):
    return truck['pinky']['front'] - truck_rear(truck)


def bed_centre(base, place):
    x, y, yaw = base['places'][place]
    b = base['truck']['bed_centre']
    return (x + b * math.cos(math.radians(yaw)), y + b * math.sin(math.radians(yaw)))


# ---------------------------------------------------------------- 치수 검사

def corner_clearance(truck, road_width):
    """폭 road_width 인 도로의 직각 모퉁이를 돌 때 가장자리까지 남는 가장 작은 여유 [mm] 와
    그때의 회전 반경. 바퀴 축이 도로 중심선을 따라가다 반경 R 의 원호로 돈다 (R = 0 은 제자리 회전).
    R 을 바꿔 가며 여유가 가장 큰 것을 고른다. 꺾이는 트레일러는 연결 고리를 따라 끌려온다."""
    h = road_width / 2

    def edge_points(poly, step=10.0):
        pts = []
        for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
            n = max(1, int(math.hypot(bx - ax, by - ay) / step))
            pts += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n)]
        return pts

    def depth(x, y):
        # 들어오는 길: y = 0 을 따라 +x 로. 나가는 길: x = 0 을 따라 +y 로.
        return max(min(h - abs(y), h - x), min(h - abs(x), y + h))

    def run(radius, ds=2.0, lead=600.0):
        poses, x = [], -lead
        while x < -radius:
            poses.append((x, 0.0, 0.0))
            x += ds
        n = 90 if radius == 0 else max(1, int(radius * math.pi / 2 / ds))
        for i in range(n + 1):
            a = math.pi / 2 * i / n
            poses.append((-radius + radius * math.sin(a), radius - radius * math.cos(a), a))
        y = radius
        while y < lead:
            poses.append((0.0, y, math.pi / 2))
            y += ds
        worst, axle = math.inf, None
        for x, y, th in poses:
            angle = 0.0
            if truck['kind'] == 'articulated':
                hx, hy = x + truck['hitch'] * math.cos(th), y + truck['hitch'] * math.sin(th)
                la = -truck['trailer']['axle']
                if axle is None:
                    axle = (hx - la, hy)
                phi = math.atan2(hy - axle[1], hx - axle[0])
                axle = (hx - la * math.cos(phi), hy - la * math.sin(phi))
                angle = phi - th
            for poly in body_rects(truck, x, y, math.degrees(th), angle):
                worst = min(worst, min(depth(px, py) for px, py in edge_points(poly)))
        return worst

    return max((run(r), r) for r in range(0, int(h) + 1, 10))


def model_values():
    """시뮬레이션 모델의 트럭 치수 [mm]: launch/robots.py 와 models/trailer.sdf 에서 읽는다."""
    robots = (SIM / 'launch/robots.py').read_text()
    hitch = float(re.search(r'^HITCH_X = (-?[\d.]+)', robots, re.M).group(1)) * 1000
    bed = float(re.search(r'^TRAILER_BED_X = (-?[\d.]+)', robots, re.M).group(1)) * 1000
    sdf = (SIM / 'models/trailer.sdf').read_text()
    size = re.search(r'<collision name="body[^"]*">.*?<size>([\d.]+) ([\d.]+) ', sdf, re.S)
    if size is None:                     # 이름이 바뀌었으면 가장 큰 상자를 몸체로 본다
        size = max(re.finditer(r'<size>([\d.]+) ([\d.]+) [\d.]+</size>', sdf),
                   key=lambda m: float(m.group(1)) * float(m.group(2)))
    length, width = float(size.group(1)) * 1000, float(size.group(2)) * 1000
    return {'hitch': hitch, 'bed_centre': hitch + bed, 'trailer_length': length,
            'trailer_width': width, 'trailer_rear': bed - length / 2}


def check(base):
    """문제 목록(문자열)과 계산한 값들을 돌려준다."""
    errors, info = [], {}
    w, h, t = base['board']['width'], base['board']['height'], base['wall']['thickness']
    roads = road_rects(base)
    truck, fixed, checks = base['truck'], base['truck_fixed'], base['checks']

    def inside(name, b):
        if not (t <= b[0] < b[1] <= w - t and t <= b[2] < b[3] <= h - t):
            errors.append(f'{name}: 판의 벽 안쪽을 벗어남 {b}')

    def overlap(a, b):
        return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]

    for name, b in roads.items():
        inside(f'도로 {name}', b)
    for b in base['buildings']:
        inside(f'건물 {b["name"]}', box(b))
        for name, r in roads.items():
            if overlap(box(b), r):
                errors.append(f'건물 {b["name"]} 이 도로 {name} 와 겹침')
    inside('차고 앞마당', box(base['garage']['apron']))
    stations = base['stations']
    inside('도크', box(stations['unload']['pocket']))
    for name, s in stations.items():
        half = s['arm_plate'] / 2
        ax, ay = s['arm'][:2]
        inside(f'{name} 팔 밑판', (ax - half, ax + half, ay - half, ay + half))
    bx, by = stations['load']['supply_bin']['centre']
    sx, sy = stations['load']['supply_bin']['size']
    inside('공급 상자', (bx - sx / 2, bx + sx / 2, by - sy / 2, by + sy / 2))
    for name, b in stations['unload']['bins'].items():
        inside(f'창고 칸 {name}', box(b))

    # 트럭 치수가 모델과 같은가
    model = model_values()
    mine = {'hitch': truck['hitch'], 'bed_centre': truck['bed_centre'],
            'trailer_length': truck['trailer']['front'] - truck['trailer']['rear'],
            'trailer_width': truck['trailer']['width'], 'trailer_rear': truck['trailer']['rear']}
    for key, value in model.items():
        if abs(mine[key] - value) > 0.5:
            errors.append(f'truck.{key}: 설정 {mine[key]:g} 와 시뮬레이션 모델 {value:g} 가 다름')

    # 차고 칸과 도크가 트럭보다 긴가
    length = info['truck_length'] = truck_length(truck)
    info['truck_fixed_length'] = truck_length(fixed)
    need = length + 2 * checks['bay_margin']
    for name, b in base['garage']['bays'].items():
        if b['x'][1] - b['x'][0] < need:
            errors.append(f'차고 {name}: 길이 {b["x"][1] - b["x"][0]} < 트럭 {length:g} + 여유')
        if b['y'][1] - b['y'][0] < truck['pinky']['width'] + 2 * checks['bay_margin']:
            errors.append(f'차고 {name}: 폭이 좁음')
        px, py, _ = base['places'][f'garage_{name}']
        if not (b['x'][0] <= px - truck['pinky']['front'] and px - truck_rear(truck) <= b['x'][1]
                and b['y'][0] < py < b['y'][1]):
            errors.append(f'차고 {name}: 자리 garage_{name} 에 선 트럭이 칸을 벗어남')
    dx, dy, _ = base['places']['dock']
    pocket = stations['unload']['pocket']
    tail = dx - truck_rear(truck)                      # 도크에서는 서쪽을 보므로 뒤끝이 동쪽
    if tail > pocket['x'][1]:
        errors.append(f'도크: 트레일러 뒤끝 x {tail:g} 가 도크 끝 {pocket["x"][1]} 를 넘음')
    if not pocket['y'][0] + truck['trailer']['width'] / 2 < dy < pocket['y'][1] - truck['trailer']['width'] / 2:
        errors.append('도크: 트레일러가 도크 폭을 벗어남')

    # 모퉁이
    for name, tr in (('꺾이는 트레일러', truck), ('고정 트레일러', fixed)):
        clearance, radius = corner_clearance(tr, base['road_width'])
        info[f'모퉁이 여유 ({name})'] = f'{clearance:.0f} mm (회전 반경 {radius} mm)'
        if clearance < checks['corner_clearance']:
            errors.append(f'모퉁이: {name} 의 여유 {clearance:.0f} mm < {checks["corner_clearance"]} mm')

    # 팔이 닿는가
    for station, place, target in (('load', 'load', 'bed'), ('unload', 'dock', 'bed'),
                                   ('charge', 'charge', 'axle')):
        ax, ay = stations[station]['arm'][:2]
        tx, ty = bed_centre(base, place) if target == 'bed' else base['places'][place][:2]
        d = math.hypot(ax - tx, ay - ty)
        info[f'팔 거리 ({station})'] = f'{d:.0f} mm'
        if d > checks['arm_reach']:
            errors.append(f'{station}: 팔 밑동에서 {d:.0f} mm, 한계 {checks["arm_reach"]} mm')

    # 팔 뒤에 팔꿈치가 접힐 자리가 있는가 (접은 자세에서 팔꿈치가 밑동 뒤로 나온다)
    for station in ('load', 'unload', 'charge'):
        ax, ay, yaw = stations[station]['arm']
        bx, by = -math.cos(math.radians(yaw)), -math.sin(math.radians(yaw))
        gaps = [g for g, along in ((ax - t, -bx), (w - t - ax, bx), (ay - t, -by), (h - t - ay, by))
                if along > 0.5]
        info[f'팔 뒤 여유 ({station})'] = f'{gaps[0]:.0f} mm'
        if gaps[0] < checks['arm_back']:
            errors.append(f'{station}: 팔 뒤로 벽까지 {gaps[0]:.0f} mm, 필요 {checks["arm_back"]} mm')
    return errors, info


# ---------------------------------------------------------------- Gazebo 월드

def visual(name, b, color, layer, height=0.001):
    x0, x1, y0, y1 = (v / 1000 for v in b)
    r, g, bl = rgb(color)
    return (f'        <visual name="{name}"><pose>{(x0 + x1) / 2:.4f} {(y0 + y1) / 2:.4f} '
            f'{layer * Z + height / 2:.4f} 0 0 0</pose>'
            f'<geometry><box><size>{x1 - x0:.4f} {y1 - y0:.4f} {height}</size></box></geometry>'
            f'<material><ambient>{r:.2f} {g:.2f} {bl:.2f} 1</ambient>'
            f'<diffuse>{r:.2f} {g:.2f} {bl:.2f} 1</diffuse></material></visual>')


def outline(name, b, color, layer, tape=20):
    x0, x1, y0, y1 = b
    sides = [(x0, x1, y0, y0 + tape), (x0, x1, y1 - tape, y1),
             (x0, x0 + tape, y0, y1), (x1 - tape, x1, y0, y1)]
    return [visual(f'{name}_{i}', s, color, layer) for i, s in enumerate(sides)]


def solid(name, b, height_mm, color):
    x0, x1, y0, y1 = (v / 1000 for v in b)
    hz = height_mm / 1000
    r, g, bl = rgb(color)
    geometry = f'<geometry><box><size>{x1 - x0:.4f} {y1 - y0:.4f} {hz}</size></box></geometry>'
    return f"""    <model name="{name}">
      <static>true</static>
      <pose>{(x0 + x1) / 2:.4f} {(y0 + y1) / 2:.4f} {hz / 2:.4f} 0 0 0</pose>
      <link name="link">
        <collision name="collision">{geometry}</collision>
        <visual name="visual">{geometry}
          <material><ambient>{r:.2f} {g:.2f} {bl:.2f} 1</ambient><diffuse>{r:.2f} {g:.2f} {bl:.2f} 1</diffuse></material>
        </visual>
      </link>
    </model>"""


def supply_bin_model(cx, cy):
    """가상 시연의 공급 상자: 빨강, 바깥 220 x 170 을 90 도 돌려 놓음, 벽 6 mm (부품보다 낮게)."""
    red = '<material><ambient>0.85 0.1 0.1 1</ambient><diffuse>0.85 0.1 0.1 1</diffuse></material>'
    parts = [('floor', '0 0 0.0025', '0.22 0.17 0.005'),
             ('wall_px', '0.1075 0 0.008', '0.005 0.17 0.006'), ('wall_nx', '-0.1075 0 0.008', '0.005 0.17 0.006'),
             ('wall_py', '0 0.0825 0.008', '0.21 0.005 0.006'), ('wall_ny', '0 -0.0825 0.008', '0.21 0.005 0.006')]
    body = '\n'.join(
        f'        <collision name="{n}"><pose>{p} 0 0 0</pose><geometry><box><size>{s}</size></box></geometry></collision>\n'
        f'        <visual name="{n}_vis"><pose>{p} 0 0 0</pose><geometry><box><size>{s}</size></box></geometry>{red}</visual>'
        for n, p, s in parts)
    return f"""    <model name="supply_bin">
      <static>true</static>
      <pose>{cx / 1000:.4f} {cy / 1000:.4f} 0 0 0 1.5708</pose>
      <link name="link">
{body}
      </link>
    </model>"""


def make_world(base):
    w, h = base['board']['width'], base['board']['height']
    stations = base['stations']
    vis = [visual('board', (0, w, 0, h), 'board', 0)]
    vis += [visual(f'road_{n}', b, 'asphalt', 1) for n, b in road_rects(base).items()]
    vis.append(visual('garage_apron', box(base['garage']['apron']), 'asphalt', 1))
    vis.append(visual('dock_pocket', box(stations['unload']['pocket']), 'asphalt', 1))
    for name, x0, x1, y0, y1 in crosswalk_boxes(base):
        n = int((y1 - y0 - 30) // 60)
        vis += [visual(f'{name}_{i}', (x0, x1, y0 + 30 + 60 * i, y0 + 60 + 60 * i), 'lane', 2)
                for i in range(n)]
    for line in base['wait_lines']:
        vis.append(visual(f'wait_{line["name"]}', line_box(line), 'wait', 2))
    for name, b in base['garage']['bays'].items():
        vis += outline(f'bay_{name}', box(b), 'bay', 2)
    for name in ('load', 'charge'):
        vis += outline(f'zone_{name}', box(stations[name]['zone']), 'zone', 2)
    vis += outline('zone_unload', box(stations['unload']['pocket']), 'zone', 2)
    for name, s in stations.items():
        vis.append(visual(f'bump_{name}', line_box(s['stop_bump']), 'tape', 3, 0.004))
    for i, g in enumerate(stations['unload']['guides']):
        vis.append(visual(f'guide_{i}', line_box(g, 10), 'tape', 3, 0.004))
    for name, b in stations['unload']['bins'].items():
        vis += outline(f'bin_{name}', box(b), 'tape', 2, 8)

    solids = [solid(n, b, base['wall']['height'], 'wall') for n, b in walls(base).items()]
    solids += [solid(f'building_{b["name"]}', box(b), base['building_height'], 'building')
               for b in base['buildings']]
    bx, by = stations['load']['supply_bin']['centre']
    parts = '\n'.join(
        f'    <include><uri>model://part_green</uri><name>part_{i:02d}</name>'
        f'<pose>{(bx + dx) / 1000:.4f} {(by + dy) / 1000:.4f} 0.011 0 0 0</pose></include>'
        for i, (dx, dy) in enumerate(PART_OFFSETS, 1))
    # 처음 시점: 판 한가운데 위에서 똑바로 내려다보고 북쪽이 화면 위 (docs/base-visual.html 과 같은 방향).
    # 높이는 기본 창 크기에서 판 전체가 들어오는 값 [이 PC 에서 눈으로 확인]
    camera = f'{w / 2000:.3f} {h / 2000:.3f} {0.64 * w / 1000:.2f} 0 1.5708 1.5708'
    gui = Path(__file__).with_name('make_base_gui.xml').read_text(encoding='utf-8')
    gui = re.sub(r'<!--.*?-->\n?', '', gui, flags=re.S).replace('@CAMERA_POSE@', camera)
    gui = '\n'.join('      ' + line if line else '' for line in gui.strip().split('\n'))
    nl = '\n'
    return f"""<?xml version="1.0" ?>
<!--
  scripts/make_base.py 가 config/base.yaml 로 만든 파일. 손으로 고치지 않는다.
  기지 {w} x {h} mm. 원점 = 판의 남서쪽 모서리, +x 동쪽, +y 북쪽.
  벽과 건물만 충돌이 있다 (라이다에 보임). 도로와 칸은 그림이다. 로봇은 launch 가 놓는다.
-->
<sdf version="1.10">
  <world name="loading_station">
    <physics name="1ms" type="ignored">
      <max_step_size>0.001</max_step_size>
      <real_time_factor>1.0</real_time_factor>
    </physics>

    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-contact-system" name="gz::sim::systems::Contact"/>
    <plugin filename="gz-sim-imu-system" name="gz::sim::systems::Imu"/>
    <plugin filename="gz-sim-sensors-system" name="gz::sim::systems::Sensors">
      <render_engine>ogre2</render_engine>
    </plugin>

    <gui fullscreen="0">
{gui}
    </gui>

    <scene>
      <ambient>0.5 0.5 0.5 1</ambient>
      <background>0.75 0.75 0.78 1</background>
      <shadows>true</shadows>
    </scene>

    <light name="sun" type="directional">
      <pose>0 0 5 0 0 0</pose>
      <cast_shadows>true</cast_shadows>
      <diffuse>0.9 0.9 0.9 1</diffuse>
      <specular>0.2 0.2 0.2 1</specular>
      <direction>-0.4 0.2 -0.9</direction>
    </light>

    <model name="ground_plane">
      <static>true</static>
      <link name="link">
        <collision name="collision">
          <geometry><plane><normal>0 0 1</normal><size>20 20</size></plane></geometry>
        </collision>
        <visual name="visual_vis">
          <geometry><plane><normal>0 0 1</normal><size>20 20</size></plane></geometry>
          <material>
            <ambient>0.8 0.8 0.8 1</ambient><diffuse>0.8 0.8 0.8 1</diffuse>
          </material>
        </visual>
      </link>
    </model>

    <!-- 바닥 그림: 도로, 차고, 정차 구역, 건널목, 대기선, 정지턱. 충돌 없음 -->
    <model name="base_floor">
      <static>true</static>
      <link name="link">
{nl.join(vis)}
      </link>
    </model>

    <!-- 테두리 벽과 건물: 라이다가 보는 것. Nav2 지도(loading_bringup/maps/nav/base.pgm)와 같다 -->
{nl.join(solids)}

    <!-- 원점의 좌표축, 그림만: x 빨강, y 초록, z 파랑, 0.2 m -->
    <model name="world_axes">
      <static>true</static>
      <link name="link">
        <visual name="x"><pose>0.10 0 0.003 0 0 0</pose><geometry><box><size>0.20 0.008 0.006</size></box></geometry>
          <material><ambient>1 0 0 1</ambient><diffuse>1 0 0 1</diffuse><emissive>1 0 0 1</emissive></material></visual>
        <visual name="y"><pose>0 0.10 0.003 0 0 0</pose><geometry><box><size>0.008 0.20 0.006</size></box></geometry>
          <material><ambient>0 0.8 0 1</ambient><diffuse>0 0.8 0 1</diffuse><emissive>0 0.8 0 1</emissive></material></visual>
        <visual name="z"><pose>0 0 0.10 0 0 0</pose><geometry><box><size>0.008 0.008 0.20</size></box></geometry>
          <material><ambient>0 0 1 1</ambient><diffuse>0 0 1 1</diffuse><emissive>0 0 1 1</emissive></material></visual>
      </link>
    </model>

    <!-- 적재소의 공급 상자와 부품 5개 (가상 시연. 자리는 omx_demo/armio.py 의 PART_HOME) -->
{supply_bin_model(bx, by)}
{parts}
  </world>
</sdf>
"""


# ---------------------------------------------------------------- Nav2 지도

def make_map(base):
    """(yaml 텍스트, pgm 바이트). 벽과 건물 = 검정, 판 안 = 흰색, 판 밖 = 모름."""
    w, h, res = base['board']['width'], base['board']['height'], base['map']['resolution']
    pad = 2 * res
    cols, rows = int((w + 2 * pad) / res), int((h + 2 * pad) / res)
    obstacles = list(walls(base).values()) + [box(b) for b in base['buildings']]
    pixels = bytearray()
    for row in range(rows):                       # PGM 첫 줄 = 지도 맨 위 (y 가 가장 큼)
        cy = -pad + (rows - row - 0.5) * res
        for col in range(cols):
            cx = -pad + (col + 0.5) * res
            if any(a <= cx <= b and c <= cy <= d for a, b, c, d in obstacles):
                pixels.append(0)
            elif 0 <= cx <= w and 0 <= cy <= h:
                pixels.append(254)
            else:
                pixels.append(205)
    pgm = f'P5\n{cols} {rows}\n255\n'.encode() + bytes(pixels)
    meta = ('# scripts/make_base.py 가 loading_sim/config/base.yaml 로 만든 가상 기지의 지도.\n'
            '# 월드 loading_sim/worlds/base.sdf 와 같은 좌표 (원점 = 판의 남서쪽 모서리).\n'
            '# 실물 기지의 지도는 SLAM 으로 만든다.\n'
            f'image: base.pgm\nmode: trinary\nresolution: {res / 1000:g}\n'
            f'origin: [{-pad / 1000:.3f}, {-pad / 1000:.3f}, 0]\nnegate: 0\noccupied_thresh: 0.65\n'
            'free_thresh: 0.196\n')
    return meta, pgm


# ---------------------------------------------------------------- 그림 (SVG)

class Svg:
    """설정의 좌표(mm, y 가 위)로 그리는 SVG. 그림에서는 y 를 뒤집는다."""

    def __init__(self, base, margin=(0, 0, 0, 0)):
        self.w, self.h = base['board']['width'], base['board']['height']
        self.left, self.right, self.bottom, self.top = margin
        self.items = []

    def y(self, y):
        return self.top + self.h - y

    def x(self, x):
        return self.left + x

    def rect(self, b, fill='none', stroke='none', sw=0, dash=None, opacity=None):
        x0, x1, y0, y1 = b
        extra = (f' stroke-dasharray="{dash}"' if dash else '') + (f' opacity="{opacity}"' if opacity else '')
        self.items.append(f'<rect x="{self.x(x0):g}" y="{self.y(y1):g}" width="{x1 - x0:g}" height="{y1 - y0:g}" '
                          f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def line(self, x0, y0, x1, y1, stroke, sw, dash=None):
        extra = f' stroke-dasharray="{dash}"' if dash else ''
        self.items.append(f'<line x1="{self.x(x0):g}" y1="{self.y(y0):g}" x2="{self.x(x1):g}" y2="{self.y(y1):g}" '
                          f'stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def poly(self, pts, fill='none', stroke='none', sw=0, opacity=None):
        extra = f' opacity="{opacity}"' if opacity else ''
        p = ' '.join(f'{self.x(x):.1f},{self.y(y):.1f}' for x, y in pts)
        self.items.append(f'<polygon points="{p}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>')

    def circle(self, x, y, r, fill):
        self.items.append(f'<circle cx="{self.x(x):g}" cy="{self.y(y):g}" r="{r}" fill="{fill}"/>')

    def text(self, x, y, s, size=30, fill=None, anchor='middle', weight=400, rotate=0):
        fill = fill or C['ink']
        tx, ty = self.x(x), self.y(y)
        rot = f' transform="rotate({rotate} {tx:g} {ty:g})"' if rotate else ''
        self.items.append(f'<text x="{tx:g}" y="{ty:g}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
                          f'font-weight="{weight}" dominant-baseline="middle"{rot}>{s}</text>')

    def render(self, title):
        width, height = self.left + self.w + self.right, self.top + self.h + self.bottom
        body = '\n'.join('  ' + i for i in self.items)
        return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<!-- scripts/make_base.py 가 loading_sim/config/base.yaml 로 만든 그림. 손으로 고치지 않는다. -->\n'
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
                f'width="{width:g}mm" height="{height:g}mm" '
                f'font-family="\'Noto Sans KR\', \'Malgun Gothic\', \'Apple SD Gothic Neo\', sans-serif">\n'
                f'  <title>{title}</title>\n{body}\n</svg>\n')


def arrow(svg, x, y, yaw_deg, color, size=34):
    a = math.radians(yaw_deg)

    def p(dx, dy):
        return (x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a))
    svg.poly([p(size, 0), p(-size * 0.6, size * 0.7), p(-size * 0.2, 0), p(-size * 0.6, -size * 0.7)], fill=color)


def draw_floor(svg, base, labels=True):
    """바닥에 인쇄되는 것: 도로, 차고, 정차 구역, 건널목, 대기선. 벽과 건물은 놓을 자리를 표시한다."""
    w, h = base['board']['width'], base['board']['height']
    roads, stations = road_rects(base), base['stations']
    svg.rect((0, w, 0, h), fill=C['board'])
    for b in roads.values():
        svg.rect(b, fill=C['asphalt'])
    svg.rect(box(base['garage']['apron']), fill=C['asphalt'])
    svg.rect(box(stations['unload']['pocket']), fill=C['asphalt'])
    r = base['roads']
    for x, y, yaw in ((r['west']['x'], (r['south']['y'] + r['mid']['y']) / 2, -90),
                      (r['east']['x'], r['mid']['y'] + 130, 90),
                      (700, r['south']['y'], 0), (1500, r['south']['y'], 0),
                      (800, r['mid']['y'], 0), (1460, r['mid']['y'], 0),
                      (1100, r['north']['y'], 180), (1400, r['north']['y'], 180)):
        arrow(svg, x, y, yaw, C['lane'])
    for name, x0, x1, y0, y1 in crosswalk_boxes(base):
        for i in range(int((y1 - y0 - 30) // 60)):
            svg.rect((x0, x1, y0 + 30 + 60 * i, y0 + 60 + 60 * i), fill=C['lane'])
    for line in base['wait_lines']:
        svg.rect(line_box(line), fill=C['wait'])
    for name, b in base['garage']['bays'].items():
        svg.rect(box(b), stroke=C['bay'], sw=12)
    for name in ('load', 'charge'):
        svg.rect(box(stations[name]['zone']), stroke=C['zone'], sw=10, dash='40 24')
    svg.rect(box(stations['unload']['pocket']), stroke=C['zone'], sw=10, dash='40 24')
    for s in stations.values():
        svg.rect(line_box(s['stop_bump'], 14), fill=C['tape'])
    for g in stations['unload']['guides']:
        svg.rect(line_box(g, 10), fill=C['tape'])
    for b in base['buildings']:
        svg.rect(box(b), fill=C['building'], stroke=C['wall'], sw=6)
    for b in walls(base).values():
        svg.rect(b, fill=C['wall'])
    if not labels:
        return
    svg.text(900, r['north']['y'] - 110, '북쪽 도로', 32, C['lane'], weight=600)
    svg.text(1020, r['mid']['y'] + 110, '가운데 도로', 32, C['lane'], weight=600)
    svg.text(1020, r['south']['y'] - 110, '남쪽 도로', 32, C['lane'], weight=600)
    for name, b in base['garage']['bays'].items():
        svg.text((b['x'][0] + b['x'][1]) / 2, b['y'][1] - 36, f'차고 {name.upper()}', 30, C['lane'], weight=600)
    z = stations['charge']['zone']
    svg.text(z['x'][1] - 20, z['y'][1] - 34, '충전 자리', 28, C['lane'], anchor='end', weight=600)
    p = stations['unload']['pocket']
    svg.text(p['x'][0] + 60, p['y'][0] - 36, '도크', 28, weight=600)
    z = stations['load']['zone']
    svg.text(z['x'][1] + 34, (z['y'][0] + z['y'][1]) / 2, '적재소', 28, C['lane'], weight=600, rotate=90)


def draw_stations(svg, base):
    """판 위에 놓는 것: 팔, 공급 상자, 트레이, 창고 칸."""
    # 이름표를 놓는 쪽: 팔 밑판에서 (dx, dy) 방향으로 한 칸 옆
    for name, label, (dx, dy) in (('load', 'OMX 1', (-1, 0)), ('unload', 'OMX 2', (0, 1)),
                                  ('charge', 'OMX 3', (1, 0))):
        s = base['stations'][name]
        x, y, yaw = s['arm']
        half = s['arm_plate'] / 2
        svg.rect((x - half, x + half, y - half, y + half), fill='#ffffff', stroke=C['arm'], sw=5)
        svg.circle(x, y, 18, C['arm'])
        a = math.radians(yaw)
        svg.line(x, y, x + 48 * math.cos(a), y + 48 * math.sin(a), C['arm'], 8)
        top = max([y + half] + [b['y'][1] for b in s.get('bins', {}).values()])
        svg.text(x + dx * (half + 16), y if dx else top + 30, label, 26,
                 anchor={-1: 'end', 0: 'middle', 1: 'start'}[dx], weight=700)
    load, unload = base['stations']['load'], base['stations']['unload']
    cx, cy = load['supply_bin']['centre']
    sx, sy = load['supply_bin']['size']
    svg.rect((cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2), fill='#f6dada', stroke=C['bin'], sw=6)
    svg.text(cx, cy, '종류별 칸', 22, rotate=-90)
    svg.rect(box(load['inlet_tray']), fill='#ffffff', stroke=C['dim'], sw=5)
    svg.text(sum(load['inlet_tray']['x']) / 2, sum(load['inlet_tray']['y']) / 2, '입고', 22)
    for name, b in unload['bins'].items():
        svg.rect(box(b), fill='#ffffff', stroke=C['dim'], sw=5)
        svg.text(sum(b['x']) / 2, sum(b['y']) / 2, f'{name} 창고', 22)


def make_floor_svg(base):
    svg = Svg(base)
    draw_floor(svg, base)
    return svg.render('tinyhaul 기지 바닥 그림')


def chain(svg, values, at, horizontal, labels):
    """치수 사슬: values 의 이웃한 값 사이 길이를 적는다. at = 판에서 떨어진 자리."""
    for a, b in zip(values, values[1:]):
        mid, text = (a + b) / 2, f'{b - a:g}'
        if horizontal:
            svg.line(a, at, b, at, C['dim'], 3)
            svg.text(mid, at - 24, text, 22 if b - a >= 60 else 17, C['dim'])
        else:
            svg.line(at, a, at, b, C['dim'], 3)
            svg.text(at - 24, mid, text, 22 if b - a >= 60 else 17, C['dim'], rotate=-90)
    for v in values:
        if horizontal:
            svg.line(v, at - 12, v, at + 12, C['dim'], 3)
            svg.line(v, at + 12, v, 0, C['dim'], 1, '6 8')
        else:
            svg.line(at - 12, v, at + 12, v, C['dim'], 3)
            svg.line(at + 12, v, 0, v, C['dim'], 1, '6 8')
    name, pos = labels
    if horizontal:
        svg.text(values[0] - 20, at, name, 22, C['dim'], anchor='end')
    else:
        svg.text(at, values[-1] + 30, name, 22, C['dim'])


def make_plan_svg(base, info):
    w, h, t = base['board']['width'], base['board']['height'], base['wall']['thickness']
    svg = Svg(base, margin=(330, 60, 520, 150))
    draw_floor(svg, base)
    draw_stations(svg, base)
    truck = base['truck']
    for place in ('garage_a', 'garage_b', 'load', 'dock', 'charge'):
        x, y, yaw = base['places'][place]
        a = math.radians(yaw)
        svg.line(x + truck['pinky']['rear'] * math.cos(a), y + truck['pinky']['rear'] * math.sin(a),
                 x + (truck['hitch'] + truck['trailer']['front']) * math.cos(a),
                 y + (truck['hitch'] + truck['trailer']['front']) * math.sin(a), C['tape'], 8)
        for poly in body_rects(truck, x, y, yaw):
            svg.poly(poly, fill=C['truck'], stroke='#ffffff', sw=3, opacity=0.85)
        svg.circle(x, y, 9, '#ffffff')
    for name, (x, y, yaw) in base['places'].items():
        if name.startswith('wait') or name.endswith('_road') or name == 'dock_pass':
            svg.circle(x, y, 9, C['ink'])
    # 치수: 아래는 x, 왼쪽은 y
    r, half = base['roads'], base['road_width'] / 2
    pocket = base['stations']['unload']['pocket']
    xs = [0, t, r['west']['x'] - half, r['west']['x'] + half, r['east']['x'] - half,
          r['east']['x'] + half, pocket['x'][1], w - t, w]
    chain(svg, xs, -70, True, ('구획', None))
    bx = sorted({0, *(v for b in base['buildings'] for v in b['x']), w})
    chain(svg, bx, -150, True, ('건물', None))
    gx = sorted({0, *(v for b in base['garage']['bays'].values() for v in b['x']),
                 *base['stations']['charge']['zone']['x'], w})
    chain(svg, gx, -230, True, ('차고·충전', None))
    chain(svg, [0, w], -310, True, ('판', None))
    ys = sorted({0, t, h - t, h, *(v for name in ('south', 'mid', 'north')
                                   for v in (r[name]['y'] - half, r[name]['y'] + half))})
    chain(svg, ys, -80, False, ('구획', None))
    py = sorted({0, *pocket['y'], *base['garage']['bays']['a']['y'], h})
    chain(svg, py, -170, False, ('도크·차고', None))
    chain(svg, [0, h], -260, False, ('판', None))
    svg.text(w / 2, h + 95, f'tinyhaul 기지 치수 도면 ({w} × {h} mm)', 44, weight=700)
    notes = [
        f'단위 mm. 원점은 판의 남서쪽 모서리. 도로 폭 {base["road_width"]}, 벽 두께 {t} · 높이 {base["wall"]["height"]}, '
        f'건물 높이 {base["building_height"]}.',
        f'파란 트럭은 서는 자리의 트럭(Pinky + 트레일러, 길이 {info["truck_length"]:g}). 흰 점은 바퀴 축, 검은 점은 대기 자리와 후진을 시작하는 자리.',
        f'모퉁이 여유: 꺾이는 트레일러 {info["모퉁이 여유 (꺾이는 트레일러)"]}, 고정 트레일러({info["truck_fixed_length"]:g}) {info["모퉁이 여유 (고정 트레일러)"]}.',
        '실측 전의 값이다. 값은 ros/loading_sim/config/base.yaml 에서 고치고 scripts/make_base.py 로 다시 만든다.',
    ]
    for i, n in enumerate(notes):
        svg.text(-300, -380 - 34 * i, n, 23, C['ink'], anchor='start')
    return svg.render('tinyhaul 기지 치수 도면')


# ---------------------------------------------------------------- 실행

def build(base, info):
    meta, pgm = make_map(base)
    return {
        OUT_PLAN: make_plan_svg(base, info).encode(),
        OUT_FLOOR: make_floor_svg(base).encode(),
        OUT_WORLD: make_world(base).encode(),
        OUT_MAP.with_suffix('.yaml'): meta.encode(),
        OUT_MAP.with_suffix('.pgm'): pgm,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    parser.add_argument('--check', action='store_true', help='쓰지 않고, 치수와 생성물을 검사한다')
    args = parser.parse_args()
    base = yaml.safe_load(BASE_YAML.read_text())
    errors, info = check(base)
    for key, value in info.items():
        print(f'  {key}: {value}')
    for e in errors:
        print(f'ERROR {e}')
    if errors:
        return 1
    files = build(base, info)
    if args.check:
        stale = [p for p, data in files.items() if not p.exists() or p.read_bytes() != data]
        for p in stale:
            print(f'ERROR {p.relative_to(ROOT)}: 설정과 다름. scripts/make_base.py 를 다시 실행')
        if not stale:
            print('BASE OK: 치수 검사 통과, 생성물이 설정과 같음')
        return 1 if stale else 0
    for p, data in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        print(f'wrote {p.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
