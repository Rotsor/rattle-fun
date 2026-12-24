// `zdecode < frame > output`: libzstd's ZSTD_decompress as a process, for `final.py`. It reads and writes as `zprocess.c`
// does, for the reasons given there. The frame has to say its size, as all of ours and of `ZSTD_compress` do.
#define _GNU_SOURCE
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

size_t ZSTD_decompress(void *dst, size_t dstCapacity, const void *src, size_t srcSize);
unsigned long long ZSTD_getFrameContentSize(const void *src, size_t srcSize);
unsigned ZSTD_isError(size_t code);

enum { ROOM = 1 << 18, LEAST_GROWTH = 1 << 28 };

int main(void) {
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
    unsigned long long size = ZSTD_getFrameContentSize(in, n);
    if (size > 1ull << 40) return 1;  // unknown, or an error
    char *out = malloc(size + 1);
    size_t k = ZSTD_decompress(out, size, in, n);
    if (ZSTD_isError(k)) return 1;
    for (size_t at = 0; at < k;) {
        ssize_t w = write(1, out + at, k - at);
        if (w < 0) return 1;
        at += w;
    }
    return 0;
}
