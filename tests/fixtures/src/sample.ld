ENTRY(Reset_Handler)
SECTIONS {
  ER_MAIN 0x1000 : { KEEP(*(.text*)) }
  OVERLAY 0x23000 : AT(0x8000) {
    ER_OVERLAY_0 { KEEP(*(.ov0)) }
    ER_OVERLAY_1 { KEEP(*(.ov1)) }
  }
  RW_DATA 0x20000000 : { *(.data*) *(.bss*) }
  /DISCARD/ : { *(.ARM.exidx*) *(.comment) }
}
