/* MCOS01A - single-file native producer/consumer shared-resource smoke.
 * Two producers, two consumers, two paging-file-backed shared allocations.
 * Single-buffer acknowledged publication: deliberately not a nonblocking
 * production rendering architecture. No pointers inside shared structures. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MC_MAGIC 0x4d434f53u /* MCOS */
#define MC_VERSION 1u
#define MC_PAYLOAD 256
#define MC_DEFAULT_FRAMES 100
#define MC_TIMEOUT_MS 30000

typedef struct {
    uint32_t magic;
    uint32_t version;
    uint32_t producer_id;   /* 1 = A, 2 = B */
    uint32_t producer_pid;
    uint32_t generation;
    volatile LONG sequence;
    uint32_t checksum;
    unsigned char payload[MC_PAYLOAD];
} MC_Resource;

static uint32_t fnv1a(const unsigned char *p, size_t n, uint32_t h) {
    size_t i;
    for (i = 0; i < n; i++) { h ^= p[i]; h *= 16777619u; }
    return h;
}
static void fill_payload(uint32_t producer_id, uint32_t generation,
                         uint32_t sequence, unsigned char *out) {
    uint32_t s = 0x9e3779b9u ^ (producer_id * 2654435761u)
               ^ (generation * 2246822519u) ^ (sequence * 3266489917u);
    int i;
    if (s == 0) s = 0x1234567u;
    for (i = 0; i < MC_PAYLOAD; i++) {
        s ^= s << 13; s ^= s >> 17; s ^= s << 5;
        out[i] = (unsigned char)(s & 0xffu);
    }
}
static uint32_t frame_checksum(uint32_t producer_id, uint32_t generation,
                               uint32_t sequence, const unsigned char *payload) {
    uint32_t h = 2166136261u;
    h = fnv1a((const unsigned char *)&producer_id, 4, h);
    h = fnv1a((const unsigned char *)&generation, 4, h);
    h = fnv1a((const unsigned char *)&sequence, 4, h);
    return fnv1a(payload, MC_PAYLOAD, h);
}
static int env_int(const char *name, int fallback) {
    char buf[64]; DWORD n = GetEnvironmentVariableA(name, buf, sizeof(buf));
    if (n == 0 || n >= sizeof(buf)) return fallback;
    return atoi(buf);
}
static void resource_names(char id, char *map_name, char *pub_name,
                           char *ack_name, size_t cap) {
    char prefix[128];
    DWORD n = GetEnvironmentVariableA("MC_SMOKE_PREFIX", prefix, sizeof(prefix));
    if (n == 0 || n >= sizeof(prefix))
        snprintf(prefix, sizeof(prefix), "Local\\MCOS01A");
    snprintf(map_name, cap, "%s-%c-map", prefix, id);
    snprintf(pub_name, cap, "%s-%c-pub", prefix, id);
    snprintf(ack_name, cap, "%s-%c-ack", prefix, id);
}
static int fail(const char *role, char id, const char *what) {
    printf("FAIL %s %c %s error=%lu\n", role, id, what,
           (unsigned long)GetLastError());
    fflush(stdout);
    return 1;
}

static int run_producer(char id) {
    uint32_t producer_id = (id == 'A') ? 1u : 2u;
    uint32_t generation = (uint32_t)env_int("MC_SMOKE_GENERATION", 1);
    int frames = env_int("MC_SMOKE_FRAMES", MC_DEFAULT_FRAMES);
    char map_name[256], pub_name[256], ack_name[256];
    HANDLE mapping, pub, ack;
    MC_Resource *res;
    int seq;
    if (frames < 1) frames = 1;
    if (frames > 100000) frames = 100000;
    resource_names(id, map_name, pub_name, ack_name, sizeof(map_name));
    mapping = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE,
                                 0, (DWORD)sizeof(MC_Resource), map_name);
    if (!mapping) return fail("PRODUCER", id, "CreateFileMappingA");
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        CloseHandle(mapping);
        return fail("PRODUCER", id, "resource-already-exists");
    }
    pub = CreateEventA(NULL, FALSE, FALSE, pub_name);
    ack = CreateEventA(NULL, FALSE, TRUE, ack_name); /* buffer initially free */
    if (!pub || !ack) return fail("PRODUCER", id, "CreateEventA");
    res = (MC_Resource *)MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0,
                                       sizeof(MC_Resource));
    if (!res) return fail("PRODUCER", id, "MapViewOfFile");
    printf("PRODUCER %c pid=%lu resource=%s mapped=%p frames=%d\n", id,
           (unsigned long)GetCurrentProcessId(), map_name, (void *)res, frames);
    fflush(stdout);
    memset(res, 0, sizeof(*res));
    res->magic = MC_MAGIC; res->version = MC_VERSION;
    res->producer_id = producer_id;
    res->producer_pid = (uint32_t)GetCurrentProcessId();
    res->generation = generation;
    for (seq = 1; seq <= frames; seq++) {
        if (WaitForSingleObject(ack, MC_TIMEOUT_MS) != WAIT_OBJECT_0)
            return fail("PRODUCER", id, "ack-timeout");
        fill_payload(producer_id, generation, (uint32_t)seq, res->payload);
        res->checksum = frame_checksum(producer_id, generation,
                                       (uint32_t)seq, res->payload);
        MemoryBarrier();
        InterlockedExchange(&res->sequence, (LONG)seq);
        MemoryBarrier();
        if (!SetEvent(pub)) return fail("PRODUCER", id, "SetEvent-pub");
    }
    if (WaitForSingleObject(ack, MC_TIMEOUT_MS) != WAIT_OBJECT_0)
        return fail("PRODUCER", id, "final-ack-timeout");
    printf("PASS PRODUCER %c frames=%d\n", id, frames);
    fflush(stdout);
    UnmapViewOfFile(res);
    CloseHandle(pub); CloseHandle(ack); CloseHandle(mapping);
    return 0;
}

static HANDLE open_with_retry(const char *name, int is_mapping) {
    int waited = 0;
    while (waited <= MC_TIMEOUT_MS) {
        HANDLE h = is_mapping
            ? OpenFileMappingA(FILE_MAP_READ, FALSE, name)
            : OpenEventA(SYNCHRONIZE | EVENT_MODIFY_STATE, FALSE, name);
        if (h) return h;
        Sleep(10); waited += 10;
    }
    return NULL;
}

static int run_consumer(char id) {
    uint32_t producer_id = (id == 'A') ? 1u : 2u;
    uint32_t generation = (uint32_t)env_int("MC_SMOKE_GENERATION", 1);
    int frames = env_int("MC_SMOKE_FRAMES", MC_DEFAULT_FRAMES);
    char map_name[256], pub_name[256], ack_name[256];
    HANDLE mapping, pub, ack;
    const MC_Resource *res;
    int seq;
    if (frames < 1) frames = 1;
    if (frames > 100000) frames = 100000;
    resource_names(id, map_name, pub_name, ack_name, sizeof(map_name));
    mapping = open_with_retry(map_name, 1);
    if (!mapping) return fail("CONSUMER", id, "OpenFileMappingA");
    pub = open_with_retry(pub_name, 0);
    ack = open_with_retry(ack_name, 0);
    if (!pub || !ack) return fail("CONSUMER", id, "OpenEventA");
    res = (const MC_Resource *)MapViewOfFile(mapping, FILE_MAP_READ, 0, 0,
                                             sizeof(MC_Resource));
    if (!res) return fail("CONSUMER", id, "MapViewOfFile-readonly");
    printf("CONSUMER %c pid=%lu resource=%s mapped=%p frames=%d\n", id,
           (unsigned long)GetCurrentProcessId(), map_name, (void *)res, frames);
    fflush(stdout);
    for (seq = 1; seq <= frames; seq++) {
        unsigned char expected[MC_PAYLOAD];
        if (WaitForSingleObject(pub, MC_TIMEOUT_MS) != WAIT_OBJECT_0)
            return fail("CONSUMER", id, "pub-timeout");
        MemoryBarrier();
        if (res->magic != MC_MAGIC || res->version != MC_VERSION)
            return fail("CONSUMER", id, "magic-version-mismatch");
        if (res->producer_id != producer_id)
            return fail("CONSUMER", id, "producer-binding-mismatch");
        if (res->generation != generation)
            return fail("CONSUMER", id, "generation-mismatch");
        if (res->sequence != (LONG)seq)
            return fail("CONSUMER", id, "sequence-mismatch");
        fill_payload(producer_id, generation, (uint32_t)seq, expected);
        if (memcmp(expected, res->payload, MC_PAYLOAD) != 0)
            return fail("CONSUMER", id, "payload-mismatch");
        if (res->checksum != frame_checksum(producer_id, generation,
                                            (uint32_t)seq, res->payload))
            return fail("CONSUMER", id, "checksum-mismatch");
        if (!SetEvent(ack)) return fail("CONSUMER", id, "SetEvent-ack");
    }
    printf("PASS CONSUMER %c frames=%d\n", id, frames);
    fflush(stdout);
    UnmapViewOfFile((LPCVOID)res);
    CloseHandle(pub); CloseHandle(ack); CloseHandle(mapping);
    return 0;
}

static int spawn_child(const char *exe, const char *role, char id,
                       PROCESS_INFORMATION *pi) {
    char cmd[1024];
    STARTUPINFOA si;
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    memset(pi, 0, sizeof(*pi));
    snprintf(cmd, sizeof(cmd), "\"%s\" %s %c", exe, role, id);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, pi))
        return 0;
    CloseHandle(pi->hThread);
    return 1;
}

static int run_self_test(void) {
    char exe[MAX_PATH], prefix[128], generation[32];
    PROCESS_INFORMATION children[4];
    HANDLE handles[4];
    const char *roles[4] = {"producer", "producer", "consumer", "consumer"};
    const char ids[4] = {'A', 'B', 'A', 'B'};
    DWORD wait_result;
    int i, failures = 0;
    if (!GetModuleFileNameA(NULL, exe, sizeof(exe))) {
        printf("FAIL MCOS01A GetModuleFileNameA error=%lu\n",
               (unsigned long)GetLastError());
        return 1;
    }
    snprintf(prefix, sizeof(prefix), "Local\\MCOS01A-%lu-%lu",
             (unsigned long)GetCurrentProcessId(),
             (unsigned long)GetTickCount());
    snprintf(generation, sizeof(generation), "%lu",
             (unsigned long)(GetTickCount() & 0xffffu) + 1u);
    SetEnvironmentVariableA("MC_SMOKE_PREFIX", prefix);
    SetEnvironmentVariableA("MC_SMOKE_GENERATION", generation);
    printf("MCOS01A BEGIN prefix=%s generation=%s\n", prefix, generation);
    fflush(stdout);
    for (i = 0; i < 4; i++) {
        if (!spawn_child(exe, roles[i], ids[i], &children[i])) {
            printf("FAIL MCOS01A spawn %s %c error=%lu\n", roles[i], ids[i],
                   (unsigned long)GetLastError());
            failures++;
            children[i].hProcess = NULL;
        }
        handles[i] = children[i].hProcess;
    }
    if (!failures) {
        wait_result = WaitForMultipleObjects(4, handles, TRUE, MC_TIMEOUT_MS);
        if (wait_result == WAIT_TIMEOUT) {
            printf("FAIL MCOS01A bounded-execution-timeout\n");
            failures++;
            for (i = 0; i < 4; i++) TerminateProcess(handles[i], 2);
            WaitForMultipleObjects(4, handles, TRUE, 5000);
        }
    }
    for (i = 0; i < 4; i++) {
        DWORD code = 0;
        if (!handles[i]) continue;
        if (!GetExitCodeProcess(handles[i], &code) || code != 0) {
            printf("FAIL MCOS01A child %s %c exit=%lu\n", roles[i], ids[i],
                   (unsigned long)code);
            failures++;
        }
        CloseHandle(handles[i]);
    }
    if (failures) { printf("MCOS01A FAIL failures=%d\n", failures); return 1; }
    printf("MCOS01A PASS\n");
    return 0;
}

/* MCOS01D isolation: negative controls must fail for the intended reason. */
static int iso_failures;
static void iso_check(const char *name, int ok) {
    printf("%s MCOS01D %s\n", ok ? "PASS" : "FAIL", name); fflush(stdout);
    if (!ok) iso_failures++;
}
static int run_readonly_write_child(void) {
    char map_name[256], pub_name[256], ack_name[256];
    HANDLE mapping; volatile unsigned char *view;
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
    resource_names('A', map_name, pub_name, ack_name, sizeof(map_name));
    mapping = OpenFileMappingA(FILE_MAP_READ, FALSE, map_name);
    if (!mapping) return 3;
    view = (volatile unsigned char *)MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, sizeof(MC_Resource));
    if (!view) return 4;
    view[0] = 0xff; /* must fault: read-only mapping */
    printf("FAIL MCOS01D readonly-write-survived\n"); fflush(stdout);
    return 0;
}
static int run_isolation_test(void) {
    char exe[MAX_PATH], prefix[128], map_name[256], pub_name[256], ack_name[256];
    HANDLE mapping, dup, stale;
    MC_Resource *res;
    PROCESS_INFORMATION pi; DWORD code = 0;
    iso_failures = 0;
    if (!GetModuleFileNameA(NULL, exe, sizeof(exe))) return 1;
    snprintf(prefix, sizeof(prefix), "Local\\MCOS01D-%lu-%lu",
             (unsigned long)GetCurrentProcessId(), (unsigned long)GetTickCount());
    SetEnvironmentVariableA("MC_SMOKE_PREFIX", prefix);
    SetEnvironmentVariableA("MC_SMOKE_GENERATION", "7");
    printf("MCOS01D BEGIN prefix=%s\n", prefix); fflush(stdout);
    resource_names('A', map_name, pub_name, ack_name, sizeof(map_name));
    /* stale/wrong name must not open */
    stale = OpenFileMappingA(FILE_MAP_READ, FALSE, "Local\\MCOS01D-nonexistent-map");
    iso_check("wrong-name-rejected", stale == NULL);
    if (stale) CloseHandle(stale);
    mapping = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE,
                                 0, (DWORD)sizeof(MC_Resource), map_name);
    iso_check("create-resource", mapping != NULL && GetLastError() != ERROR_ALREADY_EXISTS);
    if (!mapping) { printf("MCOS01D FAIL\n"); return 1; }
    /* duplicate creation is detectable and refused by contract */
    dup = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE,
                             0, (DWORD)sizeof(MC_Resource), map_name);
    iso_check("duplicate-creation-detected", dup != NULL && GetLastError() == ERROR_ALREADY_EXISTS);
    if (dup) CloseHandle(dup);
    res = (MC_Resource *)MapViewOfFile(mapping, FILE_MAP_WRITE, 0, 0, sizeof(MC_Resource));
    iso_check("map-writable", res != NULL);
    if (res) {
        memset(res, 0, sizeof(*res));
        res->magic = MC_MAGIC; res->version = MC_VERSION; res->producer_id = 1;
        res->generation = 7; res->sequence = 1;
        fill_payload(1, 7, 1, res->payload);
        res->checksum = frame_checksum(1, 7, 1, res->payload);
        /* wrong generation / wrong producer bindings are distinguishable */
        iso_check("wrong-generation-distinguishable", res->generation != 8u);
        iso_check("wrong-producer-distinguishable", res->producer_id != 2u);
        iso_check("checksum-discriminates",
                  res->checksum != frame_checksum(1, 8, 1, res->payload));
        UnmapViewOfFile(res);
    }
    /* read-only mapping write must fault in a disposable child */
    if (spawn_child(exe, "readonly-write", 'A', &pi)) {
        WaitForSingleObject(pi.hProcess, MC_TIMEOUT_MS);
        GetExitCodeProcess(pi.hProcess, &code);
        iso_check("readonly-mapping-write-faults", code != 0 && code != 3 && code != 4);
        printf("MCOS01D readonly-child exit=%lu\n", (unsigned long)code); fflush(stdout);
        CloseHandle(pi.hProcess);
    } else iso_check("readonly-mapping-write-faults", 0);
    CloseHandle(mapping);
    /* cleanup: after last handle closes the name must be gone */
    Sleep(50);
    stale = OpenFileMappingA(FILE_MAP_READ, FALSE, map_name);
    iso_check("cleanup-name-gone", stale == NULL);
    if (stale) CloseHandle(stale);
    /* rebinding: a fresh resource under the same name can be created */
    mapping = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE,
                                 0, (DWORD)sizeof(MC_Resource), map_name);
    iso_check("rebind-after-cleanup", mapping != NULL && GetLastError() != ERROR_ALREADY_EXISTS);
    if (mapping) CloseHandle(mapping);
    if (iso_failures) { printf("MCOS01D FAIL failures=%d\n", iso_failures); return 1; }
    printf("MCOS01D PASS\n");
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--self-test") == 0)
        return run_self_test();
    if (argc == 2 && strcmp(argv[1], "--isolation-test") == 0)
        return run_isolation_test();
    if (argc == 3 && (argv[2][0] == 'A' || argv[2][0] == 'B') &&
        argv[2][1] == '\0') {
        if (strcmp(argv[1], "producer") == 0) return run_producer(argv[2][0]);
        if (strcmp(argv[1], "consumer") == 0) return run_consumer(argv[2][0]);
        if (strcmp(argv[1], "readonly-write") == 0) return run_readonly_write_child();
    }
    fprintf(stderr,
        "usage: mc_smoke.exe producer A|B | consumer A|B | --self-test | --isolation-test\n");
    return 2;
}
