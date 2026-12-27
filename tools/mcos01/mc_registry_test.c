/* MCOS01G binding registry test, guest execution only. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include "main_computer_guest.h"
static int failures;
static void check(const char *name, int ok) {
    printf("%s MCOS01G %s\n", ok ? "PASS" : "FAIL", name); fflush(stdout);
    if (!ok) failures++;
}
int main(void) {
    MC_Binding b, out; uint32_t id = 0, id2 = 0, count = 0;
    memset(&b, 0, sizeof(b));
    b.producer_id = 1; b.port_id = 1; b.consumer_id = 2; b.slot_id = 1;
    b.generation = 1; b.width = 320; b.height = 240;
    b.pixel_format = 1; b.access_flags = 1;
    snprintf(b.resource_name, sizeof(b.resource_name), "Local\\MCOS01G-res-%lu",
             (unsigned long)GetCurrentProcessId());
    printf("MCOS01G BEGIN abi=%lu\n", (unsigned long)MC_AbiVersion()); fflush(stdout);
    check("bind", MC_RegistryBind(&b, &id) == MC_OK && id != 0);
    check("lookup", MC_RegistryLookup(id, &out) == MC_OK &&
          out.producer_id == 1 && out.slot_id == 1 && out.width == 320 &&
          strcmp(out.resource_name, b.resource_name) == 0);
    check("lookup-missing-rejected", MC_RegistryLookup(999999, &out) == MC_ERR_NOT_FOUND);
    check("rebind-stale-generation-rejected",
          MC_RegistryRebind(id, "Local\\MCOS01G-res-new", 1) == MC_ERR_INVALID);
    check("rebind-new-generation", MC_RegistryRebind(id, "Local\\MCOS01G-res-new", 2) == MC_OK);
    check("lookup-after-rebind", MC_RegistryLookup(id, &out) == MC_OK &&
          out.generation == 2 && strcmp(out.resource_name, "Local\\MCOS01G-res-new") == 0 &&
          out.binding_id == id);
    b.slot_id = 2;
    check("second-binding", MC_RegistryBind(&b, &id2) == MC_OK && id2 != id);
    check("count", MC_RegistryCount(&count) == MC_OK && count >= 2);
    check("unbind", MC_RegistryUnbind(id) == MC_OK);
    check("lookup-after-unbind-rejected", MC_RegistryLookup(id, &out) == MC_ERR_NOT_FOUND);
    check("unbind-again-rejected", MC_RegistryUnbind(id) == MC_ERR_NOT_FOUND);
    MC_RegistryUnbind(id2);
    if (failures) { printf("MCOS01G FAIL failures=%d\n", failures); return 1; }
    printf("MCOS01G PASS\n"); return 0;
}
