#include <windows.h>
#include <stdlib.h>
#include <string.h>
#include "main_computer_guest.h"
struct MC_ResourceHandle { HANDLE mapping, pub, ack; uint32_t size; };
BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID reserved) {
    (void)inst; (void)reason; (void)reserved; return TRUE;
}
uint32_t MC_AbiVersion(void) { return MC_GUEST_ABI_VERSION; }
static int make_events(const char *name, int create, HANDLE *pub, HANDLE *ack) {
    char buf[512];
    snprintf(buf, sizeof(buf), "%s-pub", name);
    *pub = create ? CreateEventA(NULL, FALSE, FALSE, buf)
                  : OpenEventA(SYNCHRONIZE | EVENT_MODIFY_STATE, FALSE, buf);
    snprintf(buf, sizeof(buf), "%s-ack", name);
    *ack = create ? CreateEventA(NULL, FALSE, TRUE, buf)
                  : OpenEventA(SYNCHRONIZE | EVENT_MODIFY_STATE, FALSE, buf);
    return (*pub && *ack) ? MC_OK : MC_ERR_OS;
}
int MC_CreateResource(const char *name, uint32_t size_bytes, MC_ResourceHandle **out) {
    MC_ResourceHandle *h;
    if (!name || !out || size_bytes == 0) return MC_ERR_INVALID;
    h = (MC_ResourceHandle *)calloc(1, sizeof(*h)); if (!h) return MC_ERR_OS;
    h->size = size_bytes;
    h->mapping = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE,
                                    0, size_bytes, name);
    if (!h->mapping) { free(h); return MC_ERR_OS; }
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        CloseHandle(h->mapping); free(h); return MC_ERR_EXISTS;
    }
    if (make_events(name, 1, &h->pub, &h->ack) != MC_OK) {
        MC_DestroyResource(h); return MC_ERR_OS;
    }
    *out = h; return MC_OK;
}
int MC_OpenResource(const char *name, int read_only, MC_ResourceHandle **out) {
    MC_ResourceHandle *h;
    if (!name || !out) return MC_ERR_INVALID;
    h = (MC_ResourceHandle *)calloc(1, sizeof(*h)); if (!h) return MC_ERR_OS;
    h->mapping = OpenFileMappingA(read_only ? FILE_MAP_READ : FILE_MAP_WRITE,
                                  FALSE, name);
    if (!h->mapping) { free(h); return MC_ERR_NOT_FOUND; }
    if (make_events(name, 0, &h->pub, &h->ack) != MC_OK) {
        MC_DestroyResource(h); return MC_ERR_OS;
    }
    *out = h; return MC_OK;
}
int MC_MapResource(MC_ResourceHandle *h, int read_only, void **out_view) {
    if (!h || !out_view) return MC_ERR_INVALID;
    *out_view = MapViewOfFile(h->mapping,
                              read_only ? FILE_MAP_READ : FILE_MAP_WRITE,
                              0, 0, h->size);
    return *out_view ? MC_OK : MC_ERR_OS;
}
int MC_UnmapResource(MC_ResourceHandle *h, void *view) {
    if (!h || !view) return MC_ERR_INVALID;
    return UnmapViewOfFile(view) ? MC_OK : MC_ERR_OS;
}
int MC_PublishResource(MC_ResourceHandle *h) {
    if (!h) return MC_ERR_INVALID;
    MemoryBarrier();
    return SetEvent(h->pub) ? MC_OK : MC_ERR_OS;
}
int MC_AcquireResource(MC_ResourceHandle *h, uint32_t timeout_ms) {
    DWORD r;
    if (!h) return MC_ERR_INVALID;
    r = WaitForSingleObject(h->pub, timeout_ms);
    if (r == WAIT_OBJECT_0) { MemoryBarrier(); return MC_OK; }
    return r == WAIT_TIMEOUT ? MC_ERR_TIMEOUT : MC_ERR_OS;
}
int MC_ReleaseResource(MC_ResourceHandle *h) {
    if (!h) return MC_ERR_INVALID;
    return SetEvent(h->ack) ? MC_OK : MC_ERR_OS;
}
int MC_WaitReleaseResource(MC_ResourceHandle *h, uint32_t timeout_ms) {
    DWORD r;
    if (!h) return MC_ERR_INVALID;
    r = WaitForSingleObject(h->ack, timeout_ms);
    if (r == WAIT_OBJECT_0) { MemoryBarrier(); return MC_OK; }
    return r == WAIT_TIMEOUT ? MC_ERR_TIMEOUT : MC_ERR_OS;
}
int MC_DestroyResource(MC_ResourceHandle *h) {
    if (!h) return MC_ERR_INVALID;
    if (h->pub) CloseHandle(h->pub);
    if (h->ack) CloseHandle(h->ack);
    if (h->mapping) CloseHandle(h->mapping);
    free(h); return MC_OK;
}
