#ifndef MTB_TASKS_H
#define MTB_TASKS_H

#include "mtb_shared_state.h"

void mtb_task_serial(void *argument);
void mtb_task_sensors(void *argument);
void mtb_task_esc(void *argument);
void mtb_task_safety(void *argument);

#endif
