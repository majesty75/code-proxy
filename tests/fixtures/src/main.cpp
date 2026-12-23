// Tiny stand-in firmware. Two functions share one address range as overlays.
volatile int state;

__attribute__((section(".ov0"), noinline)) int overlay_read(int x) {
  if (x > 3)
    return x * 2;
  return x + 1;
}

__attribute__((section(".ov1"), noinline)) int overlay_erase(int x) {
  while (x > 0)
    x -= 3;
  return x;
}

extern "C" void Reset_Handler() {
  state = overlay_read(state);
  state += overlay_erase(state);
  for (;;) {
  }
}
