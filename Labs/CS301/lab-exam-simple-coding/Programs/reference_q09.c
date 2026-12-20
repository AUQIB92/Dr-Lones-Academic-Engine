#include <stdio.h>
int main(void) {
    int n, a[100];
    if (scanf("%d", &n) != 1) return 1;
    for (int i = 0; i < n; i++) scanf("%d", &a[i]);
    int k; scanf("%d", &k);
    int comp = 0;
    for (int i = 0; i < n; i++) {
        comp++;
        if (a[i] == k) {
            printf("Found at position %d\n", i + 1);
            printf("Comparisons: %d\n", comp);
            return 0;
        }
    }
    printf("Not found\n");
    printf("Comparisons: %d\n", comp);
    return 0;
}
