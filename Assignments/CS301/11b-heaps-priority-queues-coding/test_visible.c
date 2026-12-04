/*
 * test_visible.c -- the worked examples from the problem statement.
 * These are the tests you can run yourself; the hidden suite is larger.
 *
 * Build:
 *   gcc -std=c11 -Wall -Wextra -Werror -o test_visible test_visible.c heap.c
 *   ./test_visible
 */

#include "heap.h"

#include <stdio.h>
#include <string.h>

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

/* The heap order: every parent is <= both of its children. */
static int order_ok(const Heap *h) {
    if (h->item == NULL && h->n > 0) return 0;
    for (size_t i = 0; i < h->n; i++) {
        size_t l = 2 * i + 1;
        size_t r = l + 1;
        if (l < h->n && h->item[i].key > h->item[l].key) return 0;
        if (r < h->n && h->item[i].key > h->item[r].key) return 0;
    }
    return 1;
}

/* pos[] is the inverse of item[]: pos[id] = index, and nothing stale. */
static int map_ok(const Heap *h) {
    if (h->pos == NULL) return h->n == 0 && h->cap == 0;
    for (size_t i = 0; i < h->n; i++) {
        int id = h->item[i].id;
        if (id < 0 || (size_t)id >= h->cap) return 0;
        if (h->pos[id] != (int)i) return 0;
    }
    for (size_t id = 0; id < h->cap; id++) {
        if (h->pos[id] == -1) continue;
        if ((size_t)h->pos[id] >= h->n) return 0;
        if (h->item[h->pos[id]].id != (int)id) return 0;
    }
    return 1;
}

static void check_entries(const Heap *h, const int *keys, const int *ids,
                          size_t n, const char *msg) {
    checks++;
    if (h->item == NULL && n > 0) {
        failures++;
        printf("FAIL: %s (no storage)\n", msg);
        return;
    }
    int ok = (h->n == n);
    for (size_t i = 0; ok && i < n; i++) {
        if (h->item[i].key != keys[i] || h->item[i].id != ids[i]) ok = 0;
    }
    if (!ok) {
        failures++;
        printf("FAIL %s:%d: %s\n  got: ", __FILE__, __LINE__, msg);
        for (size_t i = 0; i < h->n; i++)
            printf("(%d,%d) ", h->item[i].key, h->item[i].id);
        printf("\n  want: ");
        for (size_t i = 0; i < n; i++) printf("(%d,%d) ", keys[i], ids[i]);
        printf("\n");
    }
}

static void check_pos(const Heap *h, const int *want, size_t cap,
                      const char *msg) {
    checks++;
    if (h->pos == NULL) {
        failures++;
        printf("FAIL: %s (no pos[] storage)\n", msg);
        return;
    }
    int ok = 1;
    for (size_t id = 0; id < cap; id++)
        if (h->pos[id] != want[id]) ok = 0;
    if (!ok) {
        failures++;
        printf("FAIL %s:%d: %s\n  got pos:  ", __FILE__, __LINE__, msg);
        for (size_t id = 0; id < cap; id++) printf("%d ", h->pos[id]);
        printf("\n  want pos: ");
        for (size_t id = 0; id < cap; id++) printf("%d ", want[id]);
        printf("\n");
    }
}

static void check_int(const int *got, const int *want, size_t n,
                      const char *msg) {
    checks++;
    int ok = 1;
    for (size_t i = 0; i < n; i++)
        if (got[i] != want[i]) ok = 0;
    if (!ok) {
        failures++;
        printf("FAIL %s:%d: %s\n  got: ", __FILE__, __LINE__, msg);
        for (size_t i = 0; i < n; i++) printf("%d ", got[i]);
        printf("\n  want: ");
        for (size_t i = 0; i < n; i++) printf("%d ", want[i]);
        printf("\n");
    }
}

int main(void) {
    Heap h;
    int key = 0, id = 0;

    memset(&h, 0, sizeof h);
    if (!heap_init(&h, 8)) {
        printf("FAIL: heap_init(8) returned 0\n");
        return 1;
    }

    /* ---- Example 5a: the empty heap ------------------------------- */
    CHECK(heap_size(&h) == 0, "empty size");
    CHECK(heap_peek(&h, &key, &id) == 0, "peek on empty");
    CHECK(heap_extract_min(&h, &key, &id) == 0, "extract on empty");
    CHECK(heap_contains(&h, 0) == 0, "contains on empty");
    CHECK(heap_change_key(&h, 0, 1) == 0, "change-key on empty");
    CHECK(order_ok(&h) && map_ok(&h), "empty heap is valid");

    /* ---- Example 1: seven inserts --------------------------------- */
    /* ids 0..6 carry keys 14, 6, 21, 3, 9, 17, 1. */
    int ex_keys[] = {14, 6, 21, 3, 9, 17, 1};
    for (int i = 0; i < 7; i++) {
        CHECK(heap_insert(&h, i, ex_keys[i]) == 1, "insert returns 1");
        CHECK(heap_size(&h) == (size_t)(i + 1), "size grows by one");
        CHECK(order_ok(&h), "invariant after insert");
        CHECK(heap_peek(&h, &key, &id) == 1, "peek after insert");
    }

    int ex1_keys[] = {1, 6, 3, 14, 9, 21, 17};
    int ex1_ids[]  = {6, 1, 3, 0, 4, 2, 5};
    int ex1_pos[]  = {3, 1, 5, 2, 4, 6, 0};
    check_entries(&h, ex1_keys, ex1_ids, 7, "array after Example 1");
    check_pos(&h, ex1_pos, 7, "pos[] after Example 1");
    CHECK(heap_peek(&h, &key, &id) == 1 && key == 1 && id == 6,
          "minimum is key 1, id 6");
    CHECK(heap_contains(&h, 6) == 1 && heap_contains(&h, 7) == 0,
          "contains on a present and an absent id");

    /* Insert the new minimum, then extract it: the array must come back. */
    CHECK(heap_insert(&h, 7, 0) == 1, "insert the new minimum");
    CHECK(heap_peek(&h, &key, &id) == 1 && key == 0 && id == 7,
          "new minimum at the root");
    CHECK(heap_extract_min(&h, &key, &id) == 1, "extract the new minimum");
    CHECK(key == 0 && id == 7, "extract returns the inserted pair");
    check_entries(&h, ex1_keys, ex1_ids, 7, "round trip restores the array");
    check_pos(&h, ex1_pos, 7, "round trip restores pos[]");

    /* ---- Example 2: two extract-mins ------------------------------ */
    CHECK(heap_extract_min(&h, &key, &id) == 1 && key == 1 && id == 6,
          "first extract returns 1");
    int ex2a_keys[] = {3, 6, 17, 14, 9, 21};
    int ex2a_ids[]  = {3, 1, 5, 0, 4, 2};
    check_entries(&h, ex2a_keys, ex2a_ids, 6, "array after one extract");

    CHECK(heap_extract_min(&h, &key, &id) == 1 && key == 3 && id == 3,
          "second extract returns 3");
    int ex2b_keys[] = {6, 9, 17, 14, 21};
    int ex2b_ids[]  = {1, 4, 5, 0, 2};
    check_entries(&h, ex2b_keys, ex2b_ids, 5, "array after two extracts");
    CHECK(heap_extract_min(&h, &key, &id) == 1 && key == 6 && id == 1,
          "third extract returns 6");
    CHECK(order_ok(&h) && map_ok(&h), "valid after three extracts");

    /* ---- Example 3: bottom-up build, then change-key -------------- */
    CHECK(heap_build(&h, ex_keys, 7) == 1, "build returns 1");
    int b_keys[] = {1, 3, 14, 6, 9, 17, 21};
    int b_ids[]  = {6, 3, 0, 1, 4, 5, 2};
    int b_pos[]  = {2, 3, 6, 1, 4, 5, 0};
    check_entries(&h, b_keys, b_ids, 7, "array after heap_build");
    check_pos(&h, b_pos, 7, "pos[] after heap_build");
    CHECK(order_ok(&h), "build produces a heap");
    CHECK(heap_size(&h) == 7, "build size");

    /* Decrease id 2 (key 21, deep) to 2: it climbs to the root. */
    CHECK(heap_change_key(&h, 2, 2) == 1, "change-key down the key");
    int c1_keys[] = {1, 3, 2, 6, 9, 17, 14};
    int c1_ids[]  = {6, 3, 2, 1, 4, 5, 0};
    check_entries(&h, c1_keys, c1_ids, 7, "array after the decrease");
    CHECK(order_ok(&h) && map_ok(&h), "valid after the decrease");

    /* Increase id 6 (now the root) to 30: it sinks to the last slot. */
    CHECK(heap_change_key(&h, 6, 30) == 1, "change-key up the key");
    int c2_keys[] = {2, 3, 14, 6, 9, 17, 30};
    int c2_ids[]  = {2, 3, 0, 1, 4, 5, 6};
    check_entries(&h, c2_keys, c2_ids, 7, "array after the increase");
    CHECK(order_ok(&h) && map_ok(&h), "valid after the increase");
    CHECK(heap_peek(&h, &key, &id) == 1 && key == 2 && id == 2,
          "new minimum after both changes");
    CHECK(heap_change_key(&h, 4, -100) == 1, "a third change, a large drop");
    CHECK(heap_peek(&h, &key, &id) == 1 && key == -100 && id == 4,
          "the fall to -100 climbs to the root");
    CHECK(order_ok(&h) && map_ok(&h), "valid after the third change");

    /* ---- Example 4: top-k ----------------------------------------- */
    int stream[] = {7, 15, 2, 11, 24, 6, 18, 9};
    int out[8];
    int want4[] = {11, 15, 18, 24};
    CHECK(heap_topk(stream, 8, 4, out) == 4, "topk(4) count");
    check_int(out, want4, 4, "topk(4) values");

    int wantall[] = {2, 6, 7, 9, 11, 15, 18, 24};
    CHECK(heap_topk(stream, 8, 8, out) == 8, "topk(8) count");
    check_int(out, wantall, 8, "topk(8) is fully sorted");
    CHECK(heap_topk(stream, 8, 10, out) == 8, "k > n returns n");
    check_int(out, wantall, 8, "k > n returns every value");
    CHECK(heap_topk(stream, 8, 0, out) == 0, "k = 0 returns 0");
    CHECK(heap_topk(stream, 0, 3, out) == 0, "n = 0 returns 0");
    CHECK(heap_topk(stream, 8, 1, out) == 1 && out[0] == 24,
          "k = 1 returns the maximum");

    /* ---- Example 5b: single element and duplicates ---------------- */
    CHECK(heap_reset(&h) == 1, "reset returns 1");
    CHECK(heap_size(&h) == 0, "reset empties the heap");
    CHECK(heap_contains(&h, 6) == 0, "reset clears pos[]");

    CHECK(heap_insert(&h, 3, 42) == 1, "insert one element");
    CHECK(heap_size(&h) == 1, "size 1");
    CHECK(heap_peek(&h, &key, &id) == 1 && key == 42 && id == 3,
          "single-element peek");
    CHECK(heap_extract_min(&h, &key, &id) == 1 && key == 42 && id == 3,
          "single-element extract");
    CHECK(heap_size(&h) == 0 && heap_extract_min(&h, &key, &id) == 0,
          "single-element extract empties the heap");

    for (int i = 0; i < 5; i++)
        CHECK(heap_insert(&h, i, 4) == 1, "insert a duplicate");
    CHECK(heap_size(&h) == 5 && order_ok(&h) && map_ok(&h),
          "five equal keys are a valid heap");
    int sum = 0;
    for (int i = 0; i < 5; i++) {
        CHECK(heap_extract_min(&h, &key, &id) == 1 && key == 4,
              "every duplicate comes out with key 4");
        sum += id;
    }
    CHECK(sum == 0 + 1 + 2 + 3 + 4, "all five duplicate ids come out once");
    CHECK(heap_size(&h) == 0 && heap_extract_min(&h, &key, &id) == 0,
          "duplicates all extracted");

    /* ---- Error handling ------------------------------------------- */
    CHECK(heap_insert(&h, 0, 1) == 1, "insert for the error cases");
    CHECK(heap_insert(&h, 0, 2) == 0, "duplicate id is rejected");
    CHECK(heap_insert(&h, -1, 2) == 0, "negative id is rejected");
    CHECK(heap_insert(&h, 8, 2) == 0, "id == cap is rejected");
    CHECK(heap_change_key(&h, 7, 1) == 0, "change-key on an absent id");
    int big[9] = {1, 2, 3, 4, 5, 6, 7, 8, 9};
    CHECK(heap_size(&h) == 1, "still one element");
    CHECK(heap_build(&h, big, 9) == 0, "build with n > cap is rejected");
    CHECK(heap_size(&h) == 1, "a rejected build leaves the heap unchanged");
    CHECK(heap_build(&h, big, 0) == 1, "build with n = 0 succeeds");
    CHECK(heap_size(&h) == 0, "build with n = 0 is empty");

    CHECK(heap_reset(&h) == 1, "reset before filling");
    for (int i = 0; i < 8; i++) CHECK(heap_insert(&h, i, 100 + i) == 1,
                                      "fill the heap");
    CHECK(heap_size(&h) == 8, "the heap is full");
    CHECK(heap_insert(&h, 7, 5) == 0, "insert into a full heap is rejected");

    heap_free(&h);
    CHECK(heap_size(&h) == 0 && h.item == NULL && h.pos == NULL,
          "free zeroes the struct");
    CHECK(heap_reset(&h) == 0, "reset on a freed heap returns 0");

    /* ---- NULL safety ---------------------------------------------- */
    CHECK(heap_size(NULL) == 0, "NULL size");
    CHECK(heap_peek(NULL, &key, &id) == 0, "NULL peek");
    CHECK(heap_extract_min(NULL, &key, &id) == 0, "NULL extract");
    CHECK(heap_contains(NULL, 0) == 0, "NULL contains");
    CHECK(heap_change_key(NULL, 0, 1) == 0, "NULL change-key");
    CHECK(heap_insert(NULL, 0, 1) == 0, "NULL insert");
    CHECK(heap_init(NULL, 4) == 0, "NULL init");
    CHECK(heap_init(&h, 0) == 0, "zero capacity is rejected");
    heap_free(&h);
    heap_free(NULL);
    CHECK(heap_topk(NULL, 3, 1, out) == 0, "NULL stream");
    CHECK(heap_topk(stream, 3, 1, NULL) == 0, "NULL out");

    printf("%d checks, %d failure(s)\n", checks, failures);
    return failures == 0 ? 0 : 1;
}
