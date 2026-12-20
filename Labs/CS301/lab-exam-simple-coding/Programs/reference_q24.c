#include <stdio.h>
#define MAXM 100
int main(void) {
    int m, n;
    if (scanf("%d", &m) != 1 || m < 1 || m > MAXM) return 1;
    if (scanf("%d", &n) != 1) return 1;
    int tab[MAXM]; char used[MAXM] = {0};
    for (int i = 0; i < n; i++) {
        int k; scanf("%d", &k);
        int idx = ((k % m) + m) % m;
        while (used[idx]) idx = (idx + 1) % m;
        tab[idx] = k; used[idx] = 1;
    }
    int key; scanf("%d", &key);
    int idx = ((key % m) + m) % m, probes = 0;
    for (int p = 0; p < m; p++) {
        probes++;
        if (!used[idx]) break;
        if (tab[idx] == key) {
            printf("Found at slot %d\n", idx);
            printf("Probes: %d\n", probes);
            return 0;
        }
        idx = (idx + 1) % m;
    }
    printf("Not found\n");
    printf("Probes: %d\n", probes);
    return 0;
}
