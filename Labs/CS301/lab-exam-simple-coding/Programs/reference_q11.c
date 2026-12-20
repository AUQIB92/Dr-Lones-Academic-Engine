#include <stdio.h>
int main(void) {
    int n, m, a[100], b[100];
    if (scanf("%d %d", &n, &m) != 2) return 1;
    for (int i = 0; i < n; i++) scanf("%d", &a[i]);
    for (int i = 0; i < m; i++) scanf("%d", &b[i]);
    int i = 0, j = 0;
    printf("Merged:");
    while (i < n && j < m) printf(" %d", a[i] < b[j] ? a[i++] : b[j++]);
    while (i < n) printf(" %d", a[i++]);
    while (j < m) printf(" %d", b[j++]);
    int la = a[n - 1], lb = b[m - 1];
    printf("\nLargest: %d\n", la > lb ? la : lb);
    return 0;
}
