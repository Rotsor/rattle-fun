// `zfilter LEVEL < input > output`: libzstd's ZSTD_compress at LEVEL, from standard input to
// standard output, so that `bench.py` times libzstd as a process, as it times our `compress`.
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

size_t ZSTD_compressBound(size_t srcSize);
size_t ZSTD_compress(void *dst, size_t dstCapacity, const void *src, size_t srcSize, int level);
unsigned ZSTD_isError(size_t code);

int main(int argc, char **argv) {
    size_t cap = 1 << 20, n = 0;
    char *in = malloc(cap);
    ssize_t r;
    while ((r = read(0, in + n, cap - n)) > 0) {
        n += r;
        if (n == cap) {
            cap *= 2;
            in = realloc(in, cap);
        }
    }
    size_t bound = ZSTD_compressBound(n);
    char *out = malloc(bound);
    size_t k = ZSTD_compress(out, bound, in, n, argc > 1 ? atoi(argv[1]) : 3);
    if (ZSTD_isError(k)) return 1;
    return fwrite(out, 1, k, stdout) == k ? 0 : 1;
}
