"""Independent greedy, depth-first, best-first and permutation genetic solvers."""
import copy
import heapq
import itertools
import random
import time

import model

ALGORITHMS = {'greedy': '贪心算法', 'backtracking': '回溯算法', 'branch_bound': '分支限界', 'genetic': '遗传算法'}
STRATEGIES = {'best': '五策略择优', 'arrival': '到达优先', 'passengers': '人数优先',
              'density': '人数密度优先', 'departure': '离开优先', 'bridge_gain': '靠桥收益优先'}
STATUSES = {'optimal': '已证明最优', 'feasible': '可行解', 'timeout': '限时可行解',
            'infeasible': '已证明无解', 'not_found': '未找到可行解', 'memory_limit': '节点上限',
            'dynamic': '动态可行方案'}


class Problem:
    def __init__(self, case, dynamic=False, fixed=None, previous=None):
        self.case = case
        self.fs, self.gs = case['flights'], case['gates']
        self.k, self.g = len(self.fs), len(self.gs)
        self.fixed, self.previous = fixed or {}, previous
        self.conflicts = [sum(1 << j for j, b in enumerate(self.fs)
                              if a['arrival'] < b['departure'] and b['arrival'] < a['departure']) for a in self.fs]
        self.cost = [[round(model.contribution(f, g, dynamic) * 10) for g in self.gs] for f in self.fs]
        self.domains = [sorted((j for j, g in enumerate(self.gs) if f['size'] == 'small' or g['size'] == 'large'),
                               key=lambda j: (self.cost[i][j], self.gs[j]['size'] != 'small', j))
                        for i, f in enumerate(self.fs)]

    def score(self, x):
        return (sum(self.cost[i][j] for i, j in enumerate(x)),
                sum(a != b for a, b in zip(x, self.previous)) if self.previous else 0)

    def initial(self):
        x, occupied = [-1] * self.k, [0] * self.g
        for i, j in self.fixed.items():
            if j not in self.domains[i] or occupied[j] & self.conflicts[i]: return None
            x[i] = j
            occupied[j] |= 1 << i
        return x, occupied

    def order(self, strategy):
        def gain(i):
            b = [self.cost[i][j] for j in self.domains[i] if self.gs[j]['kind'] == 'bridge']
            r = [self.cost[i][j] for j in self.domains[i] if self.gs[j]['kind'] == 'remote']
            return min(r) - min(b) if b and r else 0
        keys = {'arrival': lambda i: (self.fs[i]['arrival'], i),
                'departure': lambda i: (self.fs[i]['departure'], i),
                'passengers': lambda i: (-self.fs[i]['passengers'], i),
                'density': lambda i: (-self.fs[i]['passengers'] / (self.fs[i]['departure'] - self.fs[i]['arrival']), i),
                'bridge_gain': lambda i: (-gain(i), i)}
        return sorted((i for i in range(self.k) if i not in self.fixed), key=keys[strategy])

    def decode(self, order):
        state = self.initial()
        if state is None: return None
        x, occupied = state
        for i in order:
            for j in self.domains[i]:
                if not occupied[j] & self.conflicts[i]:
                    x[i] = j
                    occupied[j] |= 1 << i
                    break
            else: return None
        return x


def optimize(problem, options):
    started = time.perf_counter()
    deadline = started + options['seconds']
    algorithm = options['algorithm']
    rng = random.Random(options['seed'])
    best, best_score, nodes = None, (float('inf'), float('inf')), 0
    history = []

    def consider(x):
        nonlocal best, best_score
        if x is not None and problem.score(x) < best_score:
            best, best_score = x[:], problem.score(x)
            history.append([round(time.perf_counter() - started, 5), best_score[0] / 10])

    strategies = list(STRATEGIES)[1:] if options['strategy'] == 'best' else [options['strategy']]
    if options['version'] == 1 and options['strategy'] == 'best': strategies = ['arrival']
    for strategy in strategies: consider(problem.decode(problem.order(strategy)))
    if problem.previous is not None:
        previous = problem.previous
        if all(j in problem.domains[i] for i, j in enumerate(previous)) and all(
                previous[i] != previous[j] or not (problem.conflicts[i] & (1 << j))
                for i in range(problem.k) for j in range(i)):
            consider(previous)
    # A greedy failure is inconclusive. Search may still recover a feasible assignment.
    order = problem.order('arrival')
    if options['version'] == 2:
        order.sort(key=lambda i: (len(problem.domains[i]), -problem.conflicts[i].bit_count()
                                  if hasattr(int, 'bit_count') else -bin(problem.conflicts[i]).count('1'),
                                  problem.fs[i]['arrival']))
    state = problem.initial()
    if state is None or any(not d for d in problem.domains):
        return None, 'infeasible', nodes, history
    base_x, base_occupied = state
    base_cost = sum(problem.cost[i][j] for i, j in problem.fixed.items())
    suffix = [0] * (len(order) + 1)
    for d in range(len(order) - 1, -1, -1):
        suffix[d] = suffix[d + 1] + min(problem.cost[order[d]][j] for j in problem.domains[order[d]])
    status = 'feasible'

    if algorithm == 'greedy' and best is not None:
        return best, status, nodes, history
    if algorithm == 'genetic' and best is not None:
        population = [tuple(problem.order(s)) for s in strategies]
        if options['version'] == 1:
            population += [tuple(rng.sample(order, len(order))) for _ in range(12)]
        memo = {}
        while time.perf_counter() < deadline:
            ranked = []
            for gene in population:
                if gene not in memo:
                    x = problem.decode(gene)
                    memo[gene] = problem.score(x) if x else (float('inf'), float('inf'))
                    consider(x)
                    nodes += 1
                ranked.append((memo[gene], gene))
            ranked.sort()
            parents = [gene for _, gene in ranked[:max(2, len(ranked) // 2)]]
            population = parents[:2] if options['version'] == 2 else []
            for _ in range(22):
                a, b = rng.choice(parents), rng.choice(parents)
                child = list(a)
                if len(a) > 1:
                    left, right = sorted(rng.sample(range(len(a)), 2))
                    segment = a[left:right + 1]
                    child = list(segment) + [i for i in b if i not in segment]
                    if rng.random() < .35:
                        u, v = rng.sample(range(len(a)), 2)
                        child[u], child[v] = child[v], child[u]
                population.append(tuple(child))
            if len(order) < 2: break
            if len(memo) > 50000: memo.clear()
        return best, 'feasible', nodes, history

    # The same exact tree supports a DFS stack and a best-first heap.
    counter = itertools.count()
    root = (base_cost + suffix[0], next(counter), 0, base_cost, base_x, base_occupied)
    frontier = [root]
    completed = True
    while frontier:
        if time.perf_counter() >= deadline:
            completed, status = False, 'timeout' if best is not None else 'not_found'
            break
        bound, _, depth, cost, x, occupied = heapq.heappop(frontier) if algorithm == 'branch_bound' else frontier.pop()
        nodes += 1
        if bound > best_score[0]: continue
        if depth == len(order):
            consider(x)
            if algorithm in ('greedy', 'genetic'): return best, 'feasible', nodes, history
            continue
        i = order[depth]
        domains = problem.domains[i] if options['version'] == 2 else list(range(problem.g))
        children = []
        for j in domains:
            if j not in problem.domains[i] or occupied[j] & problem.conflicts[i]: continue
            new_cost = cost + problem.cost[i][j]
            lower = new_cost + suffix[depth + 1]
            if lower > best_score[0]: continue
            y, masks = x[:], occupied[:]
            y[i], masks[j] = j, masks[j] | (1 << i)
            children.append((lower, next(counter), depth + 1, new_cost, y, masks))
        if algorithm == 'branch_bound':
            for child in children: heapq.heappush(frontier, child)
        else: frontier.extend(reversed(children))
        if len(frontier) > 30000:
            completed, status = False, 'memory_limit' if best is not None else 'not_found'
            break
    if completed: status = 'optimal' if best is not None else 'infeasible'
    return best, status, nodes, history


def run(case, options=None):
    case = model.normalize(case)
    model.validate(case)
    options = dict(model.DEFAULT_OPTIONS, **(options or {}))
    if options['algorithm'] not in ALGORITHMS or options['strategy'] not in STRATEGIES:
        raise ValueError('未知算法或贪心策略')
    if options['seconds'] < 0 or options['version'] not in (1, 2): raise ValueError('求解参数无效')
    started = time.perf_counter()
    dynamic = options['dynamic']
    working = copy.deepcopy(case)
    p = Problem(working, dynamic)
    x, status, nodes, history = optimize(p, options)
    result = dict(algorithm=options['algorithm'], version=options['version'], options=options,
                  dynamic=dynamic, status=status, initial_status=status, nodes=nodes, history=history,
                  gate_ids=[], total_cost=None, snapshots=[], events=[], validated=False)
    if x is None:
        result['elapsed'] = time.perf_counter() - started
        return result
    gids = lambda assignment: [working['gates'][j]['gate_id'] for j in assignment]
    result['snapshots'].append(dict(time=-1, case=copy.deepcopy(working), gate_ids=gids(x)))
    if dynamic:
        times = sorted({f['arrival'] for f in case['flights'] if f.get('delay', 0)})
        for t in times:
            affected = [i for i, f in enumerate(case['flights']) if f['arrival'] == t and f.get('delay', 0)]
            for i in affected:
                working['flights'][i]['arrival'] += case['flights'][i]['delay']
                working['flights'][i]['departure'] += case['flights'][i]['delay']
            fixed = {i: x[i] for i, f in enumerate(working['flights']) if f['arrival'] < t}
            next_problem = Problem(working, True, fixed, x)
            y, next_status, count, _ = optimize(next_problem, options)
            if y is None:
                raise ValueError(f'{model.format_time(t)} 晚点后未找到可行方案。请增加时间预算或调整机位资源。')
            changes = sum(a != b for a, b in zip(x, y))
            if any(y[i] != j for i, j in fixed.items()): raise ValueError('冻结分配发生变化')
            x = y
            ids = gids(x)
            model.validate_assignment(working, ids, True)
            result['events'].append(dict(time=t, affected=[case['flights'][i]['flight_id'] for i in affected],
                                          changes=changes, frozen=list(fixed), status=next_status))
            result['snapshots'].append(dict(time=t, case=copy.deepcopy(working), gate_ids=ids))
            result['nodes'] += count
        result['status'] = 'dynamic'
    result['gate_ids'] = gids(x)
    result['final_case'] = working
    result['total_cost'] = model.validate_assignment(working, result['gate_ids'], dynamic)
    for snapshot in result['snapshots']: model.validate_assignment(snapshot['case'], snapshot['gate_ids'], dynamic)
    result['validated'] = True
    result['elapsed'] = time.perf_counter() - started
    return result


def worker(connection, case, options, compare=False):
    """Process boundary: plain data only, allowing cancellation and frozen builds."""
    try:
        algorithms = list(ALGORITHMS) if compare else [options['algorithm']]
        for algorithm in algorithms:
            result = run(case, dict(options, algorithm=algorithm))
            connection.send(('result', result))
        connection.send(('done', None))
    except Exception as error:
        connection.send(('error', str(error)))
    finally: connection.close()
