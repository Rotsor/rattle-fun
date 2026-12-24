// `zprocess LEVEL < input > output`: libzstd's ZSTD_compress as a process, for `tune.py` and
// `bench.py`. It reads and
// writes just as our `compress` does (zlib's `cli` crate): into pages of its own, which grow by 256 MB
// that aren't touched until they are filled, with a read of all the room at once, and one write.
// `zfilter.c`, which `bench.py` used before, reads into a buffer from `malloc` that it doubles. That takes 2 ms
// more on 8 MB of input than our program's reading, mostly since the kernel copies more slowly to an
// address that isn't a page's start, and that has nothing to do with compressing.
#define _GNU_SOURCE
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

size_t ZSTD_compressBound(size_t srcSize);
size_t ZSTD_compress(void *dst, size_t dstCapacity, const void *src, size_t srcSize, int level);
unsigned ZSTD_isError(size_t code);

enum { ROOM = 1 << 18, LEAST_GROWTH = 1 << 28 };

int main(int argc, char **argv) {
    size_t cap = 2 * ROOM, n = 0;
    char *in = mmap(0, cap, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (in == MAP_FAILED) return 1;
    for (;;) {
        if (cap - n < ROOM) {
            size_t more = n > LEAST_GROWTH ? n : LEAST_GROWTH;
            in = mremap(in, cap, cap + more, MREMAP_MAYMOVE);
            if (in == MAP_FAILED) return 1;
            cap += more;
        }
        ssize_t r = read(0, in + n, cap - n);
        if (r < 0) return 1;
        if (r == 0) break;
        n += r;
    }
    size_t bound = ZSTD_compressBound(n);
    char *out = malloc(bound);
    size_t k = ZSTD_compress(out, bound, in, n, argc > 1 ? atoi(argv[1]) : 3);
    if (ZSTD_isError(k)) return 1;
    for (size_t at = 0; at < k;) {
        ssize_t w = write(1, out + at, k - at);
        if (w < 0) return 1;
        at += w;
    }
    return 0;
}
