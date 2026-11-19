#include <cassert>
#include <cstring>
#include "esp_ota_ops.h"
#include "M7DualBoot.h"

static esp_partition_t running = {0, 0x10, 0x10000, 0x2f0000, "app0"};
static esp_partition_t target = {0, 0x11, 0x400000, 0x300000, "app1"};
static bool missing = false;
static int selected = 0;
static int result = ESP_OK;

const esp_partition_t *esp_ota_get_running_partition() { return &running; }
const esp_partition_t *esp_partition_find_first(int type, int subtype, const char *label) {
    assert(type == ESP_PARTITION_TYPE_APP);
    assert(subtype == ESP_PARTITION_SUBTYPE_APP_OTA_1);
    assert(std::strcmp(label, "app1") == 0);
    return missing ? nullptr : &target;
}
esp_err_t esp_ota_set_boot_partition(const esp_partition_t *partition) {
    assert(partition == &target);
    ++selected;
    return result;
}

int main() {
    assert(m7SwitchToELRS());
    assert(selected == 1);
    missing = true;
    assert(!m7SwitchToELRS());
    assert(selected == 1);
    missing = false;
    target.address = 0x1f0000;
    assert(!m7SwitchToELRS());
    assert(selected == 1);
    target.address = 0x400000;
    running.address = 0x400000;
    assert(!m7SwitchToELRS());
    assert(selected == 1);
    running.address = 0x10000;
    result = -1; // Real IDF rejects corrupt/unbootable target images here.
    assert(!m7SwitchToELRS());
    assert(selected == 2);
}
