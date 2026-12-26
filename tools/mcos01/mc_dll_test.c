/* MCOS01F DLL boundary test: producer/consumer through main_computer_guest.dll */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "main_computer_guest.h"
#define FRAMES 100
typedef struct { uint32_t sequence; uint32_t checksum; unsigned char payload[256]; } Frame;
static uint32_t cksum(const Frame *f) {
    uint32_t h = 2166136261u; int i;
    h = (h ^ f->sequence) * 16777619u;
    for (i = 0; i < 256; i++) h = (h ^ f->payload[i]) * 16777619u;
    return h;
}
static char g_name[256];
static int producer(void) {
    MC_ResourceHandle *h; Frame *f; int seq, rc;
    rc = MC_CreateResource(g_name, sizeof(Frame), &h);
    if (rc != MC_OK) { printf("FAIL DLL producer create rc=%d\n", rc); return 1; }
    rc = MC_MapResource(h, 0, (void **)&f);
    if (rc != MC_OK) { printf("FAIL DLL producer map rc=%d\n", rc); return 1; }
    for (seq = 1; seq <= FRAMES; seq++) {
        int i;
        if (MC_WaitReleaseResource(h, 30000) != MC_OK) return 1;
        f->sequence = (uint32_t)seq;
        for (i = 0; i < 256; i++) f->payload[i] = (unsigned char)(seq + i);
        f->checksum = cksum(f);
        if (MC_PublishResource(h) != MC_OK) return 1;
    }
    if (MC_WaitReleaseResource(h, 30000) != MC_OK) return 1;
    printf("PASS DLL PRODUCER frames=%d\n", FRAMES); fflush(stdout);
    MC_UnmapResource(h, f); MC_DestroyResource(h); return 0;
}
static int consumer(void) {
    MC_ResourceHandle *h = NULL; const Frame *f; int seq, rc = MC_ERR_NOT_FOUND, tries;
    for (tries = 0; tries < 3000 && rc != MC_OK; tries++) {
        rc = MC_OpenResource(g_name, 1, &h); if (rc != MC_OK) Sleep(10);
    }
    if (rc != MC_OK) { printf("FAIL DLL consumer open rc=%d\n", rc); return 1; }
    rc = MC_MapResource(h, 1, (void **)&f);
    if (rc != MC_OK) { printf("FAIL DLL consumer map rc=%d\n", rc); return 1; }
    for (seq = 1; seq <= FRAMES; seq++) {
        if (MC_AcquireResource(h, 30000) != MC_OK) {
            printf("FAIL DLL consumer acquire seq=%d\n", seq); return 1;
        }
        if (f->sequence != (uint32_t)seq || f->checksum != cksum(f)) {
            printf("FAIL DLL consumer verify seq=%d got=%lu\n", seq,
                   (unsigned long)f->sequence); return 1;
        }
        if (MC_ReleaseResource(h) != MC_OK) return 1;
    }
    printf("PASS DLL CONSUMER frames=%d\n", FRAMES); fflush(stdout);
    MC_UnmapResource(h, (void *)f); MC_DestroyResource(h); return 0;
}
int main(int argc, char **argv) {
    char exe[MAX_PATH], cmd[1024];
    STARTUPINFOA si; PROCESS_INFORMATION pi[2]; HANDLE hs[2];
    const char *roles[2] = {"producer", "consumer"}; int i, failures = 0;
    snprintf(g_name, sizeof(g_name), "Local\\MCOS01F-%lu",
             (unsigned long)GetCurrentProcessId());
    if (argc == 2 && strcmp(argv[1], "producer") == 0) {
        /* name passed via environment from parent */
        GetEnvironmentVariableA("MC_DLL_NAME", g_name, sizeof(g_name));
        return producer();
    }
    if (argc == 2 && strcmp(argv[1], "consumer") == 0) {
        GetEnvironmentVariableA("MC_DLL_NAME", g_name, sizeof(g_name));
        return consumer();
    }
    printf("MCOS01F BEGIN abi=%lu name=%s\n",
           (unsigned long)MC_AbiVersion(), g_name); fflush(stdout);
    if (MC_AbiVersion() != MC_GUEST_ABI_VERSION) return 1;
    SetEnvironmentVariableA("MC_DLL_NAME", g_name);
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    for (i = 0; i < 2; i++) {
        memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
        snprintf(cmd, sizeof(cmd), "\"%s\" %s", exe, roles[i]);
        if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi[i])) {
            printf("FAIL DLL spawn %s\n", roles[i]); return 1;
        }
        CloseHandle(pi[i].hThread); hs[i] = pi[i].hProcess;
    }
    if (WaitForMultipleObjects(2, hs, TRUE, 30000) == WAIT_TIMEOUT) {
        printf("FAIL DLL timeout\n"); failures++;
        TerminateProcess(hs[0], 2); TerminateProcess(hs[1], 2);
    }
    for (i = 0; i < 2; i++) {
        DWORD code = 0; GetExitCodeProcess(hs[i], &code);
        if (code != 0) { printf("FAIL DLL child %s exit=%lu\n", roles[i], (unsigned long)code); failures++; }
        CloseHandle(hs[i]);
    }
    if (failures) { printf("MCOS01F FAIL\n"); return 1; }
    printf("MCOS01F PASS\n"); return 0;
}
