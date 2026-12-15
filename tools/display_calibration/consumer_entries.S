/* Normal AAPCS adapters for the examined A7CR display caller. */
.syntax unified
.thumb
.text
.align 2
.global dc_matrix_entry
.type dc_matrix_entry,%function
.thumb_func
dc_matrix_entry:
    mov r2, r4
    subw r3, r0, #0x128
    b.w dc_matrix
.size dc_matrix_entry, .-dc_matrix_entry

.align 2
.global dc_gamma_entry
.type dc_gamma_entry,%function
.thumb_func
dc_gamma_entry:
    mov r2, r4
    b.w dc_gamma
.size dc_gamma_entry, .-dc_gamma_entry

.align 2
.global dc_rgb_entry
.type dc_rgb_entry,%function
.thumb_func
dc_rgb_entry:
    push {r4, lr}
    bl dc_rgb
    pop {r4, pc}
.size dc_rgb_entry, .-dc_rgb_entry
