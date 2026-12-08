ENTRY(a7cr_sync_entry)
SECTIONS {
 . = 0x3e90310;
 .code : { KEEP(*(.entry)) *(.text*) *(.rodata*) }
 /DISCARD/ : { *(.comment*) *(.eh_frame*) *(.note*) }
}
a7cr_sd_open = 0x367f67c;
a7cr_sd_close = 0x367f69c;
a7cr_sd_read = 0x367f6b0;
a7cr_languages = 0x3e94d0c;
