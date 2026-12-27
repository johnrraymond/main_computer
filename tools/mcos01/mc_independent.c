/* MCOS01I independent producer: triple buffer, latest-frame publication.
   Producer never waits for consumer; consumer may be slow, killed, restarted.
   Simulation progression (produced) measured separately from presentation. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "main_computer_guest.h"
#define W 320
#define H 240
#define BUFFERS 3
#define RUN_MS 8000
typedef struct { uint32_t sequence, checksum; uint32_t pixels[W*H]; } Frame;
typedef struct {
    volatile LONG latest;      /* index of latest complete frame, -1 none */
    volatile LONG reading;     /* index consumer is reading, -1 none */
    volatile LONG produced;    /* simulation progression */
    Frame frames[BUFFERS];
} Triple;
static uint32_t cksum(const Frame *f) {
    uint32_t h = 2166136261u; int i;
    h = (h ^ f->sequence) * 16777619u;
    for (i = 0; i < W*H; i += 131) h = (h ^ f->pixels[i]) * 16777619u;
    return h;
}
static char g_name[256];
static int producer(void) {
    MC_ResourceHandle *h; Triple *t; uint32_t seq = 0; DWORD start;
    if (MC_CreateResource(g_name, sizeof(Triple), &h) != MC_OK) {
        printf("FAIL MCOS01I producer create\n"); return 1;
    }
    if (MC_MapResource(h, 0, (void **)&t) != MC_OK) return 1;
    memset(t, 0, sizeof(*t)); t->latest = -1; t->reading = -1;
    start = GetTickCount();
    while (GetTickCount() - start < RUN_MS) {
        LONG idx = (LONG)(seq % BUFFERS); Frame *f; int i;
        if (idx == t->reading) idx = (idx + 1) % BUFFERS; /* never overwrite reading */
        if (idx == t->reading) { Sleep(1); continue; }
        f = &t->frames[idx]; seq++;
        for (i = 0; i < W*H; i++) f->pixels[i] = 0xff000000u | (seq & 0xffffffu);
        f->sequence = seq; f->checksum = cksum(f);
        MemoryBarrier();
        InterlockedExchange(&t->latest, idx);
        InterlockedExchange(&t->produced, (LONG)seq);
        MC_PublishResource(h);
        Sleep(8); /* ~120 Hz simulation clock, independent of consumer */
    }
    printf("PASS MCOS01I PRODUCER produced=%lu\n", (unsigned long)seq);
    fflush(stdout);
    Sleep(2000); /* keep resource alive for restarted consumer */
    MC_UnmapResource(h, t); MC_DestroyResource(h); return 0;
}
static int consumer(int slow_ms, int run_ms) {
    MC_ResourceHandle *h = NULL; const Triple *t; int tries, rc = MC_ERR_NOT_FOUND;
    uint32_t seen = 0, presented = 0, dropped = 0, last = 0; DWORD start;
    for (tries = 0; tries < 3000 && rc != MC_OK; tries++) {
        rc = MC_OpenResource(g_name, 0, &h); if (rc != MC_OK) Sleep(10);
    }
    if (rc != MC_OK || MC_MapResource(h, 0, (void **)&t) != MC_OK) {
        printf("FAIL MCOS01I consumer open\n"); return 1;
    }
    start = GetTickCount();
    while (GetTickCount() - start < (DWORD)run_ms) {
        LONG idx;
        if (MC_AcquireResource(h, 200) != MC_OK) continue;
        idx = t->latest; if (idx < 0) continue;
        InterlockedExchange((volatile LONG *)&t->reading, idx);
        MemoryBarrier();
        if (t->frames[idx].checksum != cksum(&t->frames[idx])) {
            printf("FAIL MCOS01I torn frame seq=%lu\n",
                   (unsigned long)t->frames[idx].sequence); return 1;
        }
        seen = t->frames[idx].sequence;
        if (last && seen > last + 1) dropped += seen - last - 1;
        last = seen; presented++;
        InterlockedExchange((volatile LONG *)&t->reading, -1);
        MC_ReleaseResource(h);
        Sleep(slow_ms); /* deliberately slow presentation clock */
    }
    printf("PASS MCOS01I CONSUMER presented=%lu dropped=%lu last=%lu produced=%ld\n",
           (unsigned long)presented, (unsigned long)dropped,
           (unsigned long)last, (long)t->produced);
    fflush(stdout);
    MC_UnmapResource(h, (void *)t); MC_DestroyResource(h); return 0;
}
int main(int argc, char **argv) {
    char exe[MAX_PATH], cmd[1024];
    STARTUPINFOA si; PROCESS_INFORMATION pi; HANDLE prod;
    DWORD code = 0; int failures = 0;
    snprintf(g_name, sizeof(g_name), "Local\\MCOS01I-%lu",
             (unsigned long)GetCurrentProcessId());
    if (argc >= 2 && strcmp(argv[1], "producer") == 0) {
        GetEnvironmentVariableA("MC_IND_NAME", g_name, sizeof(g_name));
        return producer();
    }
    if (argc == 4 && strcmp(argv[1], "consumer") == 0) {
        GetEnvironmentVariableA("MC_IND_NAME", g_name, sizeof(g_name));
        return consumer(atoi(argv[2]), atoi(argv[3]));
    }
    printf("MCOS01I BEGIN name=%s run_ms=%d\n", g_name, RUN_MS); fflush(stdout);
    SetEnvironmentVariableA("MC_IND_NAME", g_name);
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    snprintf(cmd, sizeof(cmd), "\"%s\" producer", exe);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return 1;
    CloseHandle(pi.hThread); prod = pi.hProcess;
    /* slow consumer 50ms/frame for 3s: producer must outrun it, frames drop */
    snprintf(cmd, sizeof(cmd), "\"%s\" consumer 50 3000", exe);
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return 1;
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess, 30000);
    GetExitCodeProcess(pi.hProcess, &code);
    if (code != 0) { printf("FAIL MCOS01I slow consumer exit=%lu\n", (unsigned long)code); failures++; }
    CloseHandle(pi.hProcess);
    /* consumer killed mid-run: producer must not stall or die */
    snprintf(cmd, sizeof(cmd), "\"%s\" consumer 5 60000", exe);
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return 1;
    CloseHandle(pi.hThread);
    Sleep(1500);
    TerminateProcess(pi.hProcess, 9);
    WaitForSingleObject(pi.hProcess, 5000);
    CloseHandle(pi.hProcess);
    printf("MCOS01I consumer killed, producer continues\n"); fflush(stdout);
    /* restarted consumer rebinds to same resource, sees latest frames */
    snprintf(cmd, sizeof(cmd), "\"%s\" consumer 20 2500", exe);
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return 1;
    CloseHandle(pi.hThread);
    WaitForSingleObject(pi.hProcess, 30000);
    GetExitCodeProcess(pi.hProcess, &code);
    if (code != 0) { printf("FAIL MCOS01I restarted consumer exit=%lu\n", (unsigned long)code); failures++; }
    CloseHandle(pi.hProcess);
    WaitForSingleObject(prod, 30000);
    GetExitCodeProcess(prod, &code);
    if (code != 0) { printf("FAIL MCOS01I producer exit=%lu\n", (unsigned long)code); failures++; }
    CloseHandle(prod);
    if (failures) { printf("MCOS01I FAIL\n"); return 1; }
    printf("MCOS01I PASS\n"); return 0;
}
