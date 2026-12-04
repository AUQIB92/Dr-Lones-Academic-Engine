/*
 * test_visible.c -- the worked examples from the problem statement.
 * These are the tests you can run yourself; the hidden suite is larger.
 *
 * Build:
 *   gcc -std=c11 -Wall -Wextra -Werror -o test_visible test_visible.c graph.c
 *   ./test_visible
 */

#include "graph.h"

#include <stdio.h>

static int failures = 0;
static int checks = 0;

#define CHECK(cond, msg)                                                   \
    do {                                                                   \
        checks++;                                                          \
        if (!(cond)) {                                                     \
            failures++;                                                    \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, (msg));         \
        }                                                                  \
    } while (0)

#define CHECK_ARR(got, want, n, msg)                                       \
    do {                                                                   \
        checks++;                                                          \
        int ok_ = 1;                                                       \
        for (int i_ = 0; i_ < (n); i_++)                                   \
            if ((got)[i_] != (want)[i_]) ok_ = 0;                          \
        if (!ok_) {                                                        \
            failures++;                                                    \
            printf("FAIL %s:%d: %s\n  got: ", __FILE__, __LINE__, (msg));  \
            for (int i_ = 0; i_ < (n); i_++) printf("%d ", (got)[i_]);     \
            printf("\n  want: ");                                          \
            for (int i_ = 0; i_ < (n); i_++) printf("%d ", (want)[i_]);    \
            printf("\n");                                                  \
        }                                                                  \
    } while (0)

int main(void) {
    /* ---------------------------------------------------------------- */
    /* Example 1: the two-component graph on 7 vertices                 */
    /*   0--1, 0--3, 1--2, 2--3, 2--4   |   5--6                        */
    /*   (the 4-cycle 0-1-2-3-0 with a pendant 4 on vertex 2)           */
    /* ---------------------------------------------------------------- */
    Graph *g = graph_create(7);
    CHECK(g != NULL, "graph_create(7) is not NULL");
    CHECK(graph_n(g) == 7, "n = 7");
    CHECK(graph_m(g) == 0, "a fresh graph has no edges");
    CHECK(graph_degree(g, 0) == 0, "fresh degree is 0");

    CHECK(graph_add_edge(g, 0, 1) == 1, "add 0-1");
    CHECK(graph_add_edge(g, 1, 0) == 0, "0-1 twice (reversed) is rejected");
    CHECK(graph_add_edge(g, 0, 0) == 0, "a self-loop is rejected");
    CHECK(graph_add_edge(g, 0, 7) == 0, "out-of-range endpoint is rejected");
    CHECK(graph_add_edge(g, -1, 0) == 0, "negative endpoint is rejected");

    CHECK(graph_add_edge(g, 0, 3) == 1, "add 0-3");
    CHECK(graph_add_edge(g, 1, 2) == 1, "add 1-2");
    CHECK(graph_add_edge(g, 2, 3) == 1, "add 2-3");
    CHECK(graph_add_edge(g, 2, 4) == 1, "add 2-4");
    CHECK(graph_add_edge(g, 5, 6) == 1, "add 5-6");

    CHECK(graph_m(g) == 6, "m = 6 after the six successful adds");
    CHECK(graph_has_edge(g, 2, 3) == 1, "edge 2-3 exists");
    CHECK(graph_has_edge(g, 3, 2) == 1, "undirected: 3-2 exists too");
    CHECK(graph_has_edge(g, 0, 4) == 0, "0-4 does not exist");
    CHECK(graph_degree(g, 2) == 3, "deg(2) = 3");
    CHECK(graph_degree(g, 4) == 1, "deg(4) = 1");
    CHECK(graph_degree(g, 99) == -1, "degree of an out-of-range vertex is -1");

    /* The handshake lemma: the degrees sum to 2m. */
    int sum = 0;
    for (int v = 0; v < 7; v++) sum += graph_degree(g, v);
    CHECK(sum == 2 * graph_m(g), "sum of degrees = 2m");

    int dist[7] = {0}, order[7] = {0};   /* zeroed so a stub's output is readable */
    int want_bfs[] = {0, 1, 3, 2, 4};
    int want_dist[] = {0, 1, 2, 1, 3, -1, -1};
    CHECK(bfs(g, 0, dist, order) == 5, "BFS from 0 reaches 5 vertices");
    CHECK_ARR(order, want_bfs, 5, "BFS visit order from 0");
    CHECK_ARR(dist, want_dist, 7, "BFS distances from 0");

    int want_dfs[] = {0, 1, 2, 3, 4};
    CHECK(dfs(g, 0, order) == 5, "DFS from 0 reaches 5 vertices");
    CHECK_ARR(order, want_dfs, 5, "DFS visit order from 0");

    /* Vertex 5 is the other component: the search must stop there. */
    int want_bfs5[] = {5, 6};
    CHECK(bfs(g, 5, dist, order) == 2, "BFS from 5 reaches 2 vertices");
    CHECK_ARR(order, want_bfs5, 2, "BFS visit order from 5");
    CHECK(dist[5] == 0 && dist[6] == 1, "distances from 5");
    CHECK(dist[0] == -1, "vertex 0 is unreachable from 5");

    int comp[7] = {0};
    int want_comp[] = {0, 0, 0, 0, 0, 1, 1};
    CHECK(connected_components(g, comp) == 2, "two components");
    CHECK_ARR(comp, want_comp, 7, "component ids");

    CHECK(has_cycle(g) == 1, "the 4-cycle 0-1-2-3-0 is a cycle");
    CHECK(is_bipartite(g) == 1, "an even cycle is bipartite");
    graph_free(g);

    /* ---------------------------------------------------------------- */
    /* Example 2: a path, the smallest tree on 5 vertices               */
    /* ---------------------------------------------------------------- */
    Graph *p = graph_create(5);
    for (int v = 0; v + 1 < 5; v++) CHECK(graph_add_edge(p, v, v + 1) == 1, "path edge");
    CHECK(has_cycle(p) == 0, "a path has no cycle");
    CHECK(is_bipartite(p) == 1, "a path is bipartite");
    CHECK(connected_components(p, comp) == 1, "a path is connected");

    int want_p_bfs[] = {2, 1, 3, 0, 4};
    int want_p_dist[] = {2, 1, 0, 1, 2};
    CHECK(bfs(p, 2, dist, order) == 5, "BFS from the middle of the path");
    CHECK_ARR(order, want_p_bfs, 5, "BFS order from vertex 2 of the path");
    CHECK_ARR(dist, want_p_dist, 5, "BFS distances from vertex 2 of the path");

    int want_p_dfs[] = {2, 1, 0, 3, 4};
    CHECK(dfs(p, 2, order) == 5, "DFS from the middle of the path");
    CHECK_ARR(order, want_p_dfs, 5, "DFS order from vertex 2 of the path");
    graph_free(p);

    /* ---------------------------------------------------------------- */
    /* Example 3: a triangle with a pendant edge -- odd cycle           */
    /*   0--1, 1--2, 2--0, 2--3                                         */
    /* ---------------------------------------------------------------- */
    Graph *t = graph_create(4);
    CHECK(graph_add_edge(t, 0, 1) == 1, "triangle 0-1");
    CHECK(graph_add_edge(t, 1, 2) == 1, "triangle 1-2");
    CHECK(graph_add_edge(t, 2, 0) == 1, "triangle 2-0");
    CHECK(graph_add_edge(t, 2, 3) == 1, "pendant 2-3");
    CHECK(graph_m(t) == 4, "triangle + pendant has 4 edges");
    CHECK(has_cycle(t) == 1, "a triangle is a cycle");
    CHECK(is_bipartite(t) == 0, "an odd cycle is not bipartite");
    CHECK(connected_components(t, comp) == 1, "the triangle is connected");

    int want_t_bfs[] = {0, 1, 2, 3};
    int want_t_dist[] = {0, 1, 1, 2};
    CHECK(bfs(t, 0, dist, order) == 4, "BFS over the triangle");
    CHECK_ARR(order, want_t_bfs, 4, "BFS order over the triangle");
    CHECK_ARR(dist, want_t_dist, 4, "BFS distances over the triangle");

    int want_t_dfs[] = {0, 1, 2, 3};
    CHECK(dfs(t, 0, order) == 4, "DFS over the triangle");
    CHECK_ARR(order, want_t_dfs, 4, "DFS order over the triangle");
    graph_free(t);

    /* ---------------------------------------------------------------- */
    /* Example 4: the complete graph on 4 vertices                      */
    /* ---------------------------------------------------------------- */
    Graph *k4 = graph_create(4);
    for (int u = 0; u < 4; u++)
        for (int v = u + 1; v < 4; v++)
            CHECK(graph_add_edge(k4, u, v) == 1, "K4 edge");
    CHECK(graph_m(k4) == 6, "K4 has 6 edges");
    CHECK(graph_degree(k4, 0) == 3, "K4 degree is 3");
    CHECK(has_cycle(k4) == 1, "K4 has cycles");
    CHECK(is_bipartite(k4) == 0, "K4 is not bipartite");
    int want_k4_dist[] = {0, 1, 1, 1};
    CHECK(bfs(k4, 0, dist, order) == 4, "BFS over K4");
    CHECK_ARR(dist, want_k4_dist, 4, "BFS distances over K4");
    graph_free(k4);

    /* ---------------------------------------------------------------- */
    /* Example 5: one vertex, and the empty graph                       */
    /* ---------------------------------------------------------------- */
    Graph *one = graph_create(1);
    int want_one[] = {0};
    CHECK(graph_n(one) == 1 && graph_m(one) == 0, "K1 has one vertex, no edge");
    CHECK(graph_degree(one, 0) == 0, "deg(0) = 0 in K1");
    CHECK(bfs(one, 0, dist, order) == 1, "BFS reaches the lone vertex");
    CHECK_ARR(order, want_one, 1, "BFS order in K1");
    CHECK(dist[0] == 0, "dist[0] = 0 in K1");
    CHECK(dfs(one, 0, order) == 1, "DFS reaches the lone vertex");
    CHECK(connected_components(one, comp) == 1, "K1 has one component");
    CHECK(has_cycle(one) == 0, "K1 has no cycle");
    CHECK(is_bipartite(one) == 1, "K1 is bipartite");
    graph_free(one);

    Graph *empty = graph_create(0);
    CHECK(empty != NULL, "graph_create(0) is a legal empty graph");
    CHECK(graph_n(empty) == 0 && graph_m(empty) == 0, "empty: n = m = 0");
    CHECK(bfs(empty, 0, dist, order) == 0, "BFS on the empty graph reaches nothing");
    CHECK(dfs(empty, 0, order) == 0, "DFS on the empty graph reaches nothing");
    CHECK(connected_components(empty, comp) == 0, "the empty graph has no component");
    CHECK(has_cycle(empty) == 0, "the empty graph has no cycle");
    CHECK(is_bipartite(empty) == 1, "the empty graph is bipartite");
    graph_free(empty);

    /* ---------------------------------------------------------------- */
    /* Example 6: NULL safety, and an out-of-range source               */
    /* ---------------------------------------------------------------- */
    CHECK(graph_n(NULL) == 0, "NULL graph has n = 0");
    CHECK(graph_m(NULL) == 0, "NULL graph has m = 0");
    CHECK(graph_add_edge(NULL, 0, 1) == 0, "add on a NULL graph is rejected");
    CHECK(graph_has_edge(NULL, 0, 1) == 0, "has_edge on NULL is 0");
    CHECK(graph_degree(NULL, 0) == -1, "degree on NULL is -1");
    CHECK(bfs(NULL, 0, dist, order) == 0, "BFS on NULL reaches nothing");
    CHECK(dfs(NULL, 0, order) == 0, "DFS on NULL reaches nothing");
    CHECK(connected_components(NULL, comp) == 0, "NULL has no components");
    CHECK(has_cycle(NULL) == 0, "NULL has no cycle");
    CHECK(is_bipartite(NULL) == 1, "NULL is bipartite");
    graph_free(NULL);

    Graph *src = graph_create(3);
    graph_add_edge(src, 0, 1);
    int d3[3] = {7, 7, 7};
    CHECK(bfs(src, 5, d3, order) == 0, "out-of-range src reaches nothing");
    CHECK(d3[0] == -1 && d3[1] == -1 && d3[2] == -1, "out-of-range src leaves dist = -1");
    CHECK(dfs(src, -1, order) == 0, "negative src reaches nothing");
    CHECK(bfs(src, 0, NULL, NULL) == 2, "BFS works with NULL outputs");
    graph_free(src);

    printf("%d checks, %d failure(s)\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
