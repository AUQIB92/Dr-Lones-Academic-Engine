#include <stdio.h>
int main(void) {
    int a[100], n;
    if (scanf("%d", &n) != 1) return 1;
    for (int i = 0; i < n; i++) scanf("%d", &a[i]);
    printf("Root: %d\n", a[0]);
    printf("Left child: %d\n", a[1]);
    printf("Right child: %d\n", a[2]);
    printf("Sum: %d\n", a[0] + a[1] + a[2]);
    return 0;
}
