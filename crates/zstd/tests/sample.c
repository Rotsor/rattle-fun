// A sampling profiler for `bench.py --profile`: `sample INPUT PROG [ARGS...]` runs PROG with INPUT
// as standard input and /dev/null as standard output, stops it every 100 us with SIGSTOP, and
// prints its instruction pointer each time, in hex, relative to the address where PROG is loaded
// (so that `nm PROG` names the function). It uses ptrace, so it needs no privileges beyond
// tracing its own child.
#define _GNU_SOURCE
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/user.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc < 3) {
        fprintf(stderr, "usage: sample INPUT PROG [ARGS...]\n");
        return 2;
    }
    pid_t pid = fork();
    if (pid == 0) {
        int in = open(argv[1], O_RDONLY), out = open("/dev/null", O_WRONLY);
        if (in < 0 || out < 0) _exit(127);
        dup2(in, 0);
        dup2(out, 1);
        ptrace(PTRACE_TRACEME, 0, 0, 0);
        execv(argv[2], argv + 2);
        _exit(127);
    }
    int st;
    waitpid(pid, &st, 0);  // stopped at exec
    // the load address: the first mapping of the program's file
    char maps[64];
    sprintf(maps, "/proc/%d/maps", pid);
    FILE *m = fopen(maps, "r");
    unsigned long base = 0;
    char line[4096];
    const char *slash = strrchr(argv[2], '/');
    const char *name = slash ? slash + 1 : argv[2];
    while (m && fgets(line, sizeof line, m)) {
        if (strstr(line, argv[2]) || strstr(line, name)) {
            base = strtoul(line, 0, 16);
            break;
        }
    }
    if (m) fclose(m);
    ptrace(PTRACE_CONT, pid, 0, 0);
    struct timespec ts = {0, 100000};
    for (;;) {
        nanosleep(&ts, 0);
        if (kill(pid, SIGSTOP) != 0) break;
        if (waitpid(pid, &st, 0) < 0 || WIFEXITED(st) || WIFSIGNALED(st)) break;
        if (WIFSTOPPED(st) && WSTOPSIG(st) == SIGSTOP) {
            struct user_regs_struct r;
            ptrace(PTRACE_GETREGS, pid, 0, &r);
            printf("%llx\n", (unsigned long long)(r.rip - base));
            ptrace(PTRACE_CONT, pid, 0, 0);
        } else if (WIFSTOPPED(st)) {
            ptrace(PTRACE_CONT, pid, 0, WSTOPSIG(st));
        }
    }
    return 0;
}
