// M7 adaptation of Akceptor/ElrsDual's bootloader slot switch hook.
#include "bootloader_common.h"
#include "bootloader_flash_priv.h"
#include "bootloader_utility.h"
#include "esp_flash_partitions.h"
#include "esp_image_format.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "slot_policy.h"
#include <string.h>

#define COUNTER_OFFSET 0x740000u
#define OTADATA_OFFSET 0xe000u
#define SECTOR_SIZE 0x1000u
#define COUNTER_MAGIC 0x4d374354u
#define SETTLE_MS 2000u
static const char *TAG = "m7_slots";

void bootloader_hooks_include(void) {}
void bootloader_before_init(void) {}

static bool valid_layout(bootloader_state_t *state)
{
    if (!bootloader_utility_load_partition_table(state) || state->app_count != 2 ||
        state->factory.offset || state->test.offset ||
        state->ota_info.offset != OTADATA_OFFSET || state->ota_info.size != 0x2000 ||
        state->ota[0].offset != 0x10000 || state->ota[0].size != 0x2f0000 ||
        state->ota[1].offset != 0x400000 || state->ota[1].size != 0x300000)
        return false;
    // The bootloader state omits custom data partitions; check our counter too.
    for (uint32_t offset = 0x8000; offset < 0x8c00; offset += sizeof(esp_partition_info_t)) {
        esp_partition_info_t entry;
        if (bootloader_flash_read(offset, &entry, sizeof(entry), false) != ESP_OK ||
            entry.magic != ESP_PARTITION_MAGIC)
            break;
        if (entry.type == PART_TYPE_DATA && entry.subtype == 0x40 &&
            memcmp(entry.label, "slotctr\0", 8) == 0)
            return entry.pos.offset == COUNTER_OFFSET && entry.pos.size == SECTOR_SIZE;
    }
    return false;
}

static bool counter_read(uint32_t *count)
{
    uint32_t words[3];
    if (bootloader_flash_read(COUNTER_OFFSET, words, sizeof(words), false) != ESP_OK)
        return false;
    *count = words[0] == COUNTER_MAGIC && words[2] == ~words[1] && words[1] < 3 ? words[1] : 0;
    return true;
}

static bool counter_write(uint32_t count)
{
    if (bootloader_flash_erase_sector(COUNTER_OFFSET / SECTOR_SIZE) != ESP_OK)
        return false;
    if (!count)
        return true;
    const uint32_t words[3] = {COUNTER_MAGIC, count, ~count};
    return bootloader_flash_write(COUNTER_OFFSET, (void *)words, sizeof(words), false) == ESP_OK;
}

static bool select_other_slot(const bootloader_state_t *state)
{
    esp_ota_select_entry_t entries[2];
    for (unsigned i = 0; i < 2; ++i)
        if (bootloader_flash_read(OTADATA_OFFSET + i * SECTOR_SIZE, &entries[i], sizeof(entries[i]), false) != ESP_OK)
            return false;
    int active = bootloader_common_get_active_otadata(entries);
    uint32_t maximum = active < 0 ? 0 : entries[active].ota_seq;
    uint32_t target, sequence;
    if (!ss_next_selection(maximum, &target, &sequence))
        return false;
    esp_image_metadata_t metadata = {0};
    if (esp_image_verify(ESP_IMAGE_VERIFY, &state->ota[target], &metadata) != ESP_OK)
        return false;

    // Leave the active sector intact until the other has been written and read back.
    uint32_t offset = OTADATA_OFFSET + (active == 0 ? 1u : 0u) * SECTOR_SIZE;
    esp_ota_select_entry_t next;
    memset(&next, 0xff, sizeof(next));
    next.ota_seq = sequence;
    next.ota_state = ESP_OTA_IMG_VALID;
    next.crc = bootloader_common_ota_select_crc(&next);
    if (bootloader_flash_erase_sector(offset / SECTOR_SIZE) != ESP_OK ||
        bootloader_flash_write(offset, &next, sizeof(next), false) != ESP_OK)
        return false;
    esp_ota_select_entry_t check;
    if (bootloader_flash_read(offset, &check, sizeof(check), false) != ESP_OK ||
        memcmp(&next, &check, sizeof(next)) != 0)
        return false;
    ESP_LOGI(TAG, "selected slot %u", (unsigned)target);
    return true;
}

void bootloader_after_init(void)
{
    bootloader_state_t state = {0};
    if (!valid_layout(&state)) {
        ESP_LOGE(TAG, "unexpected partition layout; no slot/counter writes");
        return;
    }
    uint32_t previous;
    if (!counter_read(&previous))
        return;
    // EN/reset normally reports POWERON_RESET on S3. Code 2 is external reset;
    // USB/JTAG, software, deep-sleep and watchdog resets must never count.
    int reason = (int)esp_rom_get_reset_reason(0);
    uint32_t count = ss_next_count(previous, reason == 1 || reason == 2);
    if (!count) {
        if (previous)
            counter_write(0);
        return;
    }
    if (count == 3) {
        if (counter_write(0) && !select_other_slot(&state))
            ESP_LOGE(TAG, "slot change rejected; continuing normal boot");
        return;
    }
    if (!counter_write(count))
        return;
    ESP_LOGI(TAG, "rapid boot %u/3; waiting %u ms", (unsigned)count, SETTLE_MS);
    for (unsigned ms = 0; ms < SETTLE_MS; ++ms)
        esp_rom_delay_us(1000);
    if (!counter_write(0))
        ESP_LOGE(TAG, "could not clear boot counter");
}
