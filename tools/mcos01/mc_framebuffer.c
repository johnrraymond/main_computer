/* MCOS01H shared CPU framebuffer: 3 producers, 1 window consumer, guest only.
   Presentation path is StretchDIBits from the shared allocation: measured and
   named as a copy path, not zero-copy. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "main_computer_guest.h"
#define W 320
#define H 240
#define FRAMES 120
typedef struct { uint32_t producer_id, sequence, checksum; uint32_t pixels[W*H]; } FB;
static uint32_t cksum(const FB *f) {
    uint32_t h = 2166136261u; int i;
    h = (h ^ f->producer_id) * 16777619u; h = (h ^ f->sequence) * 16777619u;
    for (i = 0; i < W*H; i += 97) h = (h ^ f->pixels[i]) * 16777619u;
    return h;
}
static void render(FB *f, uint32_t id, uint32_t seq) {
    int x, y;
    uint32_t bg = 0xff101018u;
    for (y = 0; y < H; y++) for (x = 0; x < W; x++) f->pixels[y*W+x] = bg;
    if (id == 1) { /* moving blue circle */
        int cx = 40 + (int)((seq * 2) % 240), cy = 120, r = 36;
        for (y = 0; y < H; y++) for (x = 0; x < W; x++)
            if ((x-cx)*(x-cx) + (y-cy)*(y-cy) <= r*r) f->pixels[y*W+x] = 0xff2040ffu;
    } else if (id == 2) { /* rotating green square (axis-aligned size pulse) */
        int s = 30 + (int)((seq % 60) < 30 ? (seq % 60) : 60 - (seq % 60));
        for (y = 120-s; y < 120+s; y++) for (x = 160-s; x < 160+s; x++)
            if (x >= 0 && x < W && y >= 0 && y < H) f->pixels[y*W+x] = 0xff20c040u;
    } else { /* moving amber triangle */
        int ox = 40 + (int)((seq * 3) % 200);
        for (y = 0; y < 90; y++) for (x = 0; x < y; x++) {
            int px = ox + x, py = 70 + y;
            if (px < W && py < H) f->pixels[py*W+px] = 0xffffa020u;
        }
    }
    /* identity + sequence rendered into image: id bars top-left, seq bits top row */
    for (y = 4; y < 12; y++) for (x = 4; x < 4 + (int)id * 12; x++)
        f->pixels[y*W+x] = 0xffffffffu;
    for (x = 0; x < 16; x++) if (seq & (1u << x))
        for (y = 16; y < 20; y++) f->pixels[y*W+4+x*4] = 0xffffff00u;
    f->producer_id = id; f->sequence = seq; f->checksum = cksum(f);
}
static char g_prefix[128];
static int producer(uint32_t id) {
    char name[256]; MC_ResourceHandle *h; FB *f; uint32_t seq;
    snprintf(name, sizeof(name), "%s-fb%lu", g_prefix, (unsigned long)id);
    if (MC_CreateResource(name, sizeof(FB), &h) != MC_OK) {
        printf("FAIL MCOS01H producer %lu create\n", (unsigned long)id); return 1;
    }
    if (MC_MapResource(h, 0, (void **)&f) != MC_OK) return 1;
    for (seq = 1; seq <= FRAMES; seq++) {
        if (MC_WaitReleaseResource(h, 30000) != MC_OK) return 1;
        render(f, id, seq);
        if (MC_PublishResource(h) != MC_OK) return 1;
        Sleep(16);
    }
    if (MC_WaitReleaseResource(h, 30000) != MC_OK) return 1;
    printf("PASS MCOS01H PRODUCER %lu frames=%d\n", (unsigned long)id, FRAMES);
    fflush(stdout);
    MC_UnmapResource(h, f); MC_DestroyResource(h); return 0;
}
static MC_ResourceHandle *g_h[3]; static const FB *g_fb[3];
static uint32_t g_seen[3]; static int g_failures;
static LRESULT CALLBACK wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    if (msg == WM_PAINT) {
        PAINTSTRUCT ps; HDC dc = BeginPaint(hwnd, &ps); int i;
        BITMAPINFO bi; memset(&bi, 0, sizeof(bi));
        bi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        bi.bmiHeader.biWidth = W; bi.bmiHeader.biHeight = -H;
        bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32;
        bi.bmiHeader.biCompression = BI_RGB;
        for (i = 0; i < 3; i++) if (g_fb[i])
            StretchDIBits(dc, i * W, 0, W, H, 0, 0, W, H, g_fb[i]->pixels,
                          &bi, DIB_RGB_COLORS, SRCCOPY);
        EndPaint(hwnd, &ps); return 0;
    }
    if (msg == WM_DESTROY) { PostQuitMessage(0); return 0; }
    return DefWindowProcA(hwnd, msg, wp, lp);
}
static int consumer(void) {
    WNDCLASSA wc; HWND hwnd; MSG msg; int i, done = 0;
    DWORD start = GetTickCount();
    memset(&wc, 0, sizeof(wc)); wc.lpfnWndProc = wndproc;
    wc.hInstance = GetModuleHandleA(NULL); wc.lpszClassName = "MCOS01H";
    wc.hbrBackground = (HBRUSH)GetStockObject(BLACK_BRUSH);
    RegisterClassA(&wc);
    hwnd = CreateWindowExA(0, "MCOS01H", "MCOS01H shared framebuffers",
        WS_OVERLAPPEDWINDOW | WS_VISIBLE, 10, 10, W * 3 + 16, H + 40,
        NULL, NULL, wc.hInstance, NULL);
    if (!hwnd) { printf("FAIL MCOS01H window\n"); return 1; }
    for (i = 0; i < 3; i++) {
        char name[256]; int tries, rc = MC_ERR_NOT_FOUND;
        snprintf(name, sizeof(name), "%s-fb%d", g_prefix, i + 1);
        for (tries = 0; tries < 3000 && rc != MC_OK; tries++) {
            rc = MC_OpenResource(name, 1, &g_h[i]); if (rc != MC_OK) Sleep(10);
        }
        if (rc != MC_OK || MC_MapResource(g_h[i], 1, (void **)&g_fb[i]) != MC_OK) {
            printf("FAIL MCOS01H consumer open %d\n", i + 1); return 1;
        }
    }
    while (!done && GetTickCount() - start < 60000) {
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
            if (msg.message == WM_QUIT) done = 1;
            TranslateMessage(&msg); DispatchMessageA(&msg);
        }
        done = 1;
        for (i = 0; i < 3; i++) {
            if (MC_AcquireResource(g_h[i], 100) == MC_OK) {
                if (g_fb[i]->producer_id != (uint32_t)(i + 1) ||
                    g_fb[i]->sequence != g_seen[i] + 1 ||
                    g_fb[i]->checksum != cksum(g_fb[i])) {
                    printf("FAIL MCOS01H verify fb%d seq=%lu\n", i + 1,
                           (unsigned long)g_fb[i]->sequence); g_failures++;
                }
                g_seen[i] = g_fb[i]->sequence;
                MC_ReleaseResource(g_h[i]);
                InvalidateRect(hwnd, NULL, FALSE);
            }
            if (g_seen[i] < FRAMES) done = 0;
        }
    }
    for (i = 0; i < 3; i++)
        printf("MCOS01H consumer fb%d frames=%lu\n", i + 1, (unsigned long)g_seen[i]);
    if (g_failures || g_seen[0] < FRAMES || g_seen[1] < FRAMES || g_seen[2] < FRAMES) {
        printf("MCOS01H FAIL\n"); return 1;
    }
    printf("PASS MCOS01H CONSUMER frames=%d path=StretchDIBits-copy\n", FRAMES);
    fflush(stdout);
    Sleep(3000); /* hold final frame for screenshot */
    return 0;
}
int main(int argc, char **argv) {
    char exe[MAX_PATH], cmd[1024];
    STARTUPINFOA si; PROCESS_INFORMATION pi[4]; HANDLE hs[4];
    const char *roles[4] = {"producer 1", "producer 2", "producer 3", "consumer"};
    int i, failures = 0;
    snprintf(g_prefix, sizeof(g_prefix), "Local\\MCOS01H-%lu",
             (unsigned long)GetCurrentProcessId());
    if (argc == 3 && strcmp(argv[1], "producer") == 0) {
        GetEnvironmentVariableA("MC_FB_PREFIX", g_prefix, sizeof(g_prefix));
        return producer((uint32_t)atoi(argv[2]));
    }
    if (argc == 2 && strcmp(argv[1], "consumer") == 0) {
        GetEnvironmentVariableA("MC_FB_PREFIX", g_prefix, sizeof(g_prefix));
        return consumer();
    }
    printf("MCOS01H BEGIN prefix=%s %dx%d frames=%d\n", g_prefix, W, H, FRAMES);
    fflush(stdout);
    SetEnvironmentVariableA("MC_FB_PREFIX", g_prefix);
    GetModuleFileNameA(NULL, exe, sizeof(exe));
    for (i = 0; i < 4; i++) {
        memset(&si, 0, sizeof(si)); si.cb = sizeof(si);
        snprintf(cmd, sizeof(cmd), "\"%s\" %s", exe, roles[i]);
        if (!CreateProcessA(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi[i])) {
            printf("FAIL MCOS01H spawn %s\n", roles[i]); return 1;
        }
        CloseHandle(pi[i].hThread); hs[i] = pi[i].hProcess;
    }
    if (WaitForMultipleObjects(4, hs, TRUE, 90000) == WAIT_TIMEOUT) {
        printf("FAIL MCOS01H timeout\n"); failures++;
        for (i = 0; i < 4; i++) TerminateProcess(hs[i], 2);
    }
    for (i = 0; i < 4; i++) {
        DWORD code = 0; GetExitCodeProcess(hs[i], &code);
        if (code != 0) { printf("FAIL MCOS01H child %s exit=%lu\n", roles[i], (unsigned long)code); failures++; }
        CloseHandle(hs[i]);
    }
    if (failures) { printf("MCOS01H FAIL\n"); return 1; }
    printf("MCOS01H PASS\n"); return 0;
}
