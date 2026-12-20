#include <stdio.h>
#include <stdlib.h>
typedef struct N { int d; struct N *pv, *nx; } N;
int main(void) {
    int n;
    if (scanf("%d", &n) != 1) return 1;
    N *h = NULL, *t = NULL;
    for (int i = 0; i < n; i++) {
        int x; scanf("%d", &x);
        N *w = malloc(sizeof *w);
        w->d = x; w->nx = NULL; w->pv = t;
        if (!h) h = w; else t->nx = w;
        t = w;
    }
    printf("Forward:");
    int c = 0;
    for (N *p = h; p; p = p->nx) { printf(" %d", p->d); c++; }
    printf("\nBackward:");
    for (N *p = t; p; p = p->pv) printf(" %d", p->d);
    printf("\nCount: %d\n", c);
    while (h) { N *x = h->nx; free(h); h = x; }
    return 0;
}
