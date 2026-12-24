// `zloop LEVEL PASSES FILE...`: libzstd's ZSTD_compress on the files, one after the other in this
// process, and all of them PASSES times. It prints each file's least time in nanoseconds on standard
// error, a line each, and the frames of the last pass on standard output, as `loop/src/main.rt` does
// with our `compress_level`. With `d` for the level, it decompresses frames that say their size. For
// `tune.py`.
#include <limits.h>
#include <malloc.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

size_t ZSTD_compressBound(size_t srcSize);
size_t ZSTD_compress(void *dst, size_t dstCapacity, const void *src, size_t srcSize, int level);
size_t ZSTD_decompress(void *dst, size_t dstCapacity, const void *src, size_t srcSize);
unsigned long long ZSTD_getFrameContentSize(const void *src, size_t srcSize);
unsigned ZSTD_isError(size_t code);

int main(int argc, char **argv) {
    if (argc < 4) return 2;
    // Keep freed memory for the next compression, as Rattle's allocator does. By default glibc gives
    // large blocks back to the kernel, and libzstd would pay for fresh pages every time.
    mallopt(M_MMAP_MAX, 0);
    mallopt(M_TRIM_THRESHOLD, 1 << 30);
    int d = argv[1][0] == 'd', level = atoi(argv[1]), files = argc - 3;
    long passes = atol(argv[2]);
    char **in = calloc(files, sizeof *in);
    size_t *size = calloc(files, sizeof *size);
    long long *least = calloc(files, sizeof *least);
    for (int i = 0; i < files; i++) {
        FILE *f = fopen(argv[3 + i], "rb");
        if (!f || fseek(f, 0, SEEK_END)) return 1;
        size[i] = ftell(f);
        rewind(f);
        in[i] = aligned_alloc(4096, (size[i] / 4096 + 1) * 4096);
        if (fread(in[i], 1, size[i], f) != size[i]) return 1;
        fclose(f);
        least[i] = LLONG_MAX;
    }
    for (long pass = 0; pass < passes; pass++)
        for (int i = 0; i < files; i++) {
            struct timespec a, b;
            clock_gettime(CLOCK_MONOTONIC, &a);
            // a new output each time, as `compress_level` returns one
            size_t bound = d ? ZSTD_getFrameContentSize(in[i], size[i]) : ZSTD_compressBound(size[i]);
            char *out = malloc(bound);
            size_t k = d ? ZSTD_decompress(out, bound, in[i], size[i]) : ZSTD_compress(out, bound, in[i], size[i], level);
            clock_gettime(CLOCK_MONOTONIC, &b);
            if (ZSTD_isError(k)) return 1;
            long long t = (b.tv_sec - a.tv_sec) * 1000000000LL + b.tv_nsec - a.tv_nsec;
            if (t < least[i]) least[i] = t;
            if (pass + 1 == passes) fwrite(out, 1, k, stdout);
            free(out);
        }
    for (int i = 0; i < files; i++) fprintf(stderr, "%lld\n", least[i]);
    return 0;
}
