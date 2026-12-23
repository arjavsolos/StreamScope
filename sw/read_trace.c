// Linux UIO map 0, little-endian ARM. One exclusive reader/controller.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <signal.h>
#include <time.h>
#include <unistd.h>

enum { MAP_BYTES = 4096 };

static void mapping_fault(int sig) {
    static const char msg[] = "Trace mapping became unavailable\n";
    (void)sig;
    ssize_t ignored = write(STDERR_FILENO, msg, sizeof(msg)-1);
    (void)ignored;
    _exit(1);
}

static int map_attribute(dev_t device, const char *name, unsigned long long *value) {
    char path[128];
    int n = snprintf(path, sizeof(path), "/sys/dev/char/%u:%u/maps/map0/%s",
                     major(device), minor(device), name);
    if (n < 0 || (size_t)n >= sizeof(path)) return 0;
    FILE *attr = fopen(path, "r");
    if (!attr) return 0;
    int ok = fscanf(attr, "%llx", value) == 1;
    fclose(attr);
    return ok;
}

static int valid_map(int fd) {
    struct stat st;
    if (fstat(fd, &st)) return 0;
    // Regular files are supported for replaying simulated register maps.
    if (S_ISREG(st.st_mode)) return st.st_size >= MAP_BYTES;
    unsigned long long size, offset;
    return S_ISCHR(st.st_mode) &&
           map_attribute(st.st_rdev, "size", &size) && size >= MAP_BYTES &&
           map_attribute(st.st_rdev, "offset", &offset) && offset == 0;
}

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
        if ((reg[1] & 1u) || reg[2] != 0) {
            fprintf(stderr, "Capture already triggered. Read or arm before manual trigger.\n");
            return 1;
        }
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
    if (!strcmp(action, "manual") && (status & 14u)) {
        fprintf(stderr, "Automatic fault won the manual trigger race. Use read.\n");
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
    if (!valid_map(fd)) {
        fprintf(stderr, "Expected aligned UIO map 0 or a register image of at least 4096 bytes\n");
        close(fd);
        return 1;
    }
    struct sigaction handler = {0};
    handler.sa_handler = mapping_fault;
    sigemptyset(&handler.sa_mask);
    if (sigaction(SIGBUS, &handler, NULL)) {
        perror("sigaction");
        close(fd);
        return 1;
    }
    void *base=mmap(NULL,MAP_BYTES,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    close(fd);
    if (base==MAP_FAILED) { perror("mmap"); return 1; }
    int rc=capture(base,argv[2]);
    munmap(base,MAP_BYTES);
    return rc;
}
