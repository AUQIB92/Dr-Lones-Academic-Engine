#include <stdio.h>
int main(void) {
    char w[100], st[100];
    if (scanf("%99s", w) != 1) return 1;
    int top = -1, len = 0;
    for (int i = 0; w[i]; i++) { st[++top] = w[i]; len++; }
    printf("Reverse: ");
    while (top >= 0) putchar(st[top--]);
    printf("\nLength: %d\n", len);
    return 0;
}
