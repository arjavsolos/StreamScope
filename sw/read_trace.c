// Linux UIO map 0, little-endian ARM. One exclusive reader/controller.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

static int capture(volatile uint32_t *reg, const char *action) {
    if (reg[0] != 0x53535431u) {
        fprintf(stderr, "Unexpected trace IP ID\n");
        return 1;
    }
    uint32_t demo = reg[1] & 16;
    if (!strcmp(action,"arm")) {
        reg[0]=1;
        return 0;
    } else if (!strcmp(action,"manual")) {
        reg[0]=2;
    } else if (!strcmp(action,"demo")) {
        if (!demo) {
            fprintf(stderr,"Demo source disabled\n");
            return 1;
        }
        reg[0]=13;
    } else if (strcmp(action,"read")) {
        return 2;
    }
    struct timespec pause = {0,1000000};
    for (int i=0; i<2000 && !(reg[1]&1); ++i) nanosleep(&pause,NULL);
    uint32_t status=reg[1], cycle=reg[2], post=reg[3], n=status>>8;
    if (!(status&1) || n>256 || n<=post || !cycle) {
        fprintf(stderr,"No complete trace. Check arm, trigger and clock.\n");
        return 1;
    }
    uint32_t data[256], flags[256];
    for (unsigned i=0; i<n; ++i) {
        data[i]=reg[512+2*i];
        flags[i]=reg[513+2*i];
    }
    if (reg[1]!=status || reg[2]!=cycle) return 1;
    printf("{\"simulated\":false,\"demo\":%s,\"cycle\":%u,\"cause\":%u,\"post\":%u,\"samples\":[",
           demo?"true":"false",cycle,(status>>1)&7,post);
    for (unsigned i=0; i<n; ++i)
        printf("%s[%u,%u]",i?",":"",data[i],flags[i]);
    puts("]}");
    return fflush(stdout)!=0 || ferror(stdout);
}

int main(int argc,char **argv) {
    if (argc!=3) {
        fprintf(stderr,"Usage: read_trace /dev/uioN arm|manual|demo|read\n");
        return 2;
    }
    int fd=open(argv[1],O_RDWR|O_SYNC);
    if (fd<0) { perror("open"); return 1; }
    void *base=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    close(fd);
    if (base==MAP_FAILED) { perror("mmap"); return 1; }
    int rc=capture(base,argv[2]);
    munmap(base,4096);
    return rc;
}
