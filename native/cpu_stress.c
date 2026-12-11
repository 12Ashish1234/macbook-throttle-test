#include <math.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static volatile sig_atomic_t running = 1;

static void handle_sig(int sig) {
    (void)sig;
    running = 0;
}

static void *worker(void *arg) {
    int id = *(int *)arg;
    volatile double a = 1.000001 + (double)id * 0.001;
    volatile double b = 1.000003;
    volatile double c = 0.999997;

    while (running) {
        for (int i = 0; i < 50000; i++) {
            a = a * b + c;
            b = b * c + 0.000001;
            if (a > 1e6) a = 1.000001;
            if (b > 1e6) b = 1.000003;
        }
        a = sin(a) + cos(b) + 1.5;
    }
    return NULL;
}

int main(int argc, char **argv) {
    int threads = 4;
    if (argc > 1) {
        threads = atoi(argv[1]);
        if (threads < 1) threads = 1;
        if (threads > 128) threads = 128;
    }

    signal(SIGTERM, handle_sig);
    signal(SIGINT, handle_sig);

    pthread_t *tids = calloc((size_t)threads, sizeof(pthread_t));
    int *ids = calloc((size_t)threads, sizeof(int));
    for (int i = 0; i < threads; i++) {
        ids[i] = i;
        pthread_create(&tids[i], NULL, worker, &ids[i]);
    }

    while (running) {
        usleep(100000);
    }

    for (int i = 0; i < threads; i++) {
        pthread_join(tids[i], NULL);
    }
    free(tids);
    free(ids);
    return 0;
}
