#!/usr/bin/env python3
"""
Mechanical verification for Assignments/CS301/12b-graph-applications-*.

Every trace printed in the assignment and the solution key is recomputed here
from the raw arc/union data, so the numbers in the two .tex files are checked
rather than asserted:

  Q1  G_1 on 0..5, arcs 0->1, 0->2, 1->4, 2->3, 2->5, 3->4, 5->4
       - count valid topological orders by brute-force permutation filter
       - independently recount by subset DP over in-degrees
       - test the two proposed orders, and report which arc each breaks
  Q3  G_2 on 0..7, arcs 0->2, 0->4, 1->2, 1->5, 2->6, 3->4, 3->6,
       4->7, 5->7, 6->7
       - DFS from 0 with increasing neighbour order: d[], f[] timestamps
       - reverse finish order; validity check
       - Kahn with a FIFO queue, seeded by scanning 0..n-1
       - Kahn with a min-heap (lexicographically smallest order)
       - brute-force count of valid orders (permutation + subset DP)
       - add arc 7->3: Kahn output count and leftover set
  Q4  union-find on 0..8, union by rank, tie -> first argument's root wins
       - parent[]/rank[] after every union
       - find(7), find(3), find(5) with path compression
       - depths, height, and the surviving ranks
  Q5/Q6  representation and cost arithmetic

Run:  python3 quality_reports/12b-assignment-verification.py
"""

from itertools import permutations
from functools import lru_cache
from collections import deque
import heapq


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def check_order(order, arcs, n):
    """Return list of arcs (u,v) that point backwards, plus pos[]."""
    pos = {v: i for i, v in enumerate(order)}
    bad = [(u, v) for (u, v) in arcs if pos[u] >= pos[v]]
    return pos, bad


def count_orders_perm(arcs, n):
    cnt = 0
    for perm in permutations(range(n)):
        if all(perm.index(u) < perm.index(v) for (u, v) in arcs):
            cnt += 1
    return cnt


def count_orders_dp(arcs, n):
    """Count topological orders by subset DP: f[S] = ways to order S validly."""
    preds = [0] * n
    for (u, v) in arcs:
        preds[v] |= 1 << u
    f = [0] * (1 << n)
    f[0] = 1
    for S in range(1 << n):
        if f[S] == 0:
            continue
        for v in range(n):
            if not (S >> v) & 1 and (preds[v] & ~S) == 0:
                f[S | (1 << v)] += f[S]
    return f[(1 << n) - 1]


def adj_list(arcs, n):
    a = {v: [] for v in range(n)}
    for (u, v) in arcs:
        a[u].append(v)
    for v in a:
        a[v].sort()
    return a


def dfs_timestamps(arcs, n, start=None):
    adj = adj_list(arcs, n)
    colour = ['white'] * n
    d = [None] * n
    f = [None] * n
    tree = []
    nontree = []
    t = 0
    order = ([start] if start is not None else []) + [
        v for v in range(n) if v != start
    ]
    for root in order:
        if colour[root] != 'white':
            continue
        # iterative DFS, neighbours taken in increasing order
        stack = [(root, iter(adj[root]))]
        colour[root] = 'grey'
        t += 1
        d[root] = t
        while stack:
            u, it = stack[-1]
            advanced = False
            for v in it:
                if colour[v] == 'white':
                    colour[v] = 'grey'
                    t += 1
                    d[v] = t
                    tree.append((u, v))
                    stack.append((v, iter(adj[v])))
                    advanced = True
                    break
                elif colour[v] == 'grey':
                    nontree.append(('back', u, v))
                else:
                    nontree.append(('forward/cross', u, v))
            if not advanced:
                stack.pop()
                colour[u] = 'black'
                t += 1
                f[u] = t
    return d, f, tree, nontree, colour


def kahn_fifo(arcs, n):
    indeg = [0] * n
    adj = adj_list(arcs, n)
    for (u, v) in arcs:
        indeg[v] += 1
    q = deque(v for v in range(n) if indeg[v] == 0)
    out = []
    steps = []
    while q:
        u = q.popleft()
        out.append(u)
        changed = []
        for w in adj[u]:
            indeg[w] -= 1
            changed.append((w, indeg[w]))
            if indeg[w] == 0:
                q.append(w)
        steps.append((u, list(q), changed))
    leftover = [v for v in range(n) if v not in out]
    return out, leftover, steps


def kahn_heap(arcs, n):
    indeg = [0] * n
    adj = adj_list(arcs, n)
    for (u, v) in arcs:
        indeg[v] += 1
    h = [v for v in range(n) if indeg[v] == 0]
    heapq.heapify(h)
    out = []
    while h:
        u = heapq.heappop(h)
        out.append(u)
        for w in adj[u]:
            indeg[w] -= 1
            if indeg[w] == 0:
                heapq.heappush(h, w)
    return out


# ---------------------------------------------------------------------------
# Q1
# ---------------------------------------------------------------------------
def q1():
    print('=' * 74)
    print('Q1  G_1: n=6, arcs 0->1, 0->2, 1->4, 2->3, 2->5, 3->4, 5->4')
    print('=' * 74)
    n = 6
    arcs = [(0, 1), (0, 2), (1, 4), (2, 3), (2, 5), (3, 4), (5, 4)]
    indeg = [0] * n
    for (u, v) in arcs:
        indeg[v] += 1
    outdeg = [0] * n
    for (u, v) in arcs:
        outdeg[u] += 1
    print('m =', len(arcs), ' in-degrees =', indeg, ' out-degrees =', outdeg)
    print('sum indeg =', sum(indeg), ' sum outdeg =', sum(outdeg), ' m =', len(arcs))
    print('sources =', [v for v in range(n) if indeg[v] == 0],
          ' sinks =', [v for v in range(n) if outdeg[v] == 0])
    print('count (permutation filter) =', count_orders_perm(arcs, n))
    print('count (subset DP)          =', count_orders_dp(arcs, n))
    all_orders = [
        p for p in permutations(range(n))
        if all(p.index(u) < p.index(v) for (u, v) in arcs)
    ]
    print('all valid orders:')
    for o in all_orders:
        print('   ', ','.join(map(str, o)))
    for cand in [(0, 1, 2, 3, 4, 5), (0, 2, 3, 1, 5, 4), (0, 2, 1, 3, 5, 4)]:
        pos, bad = check_order(cand, arcs, n)
        print(f'candidate {",".join(map(str, cand))}: pos={[pos[v] for v in range(n)]}'
              f' broken={bad}')
    print('vertex 4 predecessors =', sorted(u for (u, v) in arcs if v == 4))

    # part (f): reverse 5->4 into 4->5
    arcs_f = [(0, 1), (0, 2), (1, 4), (2, 3), (2, 5), (3, 4), (4, 5)]
    print('\n(f) variant: arc 5->4 reversed to 4->5')
    print('    in-degrees =', [sum(1 for (u, v) in arcs_f if v == x) for x in range(n)])
    print('    count (permutation) =', count_orders_perm(arcs_f, n))
    print('    count (subset DP)   =', count_orders_dp(arcs_f, n))
    out_f, left_f, _ = kahn_fifo(arcs_f, n)
    print('    Kahn FIFO order =', out_f, ' leftover =', left_f)
    for o in [p for p in permutations(range(n))
              if all(p.index(u) < p.index(v) for (u, v) in arcs_f)]:
        print('      valid:', ','.join(map(str, o)))
    print()


# ---------------------------------------------------------------------------
# Q3
# ---------------------------------------------------------------------------
def q3():
    print('=' * 74)
    print('Q3  G_2: n=8, arcs 0->2, 0->4, 1->2, 1->5, 2->6, 3->4, 3->6,')
    print('             4->7, 5->7, 6->7')
    print('=' * 74)
    n = 8
    arcs = [(0, 2), (0, 4), (1, 2), (1, 5), (2, 6), (3, 4), (3, 6),
            (4, 7), (5, 7), (6, 7)]
    indeg = [0] * n
    for (u, v) in arcs:
        indeg[v] += 1
    outdeg = [0] * n
    for (u, v) in arcs:
        outdeg[u] += 1
    print('m =', len(arcs), ' in-degrees =', indeg, ' out-degrees =', outdeg)
    print('sum indeg =', sum(indeg), ' sum outdeg =', sum(outdeg), ' m =', len(arcs))
    print('sources =', [v for v in range(n) if indeg[v] == 0],
          ' sinks =', [v for v in range(n) if outdeg[v] == 0])
    print('adjacency (increasing):', adj_list(arcs, n))

    d, f, tree, nontree, colour = dfs_timestamps(arcs, n, start=0)
    print('\nDFS from 0 (neighbours increasing):')
    for v in range(n):
        print(f'   v={v}  d={d[v]:2d}  f={f[v]:2d}')
    finish_order = sorted(range(n), key=lambda v: f[v])
    rev = finish_order[::-1]
    print('finish order      =', finish_order)
    print('reverse finish    =', rev)
    pos, bad = check_order(rev, arcs, n)
    print('pos array         =', [pos[v] for v in range(n)])
    print('broken arcs       =', bad)
    print('tree arcs         =', tree)
    print('non-tree arcs     =', nontree)
    print('components        =', colour)
    assert not bad

    out, leftover, steps = kahn_fifo(arcs, n)
    print('\nKahn FIFO:')
    for i, (u, q, ch) in enumerate(steps, 1):
        print(f'   step {i}: output {u}  queue {list(q)}  changed {ch}')
    print('   output =', out, ' leftover =', leftover)
    assert len(out) == n and not leftover
    pos2, bad2 = check_order(out, arcs, n)
    print('   validity check: broken =', bad2)

    lex = kahn_heap(arcs, n)
    print('\nKahn min-heap (lexicographically smallest) =', lex)
    print('   validity check broken =', check_order(lex, arcs, n)[1])

    print('\ncount (permutation filter) =', count_orders_perm(arcs, n))
    print('count (subset DP)          =', count_orders_dp(arcs, n))
    cand = (3, 1, 0, 2, 5, 4, 6, 7)
    posc, badc = check_order(cand, arcs, n)
    print(f'candidate {",".join(map(str, cand))}: pos=',
          [posc[v] for v in range(n)], 'broken =', badc)

    # pos arrays quoted in the solution key (1-based)
    print('\n1-based pos arrays for the three orders:')
    for name, order in [('DFS  ', rev), ('FIFO ', out), ('heap ', lex),
                        ('cand ', [3, 1, 0, 2, 5, 4, 6, 7])]:
        pos1 = [0] * n
        for i, v in enumerate(order, 1):
            pos1[v] = i
        bad = [(u, v) for (u, v) in arcs if pos1[u] >= pos1[v]]
        print(f'   {name} order {order} pos={pos1} broken={bad}')

    # cyclic variant
    n2 = 8
    arcs2 = arcs + [(7, 3)]
    out2, left2, _ = kahn_fifo(arcs2, n2)
    print('\nAfter adding 7->3:')
    print('   in-degrees =', [sum(1 for (u, v) in arcs2 if v == x) for x in range(n2)])
    print('   Kahn output =', out2, f'({len(out2)} of {n2})')
    print('   leftover    =', left2)
    d2, f2, _, nt2, _ = dfs_timestamps(arcs2, n2, start=0)
    print('   DFS from 0 back arcs =', [x for x in nt2 if x[0] == 'back'])
    print()


# ---------------------------------------------------------------------------
# Q4
# ---------------------------------------------------------------------------
class DSU:
    def __init__(self, n):
        self.p = list(range(n))
        self.r = [0] * n
        self.n = n

    def find_plain(self, x):
        while self.p[x] != x:
            x = self.p[x]
        return x

    def find(self, x, log=None):
        path = []
        while self.p[x] != x:
            path.append(x)
            x = self.p[x]
        root = x
        if log is not None:
            log.append((path[:], root))
        for y in path:
            self.p[y] = root
        return root

    def union(self, a, b):
        """Union by rank, no compression; tie -> first argument's root wins."""
        ra, rb = self.find_plain(a), self.find_plain(b)
        if ra == rb:
            return ('same', ra, rb, None)
        if self.r[ra] < self.r[rb]:
            self.p[ra] = rb
            return ('attach', ra, rb, rb)
        if self.r[ra] > self.r[rb]:
            self.p[rb] = ra
            return ('attach', ra, rb, ra)
        self.p[rb] = ra
        self.r[ra] += 1
        return ('tie', ra, rb, ra)

    def depth(self, x):
        k = 0
        while self.p[x] != x:
            x = self.p[x]
            k += 1
        return k

    def dump(self):
        return list(self.p), list(self.r)


def q4():
    print('=' * 74)
    print('Q4  union-find on 0..8: union by rank, tie -> first argument wins')
    print('    phase 1 = unions only (no compression); phase 2 = compressing finds')
    print('=' * 74)
    seq = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (4, 6), (1, 8), (3, 5)]
    dsu = DSU(9)
    for i, (a, b) in enumerate(seq, 1):
        ra, rb = dsu.find_plain(a), dsu.find_plain(b)
        rar, rbr = dsu.r[ra], dsu.r[rb]
        kind, r1, r2, winner = dsu.union(a, b)
        p, r = dsu.dump()
        print(f'union {i:2d} ({a},{b}): roots {r1}(rank {rar}) {r2}(rank {rbr})'
              f'  {kind:6s} -> parent {winner}  p={p} r={r}')
    p, r = dsu.dump()
    print('\nparent before compression =', p)
    print('rank   before compression =', r)
    print('depth of every vertex     =', [dsu.depth(v) for v in range(9)])
    print('height                    =', max(dsu.depth(v) for v in range(9)))
    x, path = 7, []
    while dsu.p[x] != x:
        path.append(x)
        x = dsu.p[x]
    print('find(7) walk              =', path + [x],
          ' links =', len(path), ' array reads =', len(path) + 1)

    for x in (7, 3, 5):
        log = []
        root = dsu.find(x, log)
        print(f'after find({x}): walk {log[0][0] + [root]} -> root {root}'
              f'  parent = {dsu.p}')

    print('final parent =', dsu.p)
    print('final rank   =', dsu.r)
    print('final depth  =', [dsu.depth(v) for v in range(9)])
    print('final height =', max(dsu.depth(v) for v in range(9)))
    print('rank[0] =', dsu.r[0], ' rank[4] =', dsu.r[4],
          ' subtree height at 4 =', dsu.depth(5) - dsu.depth(4) if dsu.p[5] == 4 else 0)
    print('components =', len({dsu.find(v) for v in range(9)}))
    for (a, b) in [(7, 8), (0, 6)]:
        print(f'union({a},{b}): find({a})={dsu.find(a)} find({b})={dsu.find(b)}'
              f' same={dsu.find(a)==dsu.find(b)}  parent unchanged = {dsu.p}')
    print()


# ---------------------------------------------------------------------------
# Q5 / Q6 arithmetic
# ---------------------------------------------------------------------------
def q56():
    print('=' * 74)
    print('Q5/Q6 representation and cost arithmetic')
    print('=' * 74)
    # Q5 package graph
    n, m = 180_000, 1_100_000
    mat, lst = n * n, n + m
    print(f'Q5: n^2 = {mat:,}  n+m = {lst:,}  ratio = {mat/lst:,.2f}')
    print(f'Q5: DFS/Kahn cost = {n+m:,}  matrix cost = {n*n:,}')
    # Q6 fibre tender
    n, m = 120_000, 2_400_000
    import math
    print(f'Q6: n-1 = {n-1:,}  skips if fully scanned = {m-(n-1):,}')
    print(f'Q6: m*log2(m) = {m*math.log2(m):,.0f}')
    print(f'Q6: 2*m finds at alpha<=4 = {2*m*4:,}')
    print(f'Q6: ratio sort / finds = {m*math.log2(m)/(2*m*4):,.2f}')
    q = 100_000
    print(f'Q6: BFS per query n+m = {n+m:,}; {q} queries = {q*(n+m):,}')
    print(f'Q6: union-find {q} queries at alpha<=4 = {q*4:,}')
    print(f'Q6: ratio = {q*(n+m)/(q*4):,.0f}')
    print(f'Q6: BFS-per-edge design m*(n+m) = {m*(n+m):,}')
    print(f'Q6: vs sort m log2 m = {m*math.log2(m):,.0f}'
          f'  ratio = {m*(n+m)/(m*math.log2(m)):,.0f}')
    print(f'Q6: forest accepts n-c = {n-7:,}')
    print(f'Q5: 500 recomputations = {500*(180_000+1_100_000):,}')
    print()


if __name__ == '__main__':
    q1()
    q3()
    q4()
    q56()
