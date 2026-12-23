/* rkmem: read or write one 32-bit hardware register through /dev/mem.
   usage: rkmem ADDR          -> print the register
          rkmem ADDR VALUE    -> print, write VALUE as one 32-bit store, print again */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc < 2 || argc > 3) { fprintf(stderr, "usage: rkmem ADDR [VALUE]\n"); return 2; }
    unsigned long a = strtoul(argv[1], 0, 0);
    if (a & 3) { fprintf(stderr, "address must be 4-byte aligned\n"); return 2; }
    int wr = (argc == 3);
    int fd = open("/dev/mem", (wr ? O_RDWR : O_RDONLY) | O_SYNC);
    if (fd < 0) { perror("/dev/mem"); return 1; }
    long pg = sysconf(_SC_PAGESIZE);
    unsigned long base = a & ~(unsigned long)(pg - 1);
    void *m = mmap(0, pg, PROT_READ | (wr ? PROT_WRITE : 0), MAP_SHARED, fd, base);
    if (m == MAP_FAILED) { perror("mmap"); return 1; }
    volatile uint32_t *r = (volatile uint32_t *)((char *)m + (a - base));
    if (wr) {
        uint32_t v = (uint32_t)strtoul(argv[2], 0, 0);
        printf("0x%08lx before: 0x%08x\n", a, *r);
        *r = v;
        __sync_synchronize();
        printf("0x%08lx wrote:  0x%08x\n", a, v);
    }
    printf("0x%08lx = 0x%08x\n", a, *r);
    return 0;
}
