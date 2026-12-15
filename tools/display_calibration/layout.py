"""Pinned ordinary-code and data allocations; no memory permissions are changed.

2.53 uses existing executable text padding.  2.70 uses fixed tails of existing
executable text/code sections.  Every source byte must be zero at these ranges,
and the exact complete source image is independently pinned before assembly.
"""
CP_BASE = 0x108000
CONFIG_FILE = 0x3000
STATE_FILE = 0x4800
STATE_BYTES = 336

# Section name: (virtual address, capacity, input linker sections).
LAYOUTS = {
    '2.53': {
        'module': (0xC2F590, 0x970, ('*(.text*)', '*(.rodata*)')),
    },
    '2.70': {
        'matrix': (0xC2FCEC, 0x214, ('*(.text.dc_matrix)',)),
        'misc': (0x125D00, 0x200, ('*(.text.dc_rgb)', '*(.text.selected)', '*(.text.dc_restore)', '*(.rodata*)')),
        'gamma': (0xC2F3E0, 0xB0, ('*(.text.dc_gamma)',)),
        'entries': (0x10D4A0, 0x60, ('*(.text)',)),
    },
}

CALLERS = {
    'matrix': (0x5595A8, 0xBE6CB0, 'dc_matrix_entry'),
    'gamma': (0x5595B0, 0xBE7564, 'dc_gamma_entry'),
    'gain_refresh_main': (0x5596F4, 0xBE7412, 'dc_rgb_entry'),
    'gain_refresh_a': (0xBE176C, 0xBE7412, 'dc_rgb_entry'),
    'gain_refresh_b': (0xBE181A, 0xBE7412, 'dc_rgb_entry'),
    'gain_refresh_c': (0xBE1E72, 0xBE7412, 'dc_rgb_entry'),
}
