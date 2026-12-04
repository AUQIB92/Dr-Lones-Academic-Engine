/*
 * graph_apps.h -- the contract for Coding Assignment 12b (Graph Applications:
 * Topological Sort and Union--Find), the coding companion to the Week 12b
 * supplement "Order and Membership".
 *
 * This header is given to you; do NOT change it. Your job is to provide every
 * function below in graph_apps.c (start from starter_graph_apps.c).
 *
 * THE GRAPH. A directed graph on the vertices 0..n-1, given as an edge array:
 * edges[i].u is the tail and edges[i].v is the head of arc i. Parallel arcs
 * (the same u -> v twice) are legal and are counted as two arcs; a self-loop
 * u -> u is a directed cycle of length one. There is no adjacency matrix in
 * this contract -- you choose the representation inside your .c file.
 *
 * Weights. dag_longest_path takes a second array weight[0..m-1] parallel to
 * edges: weight[i] is the weight of arc i. Weights may be negative. The total
 * weight of any path in the hidden suite fits in a 32-bit int.
 *
 * VALIDATION. All three graph functions return -1 for invalid arguments:
 * n < 0, m < 0, m > 0 with edges == NULL, an endpoint outside 0..n-1, or
 * (for dag_longest_path) weight == NULL with m > 0, or src outside 0..n-1.
 * A NULL output array means "I only want the verdict"; the algorithm must
 * still run and return the same value.
 *
 * COMPLEXITY. topo_kahn, topo_dfs and dag_longest_path are Theta(n + m) with
 * adjacency lists, and Theta(n + m) extra space. Every union--find operation
 * with BOTH path compression and union by rank costs O(alpha(n)) amortized,
 * where alpha is the inverse Ackermann function; a sequence of m operations
 * on n elements therefore costs O(m alpha(n)). The deck's cost table is the
 * target: Theta(n + m) for order, O(alpha(n)) amortized for membership.
 *
 * The lecture is at Slides/CS301/12b-graph-applications.tex: Part A traces
 * DFS reverse postorder, Kahn's queue algorithm and the longest-path DP;
 * Part B traces makeSet / find / union and proves the alpha(n) bound.
 */

#ifndef GRAPH_APPS_H
#define GRAPH_APPS_H

#include <limits.h>

typedef struct Edge {
    int u;   /* tail */
    int v;   /* head */
} Edge;

/*
 * Topological order by Kahn's algorithm (in-degrees plus a FIFO queue).
 *
 *   out[]  receives n vertex numbers: a permutation of 0..n-1 in which every
 *          arc points forward (out[i] is the i-th vertex of the order). Its
 *          contents are unspecified unless the return value is 1; a NULL out
 *          is allowed.
 *   returns 1 if the graph is acyclic (an order exists and is written),
 *           0 if the graph contains a directed cycle (including a self-loop),
 *          -1 for invalid arguments (see the file comment).
 *
 * Any valid order is accepted. Duplicate arcs do not change the order. Theta(n + m).
 */
int topo_kahn(int n, int m, const Edge *edges, int *out);

/*
 * Topological order by depth-first search: run DFS over every component,
 * record each vertex when it turns black, then reverse the finish list
 * (reverse postorder). Same contract, same return values, and the same
 * "any valid order" freedom as topo_kahn. Theta(n + m).
 *
 * A recursive DFS is acceptable for this assignment: the deepest chain in the
 * hidden suite is 30,000 vertices, which fits the default stack. If you prefer
 * an explicit frame stack, the result must be identical to reverse postorder.
 */
int topo_dfs(int n, int m, const Edge *edges, int *out);

/*
 * Longest path in a weighted DAG, computed by one relaxation pass in
 * topological order:
 *
 *     dist[v] = max over arcs u -> v of (dist[u] + weight(u, v))
 *
 *   src    the source vertex; dist[src] = 0 (the empty path), 0 <= src < n.
 *   dist[] n slots. dist[v] is the maximum total weight of a path from src to
 *          v, or INT_MIN (<limits.h>) if v is unreachable from src. Its
 *          contents are unspecified unless the return value is 1; a NULL dist
 *          is allowed.
 *
 *   returns 1 on success, 0 if the graph contains a directed cycle (the
 *           problem is only defined on a DAG), -1 for invalid arguments.
 *
 * With negative weights the maximum is still well defined because a DAG has
 * no cycles; do not use Dijkstra here. Theta(n + m).
 */
int dag_longest_path(int n, int m, const Edge *edges, const int *weight,
                     int src, int *dist);

/*
 * ---------------------------------------------------------------------------
 * Union--find (disjoint sets)
 * ---------------------------------------------------------------------------
 *
 * The structure holds a partition of a subset of {0, 1, ..., cap-1}. It is
 * created EMPTY: no element belongs to a set until uf_make_set activates it.
 * That is what makes the structure usable online -- elements and edges may
 * arrive interleaved with queries, and uf_components_count answers "how many
 * pieces are there right now?" without rebuilding anything.
 *
 * Two elements are in the same set exactly when uf_find returns the same
 * representative for both. Nothing outside this module may assume anything
 * about the internal forest: the representative is an opaque label.
 */
typedef struct UnionFind UnionFind;

/* Create an empty structure with room for the elements 0..cap-1.
 * uf_create(0) is legal and yields an empty partition; cap < 0 or allocation
 * failure returns NULL. O(cap) time and space. */
UnionFind *uf_create(int cap);

/* Release the structure. NULL-safe. */
void uf_free(UnionFind *uf);

/* Activate x as the singleton set {x}, exactly the deck's makeSet(x).
 *   returns  1 if x became a new singleton;
 *            0 if x was already active (nothing changes);
 *           -1 if uf is NULL or x is outside 0..cap-1. */
int uf_make_set(UnionFind *uf, int x);

/* Canonical representative of x's set, with path compression. Returns -1 if
 * uf is NULL, x is out of range, or x has not been activated. O(alpha(n))
 * amortized together with union by rank. */
int uf_find(UnionFind *uf, int x);

/* Merge the sets containing a and b (union by rank: the shorter tree is hung
 * under the taller one; on a rank tie the first argument's root wins).
 *   returns  1 if two different sets were merged (the count drops by one);
 *            0 if a and b were already in the same set (nothing changes);
 *           -1 if either element is invalid or inactive. */
int uf_union(UnionFind *uf, int a, int b);

/* 1 if a and b are active and in the same set, else 0 (including invalid
 * arguments). */
int uf_connected(UnionFind *uf, int a, int b);

/* Number of sets currently in the partition: 0 for an empty or NULL
 * structure, cap after cap make_set calls, and one fewer per successful
 * union. O(1). */
int uf_components_count(const UnionFind *uf);

#endif /* GRAPH_APPS_H */
