#include "fw.h"

typedef void (*Handler)(int);

NOINLINE static void HandleRead(int x) { g_pressure = x + 7; }

NOINLINE static void HandleErase(int x) {
  RaisePressure(x);
  g_pressure = GcManager::Evaluate(x) * 3;
}

NOINLINE static void OnTimer(int x) { g_job.state = x; }

extern "C" NOINLINE void Forgotten(int x) { g_pressure = x - 9; }

#if FEATURE_GC == 0
void SimulatorOnly() { HandleRead(1); }
#endif

extern const Handler g_handlers[];
const Handler g_handlers[] = {
    HandleRead,
    HandleErase,
};

__attribute__((section(".ov0"))) NOINLINE int LoadMap(int x) { return x * g_pressure; }
__attribute__((section(".ov1"))) NOINLINE int EraseMap(int x) { return x - g_pressure; }

NOINLINE void Dispatch(int command) { g_handlers[command & 1](command); }

// The last call becomes a jump.
NOINLINE void Forward(int command) {
  g_pressure = command;
  Dispatch(command + 1);
}

extern "C" void Reset_Handler() {
  g_job.pfStart = OnTimer;
  Forward(LoadMap(2));
  g_pressure = EraseMap(3);
  g_job.pfStart(1);
  for (;;) {
  }
}
