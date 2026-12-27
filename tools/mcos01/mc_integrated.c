/* MCOS01M integrated: 3 producers diff clocks, registry bindings, slot window,
   binding rotation, producer kill/restart, resize. Guest execution only.
   Browser composition (MCOS01K) is NOT proven by this; consumer is native. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "main_computer_guest.h"
#define W 320
#define H 240
typedef struct { uint32_t producer_id, sequence, checksum; uint32_t pixels[W*H]; } Frame;
typedef struct { volatile LONG latest, reading, produced; Frame frames[3]; } Triple;
static uint32_t cksum(const Frame *f) {
    uint32_t h = 2166136261u; int i;
    h = (h ^ f->producer_id) * 16777619u; h = (h ^ f->sequence) * 16777619u;
    for (i = 0; i < W*H; i += 131) h = (h ^ f->pixels[i]) * 16777619u;
    return h;
}
static char g_prefix[128];
static const uint32_t COLORS[3] = {0xff2040ffu, 0xff20c040u, 0xffffa020u};
static int producer(uint32_t id, int period_ms, int run_ms) {
    char name[256]; MC_ResourceHandle *h; Triple *t; uint32_t seq = 0; DWORD start;
    snprintf(name, sizeof(name), "%s-fb%lu", g_prefix, (unsigned long)id);
    if (MC_CreateResource(name, sizeof(Triple), &h) != MC_OK) {
        /* restarted producer: resource may still exist from killed incarnation */
        if (MC_OpenResource(name, 0, &h) != MC_OK) {
            printf("FAIL MCOS01M producer %lu create/open\n", (unsigned long)id);
            return 1;
        }
    }
    if (MC_MapResource(h, 0, (void **)&t) != MC_OK) return 1;
    if (t->produced > 0) seq = (uint32_t)t->produced; /* continue sequence */
    else { t->latest = -1; t->reading = -1; }
    start = GetTickCount();
    while (GetTickCount() - start < (DWORD)run_ms) {
        LONG idx = (LONG)(seq % 3); Frame *f; int x, y;
        if (idx == t->reading) idx = (idx + 1) % 3;
        if (idx == t->reading) { Sleep(1); continue; }
        f = &t->frames[idx]; seq++;
        for (y = 0; y < H; y++) for (x = 0; x < W; x++) f->pixels[y*W+x] = 0xff101018u;
        { int cx = 40 + (int)((seq * 2) % 240);
          for (y = 80; y < 160; y++) for (x = cx; x < cx + 60 && x < W; x++)
              f->pixels[y*W+x] = COLORS[id-1]; }
        for (y = 4; y < 12; y++) for (x = 4; x < 4 + (int)id * 12; x++)
            f->pixels[y*W+x] = 0xffffffffu;
        f->producer_id = id; f->sequence = seq; f->checksum = cksum(f);
        MemoryBarrier();
        InterlockedExchange(&t->latest, idx);
        InterlockedExchange(&t->produced, (LONG)seq);
        MC_PublishResource(h);
        Sleep(period_ms);
    }
    printf("PASS MCOS01M PRODUCER %lu produced=%lu\n",
           (unsigned long)id, (unsigned long)seq); fflush(stdout);
    MC_UnmapResource(h, t); MC_DestroyResource(h); return 0;
}
static MC_ResourceHandle *g_h[3]; static const Triple *g_t[3];
static int g_slot_producer[3] = {0, 1, 2}; /* slot -> producer index */
static uint32_t g_presented[3]; static int g_failures;
static LRESULT CALLBACK wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_PAINT) {
        PAINTSTRUCT ps; HDC dc = BeginPaint(hwnd, &ps); int s;
        BITMAPINFO bi; memset(&bi, 0, sizeof(bi));
        bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        bi.bmiHeader.biWidth = W; bi.bmiHeader.biHeight = -H;
        bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32;
        bi.bmiHeader.biCompression = BI_RGB;
        for (s = 0; s < 3; s++) {
            const Triple *t = g_t[g_slot_producer[s]];
            if (t && t->latest >= 0)
                StretchDIBits(dc, s * W, 0, W, H, 0, 0, W, H,
                              t->frames[t->latest].pixels, &bi,
                              DIB_RGB_COLORS, SRCCOPY);
        }
        EndPaint(hwnd, &ps); return 0;
    }
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hwnd, msg, wp, lp);
}
static int consumer(int run_ms) {
    WNDCLASSA wc; HWND hwnd; MSG msg; int i; DWORD start, last_rotate;
    uint32_t binding_ids[3];
    memset(&wc, 0, sizeof(wc)); wc.lpfnWndProc = wndproc;
    wc.hInstance = GetModuleHandleA(NULL); wc.lpszClassName = "MCOS01M";
    wc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
    RegisterClassA(&wc);
    hwnd = CreateWindowExA(0, "MCOS01M", "MCOS01M slots",
        WS_OVERLAPPEDWINDOW | WS_VISIBLE, 10, 10, W * 3 + 16, H + 40,
        NULL, NULL, wc.hInstance, NULL);
    if (!hwnd) { printf("FAIL MCOS01M window\n"); return 1; }
    for (i = 0; i < 3; i++) {
        char name[256]; int tries, rc = MC_ERR_NOT_FOUND; MC_Binding b;
        snprintf(name, sizeof(name), "%s-fb%d", g_prefix, i + 1);
        for (tries = 0; tries < 3000 && rc != MC_OK; tries++) {
            rc = MC_OpenResource(name, 0, &g_h[i]); if (rc != MC_OK) Sleep(10);
        }
        if (rc != MC_OK || MC_MapResource(g_h[i], 0, (void **)&g_t[i]) != MC_OK) {
            printf("FAIL MCOS01M consumer open %d\n", i + 1); return 1;
        }
        memset(&b, 0, sizeof(b));
        b.producer_id = i + 1; b.port_id = 1; b.consumer_id = 9; b.slot_id = i + 1;
        b.generation = 1; b.width = W; b.height = H; b.pixel_format = 1;
        snprintf(b.resource_name, sizeof(b.resource_name), "%s", name);
        if (MC_RegistryBind(&b, &binding_ids[i]) != MC_OK) {
            printf("FAIL MCOS01M bind %d\n", i + 1); return 1;
        }
    }
    printf("PASS MCOS01M bindings pinned\n"); fflush(stdout);
    start = GetTickCount(); last_rotate = start;
    while (GetTickCount() - start < (DWORD)run_ms) {
        DWORD now = GetTickCount();
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        if (now - last_rotate > 3000) { /* rotate slot bindings, resize window */
            int tmp = g_slot_producer[0];
            g_slot_producer[0] = g_slot_producer[1];
            g_slot_producer[1] = g_slot_producer[2];
            g_slot_producer[2] = tmp;
            MoveWindow(hwnd, 10, 10, W * 3 + 16, H + 90, TRUE);
            printf("MCOS01M bindings rotated slots=%d,%d,%d\n",
                   g_slot_producer[0]+1, g_slot_producer[1]+1, g_slot_producer[2]+1);
            fflush(stdout);
            last_rotate = now;
        }
        for (i = 0; i < 3; i++) {
            if (MC_AcquireResource(g_h[i], 30) == MC_OK && g_t[i]->latest >= 0) {
                const Frame *f = &g_t[i]->frames[g_t[i]->latest];
                InterlockedExchange((volatile LONG *)&g_t[i]->reading, g_t[i]->latest);
                if (f->producer_id != (uint32_t)(i + 1) || f->checksum != cksum(f)) {
                    printf("FAIL MCOS01M verify fb%d\n", i + 1); g_failures++;
                } else g_presented[i]++;
                InterlockedExchange((volatile LONG *)&g_t[i]->reading, -1);
                MC_ReleaseResource(g_h[i]);
                InvalidateRect(hwnd, NULL, FALSE);
            }
        }
    }
    for (i = 0; i < 3; i++) {
        printf("MCOS01M fb%d presented=%lu produced=%ld\n", i + 1,
               (unsigned long)g_presented[i], (long)g_t[i]->produced);
        MC_RegistryUnbind(binding_ids[i]);
    }
    fflush(stdout);
    if (g_failures || !g_presented[0] || !g_presented[1] || !g_presented[2]) {
        printf("MCOS01M FAIL\n"); return 1;
    }
    printf("PASS MCOS01M CONSUMER\n"); fflush(stdout);
    Sleep(3000);
    return 0;
}
static HANDLE spawn(const char *exe, const char *args) {
    char cmd[1024]; STARTUPINFOA si; PROCESS_INFORMATION pi;
    memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
    snprintf(cmd, sizeof(cmd), "\"%s\" %s", exe, args);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi))
        return NULL;
    CloseHandle(pi.hThread); return pi.hProcess;
}
int main(int argc, char **argv) {
    char exe[MAX_PATH]; HANDLE prod[3], cons; DWORD code = 0; int i, failures = 0;
    snprintf(g_prefix, sizeof(g_prefix), "Local\\MCOS01M-%lu",
             (unsigned long)GetCurrentProcessId());
    if (argc == 4 && strcmp(argv[1], "producer") == 0) {
        GetEnvironmentVariableA("MC_INT_PREFIX", g_prefix, sizeof(g_prefix));
        return producer((uint32_t)atoi(argv[2]),
                        atoi(argv[2]) == 1 ? 33 : atoi(argv[2]) == 2 ? 16 : 8,
                        atoi(argv[3]));
    }
    if (argc == 3 && strcmp(argv[1], "consumer") == 0) {
        GetEnvironmentVariableA("MC_INT_PREFIX", g_prefix, sizeof(g_prefix));
        return consumer(atoi(argv[2]));
    }
    printf("MCOS01M BEGIN prefix=%s clocks=30/60/120Hz\n", g_prefix); fflush(stdout);
    SetEnvironmentVariableA("MC_INT_PREFIX", g_prefix);
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    prod[0] = spawn(exe, "producer 1 14000");
    prod[1] = spawn(exe, "producer 2 14000");
    prod[2] = spawn(exe, "producer 3 14000");
    cons = spawn(exe, "consumer 12000");
    if (!prod[0] || !prod[1] || !prod[2] || !cons) return 1;
    Sleep(5000);
    TerminateProcess(prod[1], 9); /* kill producer 2 mid-run */
    WaitForSingleObject(prod[1], 5000); CloseHandle(prod[1]);
    printf("MCOS01M producer 2 killed, others continue\n"); fflush(stdout);
    Sleep(1000);
    prod[1] = spawn(exe, "producer 2 8000"); /* restart + rebind same resource */
    printf("MCOS01M producer 2 restarted\n"); fflush(stdout);
    WaitForSingleObject(cons, 60000);
    GetExitCodeProcess(cons, &code);
    if (code != 0) { printf("FAIL MCOS01M consumer exit=%lu\n", (unsigned long)code); failures++; }
    CloseHandle(cons);
    for (i = 0; i < 3; i++) {
        WaitForSingleObject(prod[i], 60000);
        GetExitCodeProcess(prod[i], &code);
        if (code != 0 && code != 9) {
            printf("FAIL MCOS01M producer %d exit=%lu\n", i + 1, (unsigned long)code);
            failures++;
        }
        CloseHandle(prod[i]);
    }
    if (failures) { printf("MCOS01M FAIL\n"); return 1; }
    printf("MCOS01M PASS\n"); return 0;
}
