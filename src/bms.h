#ifndef BMS_H
#define BMS_H
#include <stdint.h>
#define BMS_MSG_TYPE 1
#define BMS_MSG_QUIT 98
#define BMS_MSG_END 99
#define BMS_MAX_CELLS 16
#define INJ_NONE 0
#define INJ_OV 1
#define INJ_OT 2
#define INJ_FREEZE 3
#define INJ_MM 4
#define INJ_UV 5
#define INJ_DRIFT 6
#define INJ_STUCK 7
typedef struct {
    int type;
    float cell[BMS_MAX_CELLS];
    float temp[2];
    float pack_v;
    int inj;          /* injection marker code, 0 = none */
    int ncells;       /* number of valid entries in cell[] */
    uint64_t seq;
} bms_sample_t;
#endif
