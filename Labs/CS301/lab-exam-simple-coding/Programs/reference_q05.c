#include <stdio.h>
static int fact(int n) { return n <= 1 ? 1 : n * fact(n - 1); }
int main(void) {
    int n;
    if (scanf("%d", &n) != 1) return 1;
    printf("Factorial: %d\n", fact(n));
    printf("Factorials:");
    int f = 1;
    for (int i = 1; i <= n; i++) { f *= i; printf(" %d", f); }
    printf("\n");
    return 0;
}
