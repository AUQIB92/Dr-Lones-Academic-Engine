#include <stdio.h>
#include <stdlib.h>
typedef struct N { int d; struct N *l, *r; } N;
static N *ins(N *r, int x) {
    if (!r) { N *w = malloc(sizeof *w); w->d = x; w->l = w->r = NULL; return w; }
    if (x < r->d) r->l = ins(r->l, x);
    else if (x > r->d) r->r = ins(r->r, x);
    return r;
}
static void fr(N *r) { if (r) { fr(r->l); fr(r->r); free(r); } }
static N *build(void) {
    int n; if (scanf("%d", &n) != 1) return NULL;
    N *root = NULL;
    for (int i = 0; i < n; i++) { int x; scanf("%d", &x); root = ins(root, x); }
    return root;
}
static int leaves(N *r) {
    if (!r) return 0;
    if (!r->l && !r->r) return 1;
    return leaves(r->l) + leaves(r->r);
}
static int cnt(N *r) { return r ? 1 + cnt(r->l) + cnt(r->r) : 0; }
int main(void) {
    N *root = build();
    printf("Leaves: %d\n", leaves(root));
    printf("Nodes: %d\n", cnt(root));
    fr(root); return 0;
}
