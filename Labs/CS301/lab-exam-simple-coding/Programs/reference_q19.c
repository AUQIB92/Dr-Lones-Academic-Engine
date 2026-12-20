#include <stdio.h>
int main(void) {
    int h[100], sz = 0, n;
    if (scanf("%d", &n) != 1) return 1;
    for (int i = 0; i < n; i++) {
        scanf("%d", &h[sz]);
        int j = sz++;
        while (j > 0 && h[(j - 1) / 2] < h[j]) {
            int t = h[j]; h[j] = h[(j - 1) / 2]; h[(j - 1) / 2] = t;
            j = (j - 1) / 2;
        }
    }
    printf("Heap:");
    for (int i = 0; i < sz; i++) printf(" %d", h[i]);
    printf("\nMaximum: %d\n", h[0]);
    return 0;
}
