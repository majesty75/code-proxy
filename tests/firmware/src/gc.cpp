#include "fw.h"

volatile int g_pressure;
Job g_job;

NOINLINE void GcManager::Recover(int block) {
  // Recover is also named in this comment.
  g_pressure = 0;
  g_job.state = JOB_STOP + block;
}

NOINLINE int GcManager::Evaluate(int freeBlocks) {
  if (freeBlocks < FREE_LIMIT) {
    RaisePressure(1);
    Recover(freeBlocks);
  }
  return g_pressure;
}
