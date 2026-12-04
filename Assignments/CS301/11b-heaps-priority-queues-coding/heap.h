/*
 * heap.h -- the contract for Coding Assignment 11b (binary heaps and
 * priority queues), the instructor-supplied lab exercise for Week 11b.
 *
 * This header is given to you; do NOT change it. Your job is to provide the
 * functions below in heap.c (start from starter_heap.c).
 *
 * THE STRUCTURE. A 0-based array-backed min-heap, exactly as the deck draws
 * it: item[0..n-1] is the complete binary tree in level order, so the parent
 * of index i is (i-1)/2 and its children are 2i+1 and 2i+2. The invariant is
 * local: for every i with a child, item[i].key <= item[child].key.
 *
 * KEYS AND IDS. Every element is a pair (key, id).
 *   - key is the priority the heap orders by; equal keys are allowed and
 *     coexist (the heap is a multiset, not a set).
 *   - id is a handle the caller chooses, in 0 .. cap-1. It never changes and
 *     is what change_key takes. The heap stores pos[id] = the index of that
 *     id in item[], or -1 when the id is absent, so change_key costs
 *     O(log n) instead of scanning. pos[] is part of the representation and
 *     the tests check it: you must update it on every move.
 *
 * CAPACITY. cap is both the maximum number of elements and the size of the
 * id space: ids are the integers 0 .. cap-1, and at most cap of them can be
 * present at once. heap_build assigns id = i to keys[i] (0 <= i < n).
 *
 * FAILURE. Every function that can fail returns 0 and leaves the heap
 * unchanged; it returns 1 on success. Query functions treat a NULL heap as
 * empty. heap_init leaves the struct zeroed on failure, so heap_free is
 * always safe to call.
 *
 * COST CONTRACT (worst case; the assignment PDF prices each one):
 *   heap_peek          O(1)        read item[0]
 *   heap_size          O(1)
 *   heap_contains      O(1)        one pos[] lookup
 *   heap_insert        O(log n)    append, then sift up
 *   heap_extract_min   O(log n)    save root, move last, sift down
 *   heap_change_key    O(log n)    one sift, via pos[] -- never a scan
 *   heap_build         Theta(n)    bottom-up, from n/2 - 1 down to 0
 *   heap_reset         O(n)        clear pos[] for the present ids only
 *   heap_topk          O(n log k)  time, O(k) extra space
 *
 * The deck's C is at Slides/CS301/11b-heaps-priority-queues.tex: the index
 * formulas and the array picture (Section 1), the heap rule (Section 2),
 * sift-up/sift-down and change-key (Section 3), the linear build (Section 4),
 * and top-k (Section 6, "Top-k: A Heap of Size k").
 */

#ifndef HEAP_H
#define HEAP_H

#include <stddef.h>

/* One element of the heap: a priority and the caller's handle for it. */
typedef struct {
    int key;   /* priority; the heap orders by this */
    int id;    /* handle in 0 .. cap-1; fixed for the element's lifetime */
} HeapEntry;

/*
 * The heap. The three fields item, n and cap are the array picture from the
 * deck; pos is the change-key map. Read them freely in tests -- never write
 * them from outside heap.c.
 */
typedef struct {
    HeapEntry *item;   /* item[0..n-1]: the complete tree in level order */
    size_t     n;      /* number of elements currently stored */
    size_t     cap;    /* allocated capacity; also the id space 0..cap-1 */
    int       *pos;    /* pos[id] = index of id in item[], or -1 if absent */
} Heap;

/*
 * Initialise an empty heap able to hold up to cap elements with ids
 * 0 .. cap-1. Allocates item[] and pos[], and sets every pos[] entry to -1.
 * Returns 1 on success, 0 if h is NULL, cap is 0, cap exceeds INT_MAX, or
 * allocation fails. On failure the struct is left zeroed.
 */
int heap_init(Heap *h, size_t cap);

/* Release item[] and pos[] and zero the struct. NULL-safe. */
void heap_free(Heap *h);

/*
 * Empty the heap without releasing storage, so the capacity and the id space
 * stay usable. Sets every present id's pos[] entry to -1 and n to 0.
 * Returns 1 on success, 0 if h is NULL or was never initialised.
 */
int heap_reset(Heap *h);

/*
 * Build a heap in Theta(n) from keys[0..n-1] by the bottom-up method:
 * place the keys in level order with id = i, then sift down every internal
 * node from n/2 - 1 down to 0. Any previous contents are discarded.
 * Returns 1 on success; 0 if h is NULL, n > h->cap, or keys is NULL with
 * n > 0 (in which case the heap is left unchanged).
 */
int heap_build(Heap *h, const int *keys, size_t n);

/*
 * Insert the element (key, id). Returns 1 on success; 0 if h is NULL, the
 * heap is full, id is outside 0 .. cap-1, or id is already present.
 */
int heap_insert(Heap *h, int id, int key);

/*
 * Copy the minimum's key and id into *key and *id (either pointer may be
 * NULL to ignore it) and return 1, or return 0 if the heap is empty.
 * Nothing moves: this is the O(1) operation a heap exists for.
 */
int heap_peek(const Heap *h, int *key, int *id);

/*
 * Remove the minimum, copy its key and id into *key and *id (either may be
 * NULL), and return 1; return 0 if the heap is empty. Moves the last element
 * into the root and sifts it down with the SMALLER child each time.
 */
int heap_extract_min(Heap *h, int *key, int *id);

/*
 * Change the key of the element whose id is `id` to new_key, then repair the
 * invariant in one direction: sift up if the key fell, sift down if it rose,
 * do nothing if it is unchanged. Uses pos[id] to find the element in O(1), so
 * the whole operation is O(log n). Returns 1 on success, 0 if h is NULL, id
 * is outside 0 .. cap-1, or id is absent.
 */
int heap_change_key(Heap *h, int id, int new_key);

/* 1 if id is present, else 0. O(1): one pos[] lookup. NULL-safe. */
int heap_contains(const Heap *h, int id);

/* Number of elements stored; 0 for a NULL heap. */
size_t heap_size(const Heap *h);

/*
 * The k largest values of stream[0..n-1], written to out in nondecreasing
 * order; returns how many were written, which is min(k, n). Uses a min-heap
 * of size k as the gatekeeper, so the cost is O(n log k) time and O(k) extra
 * space, and the stream is not modified. Nothing is written and 0 is
 * returned if stream or out is NULL, n is 0, or k is 0.
 */
size_t heap_topk(const int *stream, size_t n, size_t k, int *out);

#endif /* HEAP_H */
