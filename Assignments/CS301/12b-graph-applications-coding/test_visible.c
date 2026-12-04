/*
 * test_visible.c -- the worked examples from the problem statement.
 * These are the tests you can run yourself; the hidden suite is larger.
 *
 * Build:
 *   gcc -std=c11 -Wall -Wextra -Werror -o test_visible \
 *       test_visible.c graph_apps.c
 *   ./test_visible
 */

#include "graph_apps.h"

#include <stdio.h>
#include <stdlib.h>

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

/* A topological order must be a permutation of 0..n-1 in which every arc
 * points forward. This accepts ANY valid order -- that is the contract. */
static int order_valid(int n, int m, const Edge *e, const int *out) {
    int *pos = malloc((size_t)(n > 0 ? n : 1) * sizeof *pos);
    int *seen = calloc((size_t)(n > 0 ? n : 1), sizeof *seen);
    if (pos == NULL || seen == NULL) {
        free(pos);
        free(seen);
        return 0;
    }
    for (int i = 0; i < n; i++) {
        int v = out[i];
        if (v < 0 || v >= n || seen[v]) {
            free(pos);
            free(seen);
            return 0;
        }
        seen[v] = 1;
        pos[v] = i;
    }
    for (int i = 0; i < m; i++)
        if (pos[e[i].u] >= pos[e[i].v]) {
            free(pos);
            free(seen);
            return 0;
        }
    free(pos);
    free(seen);
    return 1;
}

static void print_order(const char *label, int n, const int *out) {
    printf("  %s: ", label);
    for (int i = 0; i < n; i++) printf("%d ", out[i]);
    printf("\n");
}

int main(void) {
    /* ---------------------------------------------------------------- */
    /* Example 1: the seven-task project                                 */
    /*   0->1, 0->2, 1->3, 2->3, 3->4, 1->5, 5->4, 4->6                  */
    /* ---------------------------------------------------------------- */
    Edge e1[] = {
        {0, 1}, {0, 2}, {1, 3}, {2, 3}, {3, 4}, {1, 5}, {5, 4}, {4, 6}
    };
    int m1 = (int)(sizeof e1 / sizeof e1[0]);
    int order[7];

    CHECK(topo_kahn(7, m1, e1, order) == 1, "Kahn: the project DAG is acyclic");
    CHECK(order_valid(7, m1, e1, order), "Kahn: the order is valid");
    print_order("Kahn", 7, order);

    CHECK(topo_dfs(7, m1, e1, order) == 1, "DFS: the project DAG is acyclic");
    CHECK(order_valid(7, m1, e1, order), "DFS: the order is valid");
    print_order("DFS ", 7, order);

    /* A NULL out array asks only for the verdict. */
    CHECK(topo_kahn(7, m1, e1, NULL) == 1, "Kahn works with a NULL order array");
    CHECK(topo_dfs(7, m1, e1, NULL) == 1, "DFS works with a NULL order array");

    /* ---------------------------------------------------------------- */
    /* Example 2: one extra arc kills the order                          */
    /*   4->6 is replaced by 6->0, closing 0->1->3->4->6->0              */
    /* ---------------------------------------------------------------- */
    Edge e2[] = {
        {0, 1}, {0, 2}, {1, 3}, {2, 3}, {3, 4}, {1, 5}, {5, 4}, {4, 6}, {6, 0}
    };
    int m2 = (int)(sizeof e2 / sizeof e2[0]);
    CHECK(topo_kahn(7, m2, e2, order) == 0, "Kahn reports the added cycle");
    CHECK(topo_dfs(7, m2, e2, order) == 0, "DFS reports the added cycle");

    Edge loop[] = {{3, 3}};
    CHECK(topo_kahn(7, 1, loop, order) == 0, "a self-loop is a cycle (Kahn)");
    CHECK(topo_dfs(7, 1, loop, order) == 0, "a self-loop is a cycle (DFS)");

    Edge two[] = {{0, 1}, {1, 0}};
    CHECK(topo_kahn(2, 2, two, order) == 0, "a 2-cycle is a cycle (Kahn)");
    CHECK(topo_dfs(2, 2, two, order) == 0, "a 2-cycle is a cycle (DFS)");

    /* ---------------------------------------------------------------- */
    /* Example 3: longest path with weights                              */
    /*   weights on e1: 3, 2, 4, 1, 5, 2, 6, 2                           */
    /* ---------------------------------------------------------------- */
    int w1[] = {3, 2, 4, 1, 5, 2, 6, 2};
    int dist[7];
    int want_dist[] = {0, 3, 2, 7, 12, 5, 14};

    CHECK(dag_longest_path(7, m1, e1, w1, 0, dist) == 1,
          "longest path: the project DAG is a DAG");
    for (int v = 0; v < 7; v++)
        CHECK(dist[v] == want_dist[v], "longest path distance from 0");

    /* From vertex 2, vertices 0, 1 and 5 are unreachable. */
    int d2[7];
    CHECK(dag_longest_path(7, m1, e1, w1, 2, d2) == 1, "longest path from 2");
    CHECK(d2[2] == 0, "dist[2] = 0");
    CHECK(d2[3] == 1, "dist[3] = 1 from 2->3");
    CHECK(d2[4] == 6, "dist[4] = 6 via 2->3->4");
    CHECK(d2[6] == 8, "dist[6] = 8 via 2->3->4->6");
    CHECK(d2[0] == INT_MIN && d2[1] == INT_MIN && d2[5] == INT_MIN,
          "unreachable vertices stay at INT_MIN");

    int w2[] = {3, 2, 4, 1, 5, 2, 6, 2, 9};
    CHECK(dag_longest_path(7, m2, e2, w2, 0, dist) == 0,
          "longest path refuses a cyclic graph");

    /* ---------------------------------------------------------------- */
    /* Example 4: union--find on seven elements                          */
    /* ---------------------------------------------------------------- */
    UnionFind *uf = uf_create(7);
    CHECK(uf != NULL, "uf_create(7) is not NULL");
    CHECK(uf_components_count(uf) == 0, "a fresh structure is empty");

    for (int x = 0; x < 7; x++)
        CHECK(uf_make_set(uf, x) == 1, "make_set activates x");
    CHECK(uf_components_count(uf) == 7, "seven singletons");

    CHECK(uf_union(uf, 0, 1) == 1, "union 0-1");
    CHECK(uf_components_count(uf) == 6, "six sets after 0-1");
    CHECK(uf_union(uf, 2, 3) == 1, "union 2-3");
    CHECK(uf_union(uf, 1, 2) == 1, "union 1-2 merges the two pairs");
    CHECK(uf_components_count(uf) == 4, "four sets after the first merge");
    CHECK(uf_connected(uf, 0, 3) == 1, "0 and 3 are now connected");
    CHECK(uf_union(uf, 4, 5) == 1, "union 4-5");
    CHECK(uf_components_count(uf) == 3, "three sets");
    CHECK(uf_union(uf, 0, 3) == 0, "a repeat union changes nothing");
    CHECK(uf_components_count(uf) == 3, "the count did not move");
    CHECK(uf_union(uf, 5, 6) == 1, "union 5-6");
    CHECK(uf_union(uf, 0, 6) == 1, "union 0-6 joins the last two sets");
    CHECK(uf_components_count(uf) == 1, "one set remains");
    CHECK(uf_find(uf, 3) == uf_find(uf, 6), "find(3) == find(6)");
    CHECK(uf_find(uf, 7) == -1, "find of an inactive element is -1");
    CHECK(uf_make_set(uf, 3) == 0, "make_set on an active element is 0");
    uf_free(uf);

    /* ---------------------------------------------------------------- */
    /* Example 5: empty and single-vertex graphs                         */
    /* ---------------------------------------------------------------- */
    CHECK(topo_kahn(0, 0, NULL, NULL) == 1, "the empty graph has an empty order");
    CHECK(topo_dfs(0, 0, NULL, NULL) == 1, "the empty graph has an empty order (DFS)");
    CHECK(dag_longest_path(0, 0, NULL, NULL, 0, NULL) == -1,
          "the empty graph has no valid source");

    Edge none[1] = {{0, 0}};   /* never read: m is 0 */
    CHECK(topo_kahn(1, 0, none, order) == 1, "a single vertex has an order");
    CHECK(topo_dfs(1, 0, none, order) == 1, "a single vertex has an order (DFS)");
    CHECK(order[0] == 0, "the order is just 0");
    int one[1];
    CHECK(dag_longest_path(1, 0, none, NULL, 0, one) == 1, "longest path on K1");
    CHECK(one[0] == 0, "dist[0] = 0");

    UnionFind *empty = uf_create(0);
    CHECK(empty != NULL, "uf_create(0) is legal");
    CHECK(uf_components_count(empty) == 0, "the empty partition has no set");
    CHECK(uf_make_set(empty, 0) == -1, "cap 0 has no element 0");
    uf_free(empty);

    /* ---------------------------------------------------------------- */
    /* Example 6: invalid arguments are rejected with -1                 */
    /* ---------------------------------------------------------------- */
    CHECK(topo_kahn(-1, 0, NULL, NULL) == -1, "negative n is rejected");
    CHECK(topo_dfs(3, 1, NULL, order) == -1, "m > 0 with NULL edges is rejected");
    Edge bad[] = {{0, 3}};
    CHECK(topo_kahn(3, 1, bad, order) == -1, "an out-of-range head is rejected");
    CHECK(topo_dfs(3, 1, bad, order) == -1, "an out-of-range head is rejected (DFS)");
    CHECK(dag_longest_path(7, m1, e1, w1, 7, dist) == -1, "src == n is rejected");
    CHECK(dag_longest_path(7, m1, e1, NULL, 0, dist) == -1,
          "m > 0 with NULL weights is rejected");
    CHECK(uf_create(-1) == NULL, "uf_create(-1) is NULL");
    CHECK(uf_find(NULL, 0) == -1, "find on NULL is -1");
    CHECK(uf_union(NULL, 0, 1) == -1, "union on NULL is -1");
    CHECK(uf_connected(NULL, 0, 1) == 0, "connected on NULL is 0");
    CHECK(uf_components_count(NULL) == 0, "components on NULL is 0");
    uf_free(NULL);

    printf("%d checks, %d failure(s)\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
