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
    N *t = root; while (t->l) t = t->l;
    printf("Smallest: %d\n", t->d);
    t = root; while (t->r) t = t->r;
    printf("Largest: %d\n", t->d);
    printf("Root: %d\n", root->d);
    fr(root); return 0;
}
