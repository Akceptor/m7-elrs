import importlib.util
from pathlib import Path
import unittest
import subprocess
spec = importlib.util.spec_from_file_location('guard', Path(__file__).resolve().parents[1] / 'tools/guard_arduino_nvs.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
class GuardTests(unittest.TestCase):
    def test_no_destructive_recovery_in_dual_mode(self):
        source = '''void initArduino() {
    esp_err_t err = nvs_flash_init();
    if(err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND){
        const esp_partition_t* partition = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_NVS, NULL);
        if (partition != NULL) {
            err = esp_partition_erase_range(partition, 0, partition->size);
            if(!err){ err = nvs_flash_init(); }
        }
    }
    if(err) { log_e("Failed to initialize NVS! Error: %u", err); }
}'''
        patched = guard.guarded_core(source)
        dual = subprocess.run(['cc', '-x', 'c', '-E', '-P', '-DM7_DUAL_BOOT=1', '-'],
                              input=patched, text=True, capture_output=True, check=True).stdout
        stock = subprocess.run(['cc', '-x', 'c', '-E', '-P', '-'],
                               input=patched, text=True, capture_output=True, check=True).stdout
        self.assertNotIn('esp_partition_erase_range(', dual)
        self.assertIn('ESP_ERROR_CHECK(err)', dual)
        self.assertIn('esp_partition_erase_range(', stock)
        self.assertEqual(guard.guarded_core(patched), patched)
    def test_unknown_core_fails_closed(self):
        with self.assertRaises(RuntimeError): guard.guarded_core('void initArduino() {}')
if __name__ == '__main__': unittest.main()
