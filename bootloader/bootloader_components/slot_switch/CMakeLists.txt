idf_component_register(SRCS "hook.c" INCLUDE_DIRS "."
                       PRIV_REQUIRES bootloader_support esp_rom spi_flash)
# Hook entry points are weak in IDF. Keep this archive linked into the bootloader.
target_link_libraries(${COMPONENT_LIB} INTERFACE "-u bootloader_hooks_include")
