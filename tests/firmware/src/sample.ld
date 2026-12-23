/* calls.axf is built from this folder with clang and ld.lld:
   clang++ --target=thumbv7em-none-eabi -mcpu=cortex-m7 -O2 -gdwarf-3 -g -fdebug-macro -fno-exceptions -fno-rtti
     -ffile-prefix-map=<this folder>=C:/build/fw -c gc.cpp dispatch.cpp
   ld.lld -z max-page-size=16 -T sample.ld gc.o dispatch.o -o ../calls.axf */
ENTRY(Reset_Handler)
SECTIONS {
  ER_VECTORS 0x0 : { LONG(0x20001000) LONG(Reset_Handler | 1) }
  ER_MAIN 0x1000 : { KEEP(*(.text*)) KEEP(*(.rodata*)) }
  OVERLAY 0x23000 : AT(0x8000) {
    ER_OVERLAY_0 { KEEP(*(.ov0)) }
    ER_OVERLAY_1 { KEEP(*(.ov1)) }
  }
  RW_DATA 0x20000000 : { *(.data*) *(.bss*) }
  /DISCARD/ : { *(.ARM.ex*) *(.comment) }
}
