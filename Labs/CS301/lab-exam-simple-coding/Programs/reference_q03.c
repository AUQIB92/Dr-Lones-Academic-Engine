#include <stdio.h>
int main(void) {
    char tok[16]; int st[100], top = -1, ops = 0;
    while (scanf("%15s", tok) == 1) {
        if (tok[0] >= '0' && tok[0] <= '9' && tok[1] == '\0') {
            st[++top] = tok[0] - '0';
        } else {
            int b = st[top--], a = st[top--], r = 0; ops++;
            if (tok[0] == '+') r = a + b;
            else if (tok[0] == '-') r = a - b;
            else if (tok[0] == '*') r = a * b;
            else if (tok[0] == '/') r = a / b;
            st[++top] = r;
        }
    }
    printf("Result: %d\n", st[top]);
    printf("Operations: %d\n", ops);
    return 0;
}
