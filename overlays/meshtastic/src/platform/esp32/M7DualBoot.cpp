#ifdef M7_DUAL_BOOT
#include "M7DualBoot.h"
#include <esp_ota_ops.h>
#include <cstring>

bool m7SwitchToELRS()
{
    const esp_partition_t *running = esp_ota_get_running_partition();
    const esp_partition_t *target = esp_partition_find_first(
        ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_1, "app1");
    if (!running || running->type != ESP_PARTITION_TYPE_APP ||
        running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_0 ||
        running->address != 0x10000 || running->size != 0x2f0000 ||
        !target || target->address != 0x400000 || target->size != 0x300000 ||
        std::strcmp(target->label, "app1") != 0)
        return false;

    // IDF verifies the complete target image before modifying otadata.
    return esp_ota_set_boot_partition(target) == ESP_OK;
}
#endif
