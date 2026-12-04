/*
 * starter_heap.c -- copy this file to heap.c and implement heap.h.
 *
 * All twenty stubs below compile but fail every test. Work in this order:
 *   1. heap_init / heap_free / heap_reset / heap_size / heap_contains,
 *   2. heap_peek, then heap_insert (append + sift up),
 *   3. heap_extract_min (move the last element to the root, sift down with
 *      the SMALLER child),
 *   4. heap_change_key (read pos[id], then one sift in the right direction),
 *   5. heap_build (bottom-up: sift down from n/2 - 1 down to 0),
 *   6. heap_topk (a separate min-heap of size k).
 *
 * You may add static helper functions above the ones you fill in. Do not
 * change heap.h. In particular, every swap must update BOTH item[] and
 * pos[], or change-key will write to the wrong slot.
 */

#include "heap.h"

#include <stdlib.h>

int heap_init(Heap *h, size_t cap) {
    /* TODO: allocate item[] and pos[], set every pos[] entry to -1. */
    (void)h;
    (void)cap;
    return 0;
}

void heap_free(Heap *h) {
    /* TODO: release both arrays and zero the struct. NULL-safe. */
    (void)h;
}

int heap_reset(Heap *h) {
    /* TODO: clear pos[] for the present ids only, then set n = 0. */
    (void)h;
    return 0;
}

int heap_build(Heap *h, const int *keys, size_t n) {
    /* TODO: check n <= cap, load id = i, then sift down from n/2 - 1. */
    (void)h;
    (void)keys;
    (void)n;
    return 0;
}

int heap_insert(Heap *h, int id, int key) {
    /* TODO: reject a full heap, a bad id, or an id already present. */
    (void)h;
    (void)id;
    (void)key;
    return 0;
}

int heap_peek(const Heap *h, int *key, int *id) {
    /* TODO: O(1). Nothing moves. */
    (void)h;
    (void)key;
    (void)id;
    return 0;
}

int heap_extract_min(Heap *h, int *key, int *id) {
    /* TODO: save the root, move the last element up, sift it down. */
    (void)h;
    (void)key;
    (void)id;
    return 0;
}

int heap_change_key(Heap *h, int id, int new_key) {
    /* TODO: find the element with pos[id]; sift up if the key fell, down if
       it rose. Never scan the array for the id. */
    (void)h;
    (void)id;
    (void)new_key;
    return 0;
}

int heap_contains(const Heap *h, int id) {
    /* TODO: one pos[] lookup, with the bounds check. */
    (void)h;
    (void)id;
    return 0;
}

size_t heap_size(const Heap *h) {
    /* TODO */
    (void)h;
    return 0;
}

size_t heap_topk(const int *stream, size_t n, size_t k, int *out) {
    /* TODO: keep the k largest seen so far in a min-heap of size k; the root
       is the weakest member and the only element ever evicted. Write the
       answer to out in nondecreasing order and return min(k, n). */
    (void)stream;
    (void)n;
    (void)k;
    (void)out;
    return 0;
}
