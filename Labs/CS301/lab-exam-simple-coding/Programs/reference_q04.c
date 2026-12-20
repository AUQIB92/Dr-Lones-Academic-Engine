#include <stdio.h>
#define CAP 10
int main(void) {
    int q[CAP], front = 0, rear = -1, n, last = 0;
    if (scanf("%d", &n) != 1) return 1;
    for (int i = 0; i < n; i++) {
        int x; scanf("%d", &x);
        rear = (rear + 1) % CAP; q[rear] = x;
    }
    printf("Dequeued:");
    for (int i = 0; i < n; i++) {
        last = q[front];
        printf(" %d", last);
        front = (front + 1) % CAP;
    }
    printf("\nLast dequeued: %d\n", last);
    return 0;
}
