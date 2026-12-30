/* Lab2 boot, recovery and ZCL command filtering. Host stubs, no radio. */
#define main old_main
#include "test_glue.c"
#undef main
#define NV_ITEM_APP_BOOT_CNT 0x2e
static uint8_t zcl_attr_imageUpgradeStatus;
#include "boot_control.h"

#define ZCL_WRITE 1
#define ZCL_CMD_WRITE 2
#define ZCL_CMD_WRITE_UNDIVIDED 3
#define ZCL_CMD_WRITE_NO_RSP 5
#define ZCL_FRAME_CLIENT_SERVER_DIR 0
#define ZCL_DATA_TYPE_UINT8 0x20
#define UNICAST_MSG(p) ((p)->indInfo.dst_addr<0xfff8)
typedef struct { uint16_t attrID; uint8_t dataType; uint8_t *attrData; } zclWriteRec_t;
typedef struct { uint8_t numAttr; zclWriteRec_t attrList[2]; } zclWriteCmd_t;
typedef struct { struct { uint16_t cluster_id, src_short_addr, dst_addr; uint8_t dst_ep; } indInfo; } APS;
typedef struct {
    APS *msg;
    void *attrCmd;
    uint16_t dataLen;
    struct { struct { struct {uint8_t dir, manufSpec;} bf; } frmCtrl; uint8_t cmd; } hdr;
} zclIncoming_t;
#include "../src/zcl_appCb.c"

static void advance_ms(uint32_t n) {
    while (n > 0) {
        uint32_t step = n>1000 ? 1000 : n;
        vt_ms += step;
        boot_poll();
        n -= step;
    }
}

int main(void) {
    uint8_t one=1;
    APS a = {.indInfo={0x406,0,1,1}};
    zclWriteCmd_t w = {.numAttr=1,.attrList={{0xf010,0x20,&one}}};
    zclIncoming_t z = {.msg=&a,.attrCmd=&w,.dataLen=4,.hdr={.cmd=2}};
    txlog=tmpfile();
    if (!txlog) return 2;
    joined=true; factory_new=false; bdb_idle=true;
    for (int i=1;i<=5;i++) {
        safe_mode_check();
        CHECK_EQ(g_safe_mode,i==5);
        CHECK_EQ(g_start_count,i);
    }
    advance_ms(1800000);
    CHECK_EQ(g_uptime_s,1800);
    CHECK_EQ(boot_read(),0);
    CHECK_EQ(g_safe_mode,1);
    for(int i=0;i<10;i++) {
        g_resume_request=1;
        a.indInfo.src_short_addr=i==0 ? 0x1234 : 0;
        a.indInfo.dst_addr=i==1 ? 0xffff : 1;
        zcl_attr_imageUpgradeStatus=(i==2);
        z.dataLen=i==3 ? 5 : 4;
        w.numAttr=i==4 ? 2 : 1;
        one=i==5 ? 2 : 1;
        z.hdr.cmd=i==6 ? 5 : 2;
        bdb_idle=i!=7;
        w.attrList[0].dataType=i==8 ? 0x21 : 0x20;
        joined=i!=9;
        app_zclProcessIncomingMsg(&z);
        CHECK_EQ(g_resume_request,0);
        CHECK_EQ(resume_pending,0);
    }
    joined=true;
    g_resume_request=1; app_zclProcessIncomingMsg(&z);
    CHECK_EQ(resume_pending,1);
    advance_ms(499); CHECK_EQ(g_safe_mode,1);
    zcl_attr_imageUpgradeStatus=1; advance_ms(1); CHECK_EQ(g_safe_mode,1);
    zcl_attr_imageUpgradeStatus=0;
    advance_ms(1000); CHECK_EQ(g_safe_mode,1);
    g_resume_request=1; app_zclProcessIncomingMsg(&z);
    advance_ms(500); CHECK_EQ(g_safe_mode,0);
    CHECK_EQ(boot_read(),5);
    g_resume_request=1; app_zclProcessIncomingMsg(&z);
    CHECK_EQ(resume_pending,0);
    mcu_alive=1; uart_rate=9600;
    mcu_send(TUYA_CMD_NET_RESET,&one,1);
    app_radar_task(); advance_ms(750); run_timers();
    CHECK_EQ(factory_resets,0);
    CHECK_EQ(g_uart_connected,0);
    safe_mode_check(); CHECK_EQ(g_safe_mode,1);
    advance_ms(1801000); safe_mode_check(); CHECK_EQ(g_safe_mode,0);
    CHECK_EQ(g_start_count,1);
    fclose(txlog);
    printf("Lab2 recovery checks=%d failures=%d\n", checks, fails);
    return fails?1:0;
}
