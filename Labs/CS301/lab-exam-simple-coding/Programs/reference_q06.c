#include <stdio.h>
#include <stdlib.h>
typedef struct N { int d; struct N *nx; } N;
int main(void) {
    int n;
    if (scanf("%d", &n) != 1) return 1;
    N *h = NULL, *t = NULL;
    for (int i = 0; i < n; i++) {
        int x; scanf("%d", &x);
        N *w = malloc(sizeof *w);
        w->d = x; w->nx = NULL;
        if (!h) h = t = w; else { t->nx = w; t = w; }
    }
    printf("List:");
    int c = 0;
    for (N *p = h; p; p = p->nx) { printf(" %d", p->d); c++; }
    printf("\nCount: %d\n", c);
    while (h) { N *x = h->nx; free(h); h = x; }
    return 0;
}
