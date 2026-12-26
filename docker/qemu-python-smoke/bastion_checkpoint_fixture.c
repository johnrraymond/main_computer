/* BA07B1 deterministic guest fixture.
 * Holds a 128 MiB volatile buffer it never serializes; recovery must
 * occur through VM restoration. Protocol over the virtio-serial bridge:
 *   INIT   -> READY digest=<sha256-ish fnv> counter=<n> pid=<pid>
 *   MUTATE -> MUTATED digest=... counter=...
 *   DIGEST -> STATE digest=... counter=... fd=<open fd state>
 * Digest is FNV-1a 64 over the volatile buffer plus counter and PRNG
 * state; it identifies state, it is not a security hash.
 */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define BUFFER_BYTES (128u * 1024u * 1024u)
#define BLOCK_BYTES (1024u * 1024u)

static unsigned char *buffer;
static uint64_t counter;
static uint64_t prng_state;
static int held_fd = -1;

static uint64_t next_random(void) {
    prng_state ^= prng_state << 13;
    prng_state ^= prng_state >> 7;
    prng_state ^= prng_state << 17;
    return prng_state;
}

static void fill_block(unsigned block, uint64_t seed) {
    uint64_t state = seed ^ (0x9e3779b97f4a7c15ULL * (block + 1));
    unsigned char *p = buffer + (size_t)block * BLOCK_BYTES;
    for (unsigned i = 0; i < BLOCK_BYTES; i++) {
        state ^= state << 13; state ^= state >> 7; state ^= state << 17;
        p[i] = (unsigned char)(state >> 32);
    }
}

static uint64_t digest(void) {
    uint64_t hash = 1469598103934665603ULL;
    for (size_t i = 0; i < BUFFER_BYTES; i += 4096) {
        hash ^= buffer[i];
        hash *= 1099511628211ULL;
    }
    hash ^= counter; hash *= 1099511628211ULL;
    hash ^= prng_state; hash *= 1099511628211ULL;
    return hash;
}

static int nested_depth(int depth) {
    volatile unsigned char frame[256];
    frame[0] = (unsigned char)depth;
    if (depth <= 0) return frame[0];
    return nested_depth(depth - 1) + frame[0];
}

static void report(const char *label) {
    char fd_state = '?';
    if (held_fd >= 0) {
        off_t pos = lseek(held_fd, 0, SEEK_CUR);
        fd_state = pos >= 0 ? 'o' : 'x';
    }
    printf("%s digest=%016llx counter=%llu pid=%d fd=%c stack=%d\n",
           label, (unsigned long long)digest(),
           (unsigned long long)counter, (int)getpid(), fd_state,
           nested_depth(8));
    fflush(stdout);
}

int main(void) {
    buffer = malloc(BUFFER_BYTES);
    if (!buffer) return 2;
    prng_state = 0x123456789abcdefULL;
    for (unsigned b = 0; b < BUFFER_BYTES / BLOCK_BYTES; b++)
        fill_block(b, 0xba07b1ULL);
    counter = 1;
    held_fd = open("/proc/self/status", O_RDONLY);
    if (held_fd >= 0) (void)lseek(held_fd, 16, SEEK_SET);
    report("READY");
    char line[128];
    while (fgets(line, sizeof(line), stdin)) {
        if (strncmp(line, "MUTATE", 6) == 0) {
            fill_block(17, next_random());
            fill_block(83, next_random());
            counter += 1000;
            report("MUTATED");
        } else if (strncmp(line, "BENCHPY", 7) == 0) {
            /* Same Python loop the host twiddle runs: 20M iterations.
             * Host times BENCHPY->PYBENCHED for guest-vs-local ratio. */
            int rc = system(
              "python3 -c \""
              "state=0x9e3779b97f4a7c15\n"
              "for _ in range(20000000):\n"
              " state^=(state<<13)&0xFFFFFFFFFFFFFFFF\n"
              " state^=state>>7\n"
              " state^=(state<<17)&0xFFFFFFFFFFFFFFFF\n"
              " state=(state*1099511628211)&0xFFFFFFFFFFFFFFFF\n"
              "print('PYBENCHED digest=%016x counter=20000000 pid=0 fd=o stack=0'%state)"
              "\"");
            if (rc != 0) {
                printf("PYBENCHED digest=0000000000000000 counter=0 pid=0 fd=x stack=0\n");
                fflush(stdout);
            }
        } else if (strncmp(line, "BENCH", 5) == 0) {
            /* Fixed CPU work phase: 2e9 xorshift-multiply iterations.
             * Host times BENCH->BENCHED; checksum proves work done. */
            uint64_t state = 0x9e3779b97f4a7c15ULL;
            for (uint64_t i = 0; i < 2000000000ULL; i++) {
                state ^= state << 13; state ^= state >> 7;
                state ^= state << 17; state *= 1099511628211ULL;
            }
            printf("BENCHED digest=%016llx counter=%llu pid=%d fd=o stack=0\n",
                   (unsigned long long)state,
                   (unsigned long long)2000000000ULL, (int)getpid());
            fflush(stdout);
        } else if (strncmp(line, "DIGEST", 6) == 0) {
            report("STATE");
        } else if (strncmp(line, "QUIT", 4) == 0) {
            return 0;
        }
    }
    return 0;
}
