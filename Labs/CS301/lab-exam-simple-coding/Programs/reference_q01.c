#include <stdio.h>
int main(void) {
    int n, a[100], s = 0;
    if (scanf("%d", &n) != 1) return 1;
    for (int i = 0; i < n; i++) { scanf("%d", &a[i]); s += a[i]; }
    printf("Sum: %d\n", s);
    printf("Average: %d\n", s / n);
    return 0;
}
