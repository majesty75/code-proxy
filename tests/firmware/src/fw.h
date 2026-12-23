#pragma once
#define FEATURE_GC 1
#define FREE_LIMIT (4 + 1)
#define NOINLINE __attribute__((noinline))

enum JobState { JOB_IDLE, JOB_RUN = 3, JOB_STOP };

struct Job {
  int state;
  void (*pfStart)(int);
};

class GcManager {
 public:
  static int Evaluate(int freeBlocks);
  static void Recover(int block);
};

extern volatile int g_pressure;
extern Job g_job;

static inline __attribute__((always_inline)) void RaisePressure(int by) {
  g_pressure = g_pressure + by;
}
