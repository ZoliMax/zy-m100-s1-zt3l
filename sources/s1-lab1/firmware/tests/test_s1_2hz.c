/* Synthetic 2 Hz UART exercise for the S_1. This covers the application,
 * not baud timing, DMA, CPU utilisation, the Zigbee stack or GD32 sampling. */
#ifndef RADAR_S1_ONLY
#error Use -DRADAR_S1_ONLY
#endif
#define main unused_24g_main
#include "test_glue.c"
#undef main

static void advance_ms(int ms) {
    while (ms > 0) {
        int step = ms > 10 ? 10 : ms;
        vt_ms += step;
        app_radar_task();
        ms -= step;
    }
}

int main(void) {
    const uint8_t pid[] = "{\"p\":\"sxm7l9xa\",\"v\":\"5.8.1\"}\1";
    txlog=tmpfile();
    if (!txlog) return 2;
    joined=true; factory_new=false;
    app_radar_init();
    app_radar_net_status(TUYA_NET_JOINED);
    uart_rate=9600; /* disable only the upstream fake 24GV2 response loop */
    advance_ms(40);
    mcu_send(TUYA_CMD_PRODUCT_INFO,pid,sizeof(pid)-1);
    advance_ms(100);
    for (int pass=0; pass<2; ++pass) {
        int prev=0, edges=0, expected=0, prev_sent=dist_reports;
        if (pass) {
            g_zcl_radarAttrs.dist_interval_s=30;
            g_zcl_radarAttrs.dist_deadband_cm=25;
            app_radar_attr_written(ATTRID_RADAR_DIST_INTERVAL);
        }
        for (int i=0; i<7200; i++) {
            int present=(i%240)<120;
            int cm=present ? 100+i%275 : 0;
            int lux=2+(i/15)%100;
            /* Burst of three DPs every 500 ms, including redundant occupancy. */
            mcu_report(109,TUYA_DP_VALUE,cm);
            mcu_report(104,TUYA_DP_VALUE,lux);
            mcu_report(105,TUYA_DP_ENUM,present);
            advance_ms(500);
            CHECK_EQ(g_zcl_radarAttrs.distance_cm,cm);
            CHECK_EQ(g_zcl_radarAttrs.occupancy,present);
            CHECK_EQ(g_zcl_illuminanceAttrs.measuredValue,radar_lux_to_zcl(lux));
            CHECK_EQ(g_zcl_radarAttrs.lux_age_s,0);
            if (present!=prev) expected++;
            if (g_zcl_radarAttrs.occupancy!=prev) edges++;
            prev=present;
        }
        int reports=dist_reports-prev_sent;
        CHECK_EQ(edges,expected);
        CHECK_EQ(edges,60);
        CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_REPORT_ASYNC],21600*(pass+1));
        CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_WRITE],0);
        if (pass) CHECK(reports>0 && reports<=120); else CHECK_EQ(reports,0);
        printf("2 Hz per DP, 1 simulated hour: 21600 DPs, %d presence edges, %d distance reports (interval %d s).\n",
               edges,reports,pass ? 30:0);
    }
    fclose(txlog);
    printf("2 Hz tests: %d checks, %d failures\n",checks,fails);
    return fails?1:0;
}
