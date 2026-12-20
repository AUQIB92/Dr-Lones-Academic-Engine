#include <stdio.h>
#define MAXM 100
int main(void) {
    int m, n;
    if (scanf("%d", &m) != 1 || m < 1 || m > MAXM) return 1;
    if (scanf("%d", &n) != 1) return 1;
    int tab[MAXM]; char used[MAXM] = {0}; int coll = 0, empty = 0;
    for (int i = 0; i < n; i++) {
        int k; scanf("%d", &k);
        int idx = ((k % m) + m) % m;
        if (used[idx]) coll++;
        while (used[idx]) idx = (idx + 1) % m;
        tab[idx] = k; used[idx] = 1;
    }
    printf("Table:\n");
    for (int i = 0; i < m; i++) {
        if (used[i]) printf("%d: %d\n", i, tab[i]);
        else { printf("%d: -\n", i); empty++; }
    }
    printf("Collisions: %d\n", coll);
    printf("Empty slots: %d\n", empty);
    return 0;
}
