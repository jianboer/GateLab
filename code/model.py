"""Portable scene format, validation and tabular import. No experiment dependencies."""
import copy
import csv
import json
import math
import random
from pathlib import Path

GATE_FIELDS = ('gate_id', 'kind', 'size', 'deplane_minutes')
FLIGHT_FIELDS = ('flight_id', 'size', 'arrival', 'departure', 'passengers', 'children', 'elderly', 'delay')
DEFAULT_OPTIONS = dict(algorithm='branch_bound', version=2, seconds=2.0, seed=20261129,
                       strategy='best', dynamic=False)


def parse_time(value):
    value = str(value).strip()
    if ':' not in value:
        number = int(value)
        if number < 0: raise ValueError('时间不能为负数')
        return number
    day, clock = value.split('+', 1) if '+' in value else ('0', value)
    hour, minute = map(int, clock.split(':'))
    if int(day) < 0 or not 0 <= hour < 24 or not 0 <= minute < 60:
        raise ValueError('时间格式应为 08:30 或 1+01:15')
    return int(day) * 1440 + hour * 60 + minute


def format_time(value):
    day, minute = divmod(max(0, int(value)), 1440)
    return (str(day) + '+' if day else '') + f'{minute // 60:02d}:{minute % 60:02d}'


def normalize(case):
    case = copy.deepcopy(case)
    case.setdefault('name', case.get('case_id', '未命名场景'))
    for f in case.get('flights', []):
        for key in ('arrival', 'departure'):
            f[key] = parse_time(f[key])
        for key in ('passengers', 'children', 'elderly', 'delay'):
            f[key] = int(f.get(key, 0))
        if 'ages' in f:
            f['children'], _, f['elderly'] = f.pop('ages')
    for g in case.get('gates', []): g['deplane_minutes'] = int(g['deplane_minutes'])
    case['N'] = sum(g['kind'] == 'bridge' for g in case.get('gates', []))
    case['M'] = len(case.get('gates', [])) - case['N']
    case['K'] = len(case.get('flights', []))
    return case


def validate(case):
    for collection, key, label in (('gates', 'gate_id', '机位'), ('flights', 'flight_id', '航班')):
        rows = case.get(collection, [])
        if not rows: raise ValueError(f'请至少添加一个{label}')
        ids = [str(row.get(key, '')).strip() for row in rows]
        if len(ids) != len(set(ids)): raise ValueError(f'{label}编号重复')
        if not all(ids): raise ValueError(f'{label}编号不能为空')
    for g in case['gates']:
        if g['kind'] not in ('bridge', 'remote') or g['size'] not in ('small', 'large'):
            raise ValueError(f"机位 {g['gate_id']}：类型或大小无效")
        if type(g['deplane_minutes']) is not int or g['deplane_minutes'] <= 0:
            raise ValueError(f"机位 {g['gate_id']}：下机时间须为正整数")
    for f in case['flights']:
        prefix = f"航班 {f['flight_id']}："
        if not (type(f['arrival']) is int and type(f['departure']) is int and 0 <= f['arrival'] < f['departure']):
            raise ValueError(prefix + '离开时间必须晚于到达时间')
        if f['size'] not in ('small', 'large'): raise ValueError(prefix + '机型无效')
        if type(f['passengers']) is not int or f['passengers'] <= 0:
            raise ValueError(prefix + '乘客人数须为正整数')
        if any(type(f.get(k, 0)) is not int or f.get(k, 0) < 0 for k in ('children', 'elderly', 'delay')):
            raise ValueError(prefix + '年龄人数和晚点分钟须为非负整数')
        if f.get('children', 0) + f.get('elderly', 0) > f['passengers']:
            raise ValueError(prefix + '儿童与老年人数之和超过总人数')
    return True


def contribution(flight, gate, dynamic=False):
    if not dynamic: return flight['passengers'] * gate['deplane_minutes']
    child, elder = flight.get('children', 0), flight.get('elderly', 0)
    adult = flight['passengers'] - child - elder
    c, e = (11, 12) if gate['kind'] == 'bridge' else (12, 14)
    return gate['deplane_minutes'] * (child * c + adult * 10 + elder * e) / 10


def validate_assignment(case, gate_ids, dynamic=False):
    if len(gate_ids) != len(case['flights']): raise ValueError('分配不完整')
    gates = {g['gate_id']: g for g in case['gates']}
    calendars, total = {}, 0
    for f, gid in zip(case['flights'], gate_ids):
        if gid not in gates: raise ValueError('分配中包含未知机位')
        if f['size'] == 'large' and gates[gid]['size'] != 'large': raise ValueError('机型与机位不兼容')
        calendars.setdefault(gid, []).append((f['arrival'], f['departure']))
        total += contribution(f, gates[gid], dynamic)
    for intervals in calendars.values():
        intervals.sort()
        if any(a[1] > b[0] for a, b in zip(intervals, intervals[1:])): raise ValueError('机位占用冲突')
    return round(total, 4)


def bounds(case):
    fs = case['flights']
    return min(f['arrival'] for f in fs) - 15, max(f['departure'] + f.get('delay', 0) for f in fs) + 15


def snapshot_at(result, minute):
    snapshots = result['snapshots']
    eligible = [s for s in snapshots if s['time'] <= minute]
    return eligible[-1] if eligible else snapshots[0]


def save_scene(path, case, options, results):
    validate(case)
    payload = dict(format='gatesched', schema=1, case=case, options=options, results=results)
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def load_scene(path):
    payload = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    case = normalize(payload.get('case', payload))
    validate(case)
    options = dict(DEFAULT_OPTIONS, **payload.get('options', {}))
    results = payload.get('results', [])
    for result in results:
        if not result.get('gate_ids'): continue
        for snapshot in result.get('snapshots', []):
            validate(snapshot['case'])
            validate_assignment(snapshot['case'], snapshot['gate_ids'], result.get('dynamic', False))
        final = result.get('final_case', case)
        cost = validate_assignment(final, result['gate_ids'], result.get('dynamic', False))
        if not math.isclose(cost, result['total_cost']): raise ValueError('保存结果的目标值不一致')
    return case, options, results


def import_table(path, collection):
    fields = FLIGHT_FIELDS if collection == 'flights' else GATE_FIELDS
    path = Path(path)
    if path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            sheet = workbook[collection] if collection in workbook.sheetnames else workbook.active
            values = iter(sheet.values)
            header = [str(x).strip() for x in next(values)]
            raw = [dict(zip(header, row)) for row in values if any(x is not None for x in row)]
        finally: workbook.close()
    else:
        with path.open(encoding='utf-8-sig', newline='') as stream: raw = list(csv.DictReader(stream))
    output = []
    required = fields[:5] if collection == 'flights' else fields
    translations = {'大': 'large', '小': 'small', '靠桥': 'bridge', '远端': 'remote'}
    for index, row in enumerate(raw, 2):
        try:
            if any(k not in row or row[k] in (None, '') for k in required):
                raise ValueError('缺少必填列：' + ', '.join(required))
            item = {k: row[k] for k in fields if row.get(k) not in (None, '')}
            for k in ('size', 'kind'):
                if k in item: item[k] = translations.get(str(item[k]).strip(), str(item[k]).strip())
            if collection == 'flights':
                for k in ('arrival', 'departure'): item[k] = parse_time(item[k])
                for k in ('passengers', 'children', 'elderly', 'delay'): item[k] = int(item.get(k, 0))
            else: item['deplane_minutes'] = int(item['deplane_minutes'])
            output.append(item)
        except (ValueError, TypeError) as error: raise ValueError(f'第 {index} 行：{error}') from error
    if not output: raise ValueError('文件中没有数据')
    return output


def write_template(path, collection):
    sample = demo()
    fields = FLIGHT_FIELDS if collection == 'flights' else GATE_FIELDS
    rows = [{k: row.get(k, 0) for k in fields} for row in sample[collection][:2]]
    if Path(path).suffix.lower() == '.xlsx':
        from openpyxl import Workbook
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = collection
        sheet.append(list(fields))
        for row in rows: sheet.append([row[k] for k in fields])
        workbook.save(path)
    else:
        with open(path, 'w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def demo():
    gates = [dict(gate_id=gid, kind=kind, size=size, deplane_minutes=t) for gid, kind, size, t in (
        ('B01', 'bridge', 'large', 6), ('B02', 'bridge', 'small', 8), ('B03', 'bridge', 'large', 10),
        ('B04', 'bridge', 'large', 7), ('B05', 'bridge', 'small', 9), ('B06', 'bridge', 'large', 12),
        ('R01', 'remote', 'large', 26), ('R02', 'remote', 'large', 29), ('R03', 'remote', 'large', 32),
        ('R04', 'remote', 'large', 27), ('R05', 'remote', 'large', 35), ('R06', 'remote', 'large', 30),
        ('R07', 'remote', 'large', 33), ('R08', 'remote', 'large', 38))]
    rng = random.Random(42)
    flights = []
    airlines = ('CA', 'MU', 'CZ', 'HU', 'SC', 'MF', 'ZH', '3U')
    for i in range(56):
        a = 390 + i * 14 + rng.randint(-3, 3)
        duration = rng.randint(65, 120)
        size = 'large' if i % 5 in (0, 2) else 'small'
        people = rng.randint(180, 310) if size == 'large' else rng.randint(65, 155)
        flights.append(dict(flight_id=f'{airlines[i % len(airlines)]}{1501 + i * 17}',
                            arrival=a, departure=a + duration, size=size, passengers=people,
                            children=rng.randint(4, 16), elderly=rng.randint(8, 28),
                            delay=(20 + (i % 4) * 15) if i % 5 == 2 else 0))
    return normalize(dict(name='首都机场全天调度', gates=gates, flights=flights))
