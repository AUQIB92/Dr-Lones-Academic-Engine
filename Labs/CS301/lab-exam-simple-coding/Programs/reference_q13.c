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
int main(void) {
    N *root = build();
    int k; scanf("%d", &k);
    N *t = root;
    while (t && t->d != k) t = (k < t->d) ? t->l : t->r;
    printf(t ? "Found\n" : "Not found\n");
    t = root; while (t->l) t = t->l;
    printf("Smallest: %d\n", t->d);
    fr(root); return 0;
}
