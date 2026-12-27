/* MCOS01F native resource DLL - versioned ABI v1. */
#ifndef MAIN_COMPUTER_GUEST_H
#define MAIN_COMPUTER_GUEST_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define MC_GUEST_ABI_VERSION 1u
#define MC_OK 0
#define MC_ERR_INVALID 1
#define MC_ERR_EXISTS 2
#define MC_ERR_NOT_FOUND 3
#define MC_ERR_OS 4
#define MC_ERR_TIMEOUT 5
typedef struct MC_ResourceHandle MC_ResourceHandle;
uint32_t MC_AbiVersion(void);
int MC_CreateResource(const char *name, uint32_t size_bytes, MC_ResourceHandle **out);
int MC_OpenResource(const char *name, int read_only, MC_ResourceHandle **out);
int MC_MapResource(MC_ResourceHandle *h, int read_only, void **out_view);
int MC_UnmapResource(MC_ResourceHandle *h, void *view);
int MC_PublishResource(MC_ResourceHandle *h);   /* signal publication event */
int MC_AcquireResource(MC_ResourceHandle *h, uint32_t timeout_ms); /* wait publication */
int MC_ReleaseResource(MC_ResourceHandle *h);   /* signal acknowledgment event */
int MC_WaitReleaseResource(MC_ResourceHandle *h, uint32_t timeout_ms); /* producer waits ack */
int MC_DestroyResource(MC_ResourceHandle *h);   /* close handles, free */
/* MCOS01G binding registry: pin relationships, not frames. */
#define MC_MAX_BINDINGS 16
typedef struct {
    uint32_t binding_id, producer_id, port_id, consumer_id, slot_id;
    uint32_t generation, width, height, pixel_format, access_flags;
    char resource_name[128];
    uint32_t active;
} MC_Binding;
int MC_RegistryBind(const MC_Binding *binding, uint32_t *out_binding_id);
int MC_RegistryLookup(uint32_t binding_id, MC_Binding *out);
int MC_RegistryRebind(uint32_t binding_id, const char *new_resource_name, uint32_t new_generation);
int MC_RegistryUnbind(uint32_t binding_id);
int MC_RegistryCount(uint32_t *out_count);
#ifdef __cplusplus
}
#endif
#endif
