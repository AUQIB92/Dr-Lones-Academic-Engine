/*
 * graph.h -- the contract for Coding Assignment 12 (Graphs and Graph
 * Traversals), Week 12's institute practical P13 "Implement Graphs and Graph
 * Traversals (BFS, DFS)".
 *
 * This header is given to you; do NOT change it. Your job is to provide the
 * functions below in graph.c (start from starter_graph.c).
 *
 * THE GRAPH. An undirected simple graph on the vertices 0..n-1, stored as an
 * adjacency list: adj[v] is the head of the chain of v's neighbours. There
 * are no loops (the course's graph definition excludes them -- see the deck,
 * "Degree, and the Handshake Lemma") and at most one edge between a pair, so
 * if u--v is present then it appears once in u's chain and once in v's chain
 * and m counts it once. That is n + 2m chain cells in total, the count the
 * deck works out for its six-vertex example.
 *
 * ORDERING. Each chain is kept in INCREASING vertex order, so every traversal
 * examines the neighbours of a vertex from smallest to largest. That single
 * rule is what makes the visit order of every traversal below deterministic:
 * two correct implementations must produce the same order array on the same
 * graph, so the tests can compare them exactly.
 *
 * MEMORY. graph_create allocates the vertex array; graph_add_edge allocates
 * two chain cells per edge; graph_free releases all of it. The graph owns
 * nothing else -- vertex numbers are plain ints, so there is nothing to copy.
 *
 * FAILURE. Every function is NULL-safe: a NULL graph has n = 0, m = 0, no
 * edges, no components, no cycle, and is bipartite. graph_create returns NULL
 * only for n < 0 or when allocation fails. graph_add_edge returns 0 for an
 * out-of-range endpoint, a self-loop (u == v) or an edge that is already
 * present, and -1 when allocation fails. An out-of-range src in bfs/dfs
 * writes nothing and returns 0; connected_components accepts a NULL comp
 * array ("just count them").
 *
 * COMPLEXITY. Each traversal is Theta(n + m) worst case on an adjacency list,
 * as the deck's cost tables claim: every vertex enters the queue or stack at
 * most once, and every chain cell is examined at most once per pass, so the
 * 2m chain cells bound the edge work. graph_add_edge is O(deg u + deg v)
 * because it keeps the chains sorted (prepending would be O(1) but would make
 * the visit order depend on insertion history -- see the problem statement).
 *
 * The deck's C is at Slides/CS301/12-graphs-traversal-mst-shortest-path.tex:
 * the adjacency-list build (Section 2), BFS and its dist array (Section 3),
 * and DFS with colours and back edges (Section 4).
 */

#ifndef GRAPH_H
#define GRAPH_H

typedef struct Graph Graph;

/* Make a graph on the vertices 0..n-1 with no edges. n == 0 is legal and
 * yields an empty graph. Returns NULL for n < 0 or on allocation failure. */
Graph *graph_create(int n);

/* Release every chain cell and the vertex array. NULL-safe. */
void graph_free(Graph *g);

/* Number of vertices / number of undirected edges. 0 for a NULL graph. */
int graph_n(const Graph *g);
int graph_m(const Graph *g);

/*
 * Add the undirected edge u--v.
 *   - returns  1 if the edge was added;
 *   - returns  0 if it was already present, or u == v, or either endpoint is
 *     outside 0..n-1, or g is NULL (all rejected silently, never UB);
 *   - returns -1 if a chain cell could not be allocated, leaving the graph
 *     exactly as it was.
 * The edge is inserted into both chains, keeping each chain sorted.
 */
int graph_add_edge(Graph *g, int u, int v);

/* 1 if u--v is an edge, else 0 (also 0 when out of range or g is NULL). */
int graph_has_edge(const Graph *g, int u, int v);

/* Degree of v, i.e. its number of distinct neighbours; -1 if v is out of
 * range or g is NULL. Summing this over all v gives 2m (handshake lemma). */
int graph_degree(const Graph *g, int v);

/*
 * Breadth-first search from src, with a plain array queue and the deck's
 * trick of letting dist double as the "visited" mark.
 *
 *   dist[v]  = fewest edges on a path src -> v, or -1 if v is unreachable;
 *   order[]  = the vertices in the order they are dequeued, src first --
 *              that is, ring by ring, and within a ring by discovery order.
 *
 * Both output arrays hold n slots and are written through only if non-NULL
 * (NULL means "I do not need that output"). Returns the number of vertices
 * reached, i.e. the size of src's component. When src is out of range, every
 * dist entry is set to -1 and 0 is returned. Theta(n + m).
 */
int bfs(const Graph *g, int src, int *dist, int *order);

/*
 * Depth-first search from src, in the recursive preorder the deck traces:
 * enter src, output it, then for each neighbour in increasing order that has
 * not been reached yet, recurse. order[] holds the vertices in the order they
 * are first reached (n slots, written only if non-NULL). Returns how many
 * vertices were reached.
 *
 * Implement it either way you like as long as the order matches that
 * definition. A recursive implementation is expected and accepted: the
 * deepest chain in the hidden suite is 30,000 vertices, which fits the default
 * 8 MB stack. The deck's warning is about 10^6-vertex chains; the reference
 * dodges it entirely by emulating the recursion with an explicit frame stack,
 * which is worth reading once you have the recursive version working. Theta(n + m).
 */
int dfs(const Graph *g, int src, int *order);

/*
 * Label every connected component. comp[v] is the component id of v, numbered
 * 0, 1, 2, ... in the order the components are discovered by scanning
 * v = 0, 1, ..., n-1 for a vertex that has no id yet. comp holds n slots and
 * is written only if non-NULL. Returns the number of components -- 0 for a
 * NULL graph or n == 0, and n for a graph with no edges. Theta(n + m).
 */
int connected_components(const Graph *g, int *comp);

/* 1 if some component contains a cycle. A graph is a forest exactly when this
 * is 0 and m == n - connected_components(g). Theta(n + m). */
int has_cycle(const Graph *g);

/* 1 if the vertices can be 2-coloured so that every edge joins different
 * colours -- the BFS 2-colouring test, equivalent to "no odd cycle". An
 * edgeless graph, and a NULL graph, are bipartite. Theta(n + m). */
int is_bipartite(const Graph *g);

#endif /* GRAPH_H */
