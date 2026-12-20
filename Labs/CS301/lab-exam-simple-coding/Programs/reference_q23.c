#include <stdio.h>
#define MAXM 100
int main(void) {
    int m, n;
    if (scanf("%d", &m) != 1 || m < 1 || m > MAXM) return 1;
    if (scanf("%d", &n) != 1) return 1;
    int b[MAXM][100], c[MAXM] = {0};
    for (int i = 0; i < n; i++) {
        int k; scanf("%d", &k);
        int idx = ((k % m) + m) % m;
        b[idx][c[idx]++] = k;
    }
    int longest = 0;
    for (int i = 0; i < m; i++) {
        printf("%d:", i);
        if (c[i] == 0) printf(" -");
        for (int j = 0; j < c[i]; j++) printf(" %d", b[i][j]);
        printf("\n");
        if (c[i] > longest) longest = c[i];
    }
    printf("Longest chain: %d\n", longest);
    return 0;
}
