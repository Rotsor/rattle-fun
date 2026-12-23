// `zloop LEVEL REPS FILE`: libzstd's ZSTD_compress on the file, REPS times in this process, one after
// the other; or, with `d` for the level, ZSTD_decompress on a frame that says its size. It prints the time of all of them in nanoseconds on standard error and the last frame on
// standard output, as `loop/src/main.rt` does with our `compress_level`. For `tune.py`.
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

size_t ZSTD_compressBound(size_t srcSize);
size_t ZSTD_compress(void *dst, size_t dstCapacity, const void *src, size_t srcSize, int level);
size_t ZSTD_decompress(void *dst, size_t dstCapacity, const void *src, size_t srcSize);
unsigned long long ZSTD_getFrameContentSize(const void *src, size_t srcSize);
unsigned ZSTD_isError(size_t code);

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    int d = argv[1][0] == 'd', level = atoi(argv[1]);
    long reps = atol(argv[2]);
    FILE *f = fopen(argv[3], "rb");
    if (!f || fseek(f, 0, SEEK_END)) return 1;
    size_t n = ftell(f);
    rewind(f);
    char *in = aligned_alloc(4096, (n / 4096 + 1) * 4096);
    if (fread(in, 1, n, f) != n) return 1;
    size_t bound = d ? ZSTD_getFrameContentSize(in, n) : ZSTD_compressBound(n), k = 0;
    char *out = 0;
    struct timespec a, b;
    clock_gettime(CLOCK_MONOTONIC, &a);
    for (long i = 0; i < reps; i++) {
        // a new output each time, as `compress_level` returns one
        char *next = malloc(bound);
        k = d ? ZSTD_decompress(next, bound, in, n) : ZSTD_compress(next, bound, in, n, level);
        if (ZSTD_isError(k)) return 1;
        free(out);
        out = next;
    }
    clock_gettime(CLOCK_MONOTONIC, &b);
    fwrite(out, 1, k, stdout);
    fprintf(stderr, "%lld\n", (b.tv_sec - a.tv_sec) * 1000000000LL + b.tv_nsec - a.tv_nsec);
    return 0;
}
