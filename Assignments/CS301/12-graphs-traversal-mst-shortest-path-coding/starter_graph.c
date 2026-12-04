/*
 * starter_graph.c -- copy this file to graph.c and implement graph.h.
 *
 * The stubs compile (clean under -Wall -Wextra -Werror) but fail every test.
 * Work in this order, checking yourself against test_visible.c after each
 * step:
 *   1. graph_create / graph_free / graph_n / graph_m,
 *   2. graph_add_edge, keeping each chain sorted, plus graph_has_edge and
 *      graph_degree,
 *   3. bfs,
 *   4. dfs,
 *   5. connected_components, then has_cycle and is_bipartite.
 *
 * The chains must stay in increasing vertex order: that is what makes the
 * visit order of BFS and DFS deterministic, and the tests compare orders
 * exactly. Prepending is easier but wrong here.
 *
 * Pointers: each edge is ONE malloc'd chain cell in u's chain and one in v's
 * chain, so freeing the graph frees exactly 2m cells plus the vertex array.
 */

#include "graph.h"

#include <stdlib.h>

typedef struct Edge {
    int to;
    struct Edge *next;
} Edge;

struct Graph {
    Edge **adj;   /* adj[v] = head of v's neighbour chain, increasing order */
    int n;        /* vertices, numbered 0..n-1 */
    int m;        /* undirected edges, each stored twice and counted once */
};

Graph *graph_create(int n) {
    /* TODO: reject n < 0, allocate the struct and the n head slots,
       set every head to NULL, n and m to 0. */
    (void)n;
    return NULL;
}

void graph_free(Graph *g) {
    /* TODO: walk every chain, free every cell, then free the vertex array
       and the struct. NULL-safe. */
    (void)g;
}

int graph_n(const Graph *g) {
    (void)g;
    return 0;
}

int graph_m(const Graph *g) {
    (void)g;
    return 0;
}

int graph_add_edge(Graph *g, int u, int v) {
    /* TODO: 0 for NULL g, out-of-range endpoints, u == v, or an edge that is
       already there; insert one cell into each chain IN SORTED ORDER and
       return 1; -1 if a cell cannot be allocated (leave the graph as it was,
       i.e. roll the first insertion back). */
    (void)g;
    (void)u;
    (void)v;
    return 0;
}

int graph_has_edge(const Graph *g, int u, int v) {
    (void)g;
    (void)u;
    (void)v;
    return 0;
}

int graph_degree(const Graph *g, int v) {
    (void)g;
    (void)v;
    return -1;
}

int bfs(const Graph *g, int src, int *dist, int *order) {
    /* TODO: array queue of n slots; dist doubles as the visited mark
       (-1 = unseen). Write dist[v] and order[k] only when the pointer is
       non-NULL. Return the number of vertices reached. */
    (void)g;
    (void)src;
    (void)dist;
    (void)order;
    return 0;
}

int dfs(const Graph *g, int src, int *order) {
    /* TODO: recursive preorder, or an explicit frame stack that produces the
       same order. Neighbours in increasing order; mark a vertex when it is
       first reached. Return the number of vertices reached. */
    (void)g;
    (void)src;
    (void)order;
    return 0;
}

int connected_components(const Graph *g, int *comp) {
    /* TODO: label each component with an id, scanning 0..n-1 for the next
       unvisited start; return the number of components. comp may be NULL. */
    (void)g;
    (void)comp;
    return 0;
}

int has_cycle(const Graph *g) {
    /* TODO: DFS (or BFS) with a parent array; an already-seen neighbour that
       is not the parent is a back edge, hence a cycle. */
    (void)g;
    return 0;
}

int is_bipartite(const Graph *g) {
    /* TODO: BFS 2-colouring. An edge whose endpoints share a colour means an
       odd cycle, so the answer is 0. */
    (void)g;
    return 0;
}
