/* Host-only replay. Reuse the SDK/UART stand-ins, with their 24GV2 MCU disabled.
 * The scheduler for ZCL reports in the Telink library is NOT emulated. */
#ifndef RADAR_S1_ONLY
#error Compile this test with -DRADAR_S1_ONLY
#endif
#define main upstream_glue_tests
#include "test_glue.c"
#undef main

static void pump(unsigned ms) {
    do {
        unsigned step = ms > 20 ? 20 : ms;
        vt_ms += step;
        ms -= step;
        app_radar_task();
    } while (ms);
}

int main(void) {
    FILE *input = fopen("s1.frames", "r");
    char hex[300], product[16];
    unsigned t, value, n = 0, accepted = 0, valid = 0, seen[256] = {0};
    int edges = 0, lux = 0, settings = 0;
    tuya_parser_t parser = {0};
    radar_t r;
    txlog = tmpfile();
    if (!input || !txlog) return 2;
    joined = true;
    factory_new = false;
    mcu_alive = 0;
    app_radar_init();
    app_radar_net_status(TUYA_NET_JOINED);
    CHECK_EQ(g_zcl_radarAttrs.lux_age_s, 65535);
    CHECK_EQ(g_zcl_illuminanceAttrs.measuredValue, 65535);
    /* No need to wait a full second to find out which MCU is attached. */
    pump(25);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_PRODUCT_INFO], 1);
    radar_init(&r, NULL, 0, 25);
    while (fscanf(input, "%u %299s", &t, hex) == 2) {
        size_t len = strlen(hex);
        t += 25;
        if (len % 2 || t < vt_ms) return 3;
        pump((unsigned)(t - vt_ms));
        n++;
        for (size_t i = 0; i < len; i += 2) {
            if (sscanf(hex + i, "%2x", &value) != 1) return 4;
            to_module[tm_head++ % sizeof(to_module)] = value;
            if (!tuya_parser_feed(&parser, value)) continue;
            valid++;
            const tuya_frame_t *f = &parser.frame;
            if (f->cmd == TUYA_CMD_PRODUCT_INFO) {
                tuya_product_id(f->data, f->len, product, sizeof(product));
                CHECK(!strcmp(product, "sxm7l9xa"));
                radar_init(&r, radar_variant_find(product), 0, 25);
                CHECK(r.v != NULL);
            } else {
                uint16_t off = 0;
                tuya_dp_t dp;
                CHECK_EQ(f->cmd, TUYA_CMD_DP_REPORT_ASYNC);
                if (!tuya_dp_next(f->data, f->len, &off, &dp) || off != f->len) return 5;
                uint16_t changed = radar_on_dp(&r, &dp, t);
                seen[dp.id]++;
                if (changed) accepted++;
                if (changed & RADAR_CHG_PRESENCE) edges++;
                if (changed & RADAR_CHG_ILLUMINANCE) lux++;
                if (changed & RADAR_CHG_SETTINGS) settings++;
                CHECK(!(changed & (RADAR_CHG_STATE | RADAR_REPORT_DISTANCE)));
            }
        }
        /* Drive the actual app glue separately, through its UART parser. */
        pump(0);
        CHECK_EQ(g_zcl_radarAttrs.occupancy, r.presence);
        CHECK_EQ(g_zcl_radarAttrs.distance_cm, r.distance_cm);
        if (r.known & RADAR_CHG_ILLUMINANCE)
            CHECK_EQ(g_zcl_illuminanceAttrs.measuredValue, radar_lux_to_zcl(r.illuminance_lux));
        if (parser.frame.cmd == 6 && parser.frame.data[0] == 104)
            CHECK_EQ(g_zcl_radarAttrs.lux_age_s, 0);
    }
    fclose(input);
    CHECK_EQ(n, 251);
    CHECK_EQ(valid, n);
    CHECK_EQ(r.dp_frames, 250);
    CHECK_EQ(r.dp_dropped, 241);
    CHECK_EQ(accepted, 9);
    CHECK_EQ(edges, 2);
    CHECK_EQ(lux, 2);
    CHECK_EQ(settings, 5);
    CHECK_EQ(seen[109], 204);
    CHECK_EQ(dist_reports, 0);
    CHECK_EQ(g_zcl_radarAttrs.move_sens, 5);
    CHECK_EQ(g_zcl_radarAttrs.range_max_cm, 465);
    CHECK_EQ(g_zcl_radarAttrs.timeout_ds, 45);
    CHECK_EQ(g_zcl_radarAttrs.delay_ds, 0);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_WRITE], 0);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_QUERY], 0);
    printf("S1 replay: %u DPs, %u changed (%d occupancy, %d lux, %d settings), "
           "%u distance samples, %d distance reports.\n",
           (unsigned)r.dp_frames, accepted, edges, lux, settings, seen[109], dist_reports);
    uint16_t age = g_zcl_radarAttrs.lux_age_s;
    pump(5000);
    CHECK_EQ(g_zcl_radarAttrs.lux_age_s, age + 5);
    mcu_alive = 1;
    uart_rate = 9600; /* enable fixture injection without the simulated 24GV2 loopback */
    mcu_report(104, TUYA_DP_ENUM, 2);
    pump(0);
    CHECK_EQ(g_zcl_radarAttrs.lux_age_s, age + 5);
    mcu_report(104, TUYA_DP_VALUE, 2);
    pump(0);
    CHECK_EQ(g_zcl_radarAttrs.lux_age_s, 0);
    mcu_report(106, TUYA_DP_VALUE, 0);
    pump(30000);
    CHECK_EQ(g_zcl_radarAttrs.move_sens, 0);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_WRITE], 0);
    g_zcl_radarAttrs.delay_ds = 25;
    app_radar_attr_written(ATTRID_RADAR_DELAY_DS);
    pump(80);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_WRITE], 1);
    g_zcl_radarAttrs.timeout_ds = 0;
    app_radar_attr_written(ATTRID_RADAR_TIMEOUT_DS);
    pump(80);
    CHECK_EQ(g_zcl_radarAttrs.timeout_ds, 45);
    CHECK_EQ(tx_by_cmd[TUYA_CMD_DP_WRITE], 1);
    fclose(txlog);
    printf("S1 checks: %d, failures: %d\n", checks, fails);
    return fails ? 1 : 0;
}
