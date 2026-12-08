ENTRY(a7cr_sync_entry)
SECTIONS {
 . = 0x3e96000;
 .code : { KEEP(*(.entry)) KEEP(*(.factory)) *(.text*) *(.rodata*) }
 /DISCARD/ : { *(.comment*) *(.eh_frame*) *(.note*) }
}
a7cr_sd_open = 0x367f67c;
a7cr_sd_close = 0x367f69c;
a7cr_sd_read = 0x367f6b0;
a7cr_sd_write = 0x367f6ec;
a7cr_dlsym = 0x165e8f0;
a7cr_once = 0x8ec7acc;
