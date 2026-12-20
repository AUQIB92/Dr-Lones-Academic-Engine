#include <stdio.h>
int main(void) {
    int m, s;
    if (scanf("%d %d", &m, &s) != 2) return 1;
    printf("Probe sequence:");
    int idx = s, last = s;
    for (int i = 0; i < 5; i++) {
        printf(" %d", idx);
        last = idx;
        idx = (idx + 1) % m;
    }
    printf("\nLast slot: %d\n", last);
    return 0;
}
