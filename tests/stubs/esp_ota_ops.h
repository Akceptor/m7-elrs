#pragma once
#include <stdint.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_PARTITION_TYPE_APP 0
#define ESP_PARTITION_SUBTYPE_APP_OTA_0 0x10
#define ESP_PARTITION_SUBTYPE_APP_OTA_1 0x11
struct esp_partition_t {
    uint8_t type;
    uint8_t subtype;
    uint32_t address;
    uint32_t size;
    char label[17];
};
const esp_partition_t *esp_ota_get_running_partition();
const esp_partition_t *esp_partition_find_first(int, int, const char *);
esp_err_t esp_ota_set_boot_partition(const esp_partition_t *);
