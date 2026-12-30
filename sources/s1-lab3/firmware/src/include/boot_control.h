/* Lab2. Included once by app_main.c, and by the standalone host tests. */
#pragma once
#define SAFE_MODE_BOOTS 5
#define SAFE_MODE_STABLE_S 1800u
uint8_t g_safe_mode, g_resume_request, g_start_count;
uint32_t g_uptime_s;
static uint32_t uptime_tick, stable_since, requested_tick;
static uint8_t resume_pending, clear_due;

static uint8_t boot_read(void) {
    uint8_t n = 0;
    if (nv_flashReadNew(1, NV_MODULE_APP, NV_ITEM_APP_BOOT_CNT, 1, &n) != NV_SUCC || n == 0xff)
        return 0;
    return n;
}

static uint8_t boot_save(uint8_t n) {
    return nv_flashWriteNew(1, NV_MODULE_APP, NV_ITEM_APP_BOOT_CNT, 1, &n) == NV_SUCC;
}

static void safe_mode_check(void) {
    uint8_t n = boot_read();
    g_start_count = n < SAFE_MODE_BOOTS ? n + 1 : SAFE_MODE_BOOTS;
    g_safe_mode = g_start_count >= SAFE_MODE_BOOTS;
    if (n != g_start_count) boot_save(g_start_count);
    uptime_tick = clock_time();
    g_uptime_s = stable_since = 0;
    resume_pending = g_resume_request = 0;
    clear_due = 1;
}

static uint8_t can_resume(void) {
    return g_safe_mode && zb_isDeviceJoinedNwk() && !zb_isDeviceFactoryNew() &&
           bdb_isIdle() && zcl_attr_imageUpgradeStatus == 0;
}

void app_request_resume(void) {
    if (!resume_pending && can_resume()) {
        requested_tick = clock_time();
        resume_pending = 1;
    }
}

static void boot_poll(void) {
    uint32_t now = clock_time();
    uint32_t second = (uint32_t)sys_tick_per_us * 1000000u;
    while ((uint32_t)(now - uptime_tick) >= second) {
        uptime_tick += second;
        g_uptime_s++;
    }
    if (resume_pending && (uint32_t)(now - requested_tick) >= second / 2) {
        resume_pending = 0;
        if (can_resume()) {
            /* The normal 30 min timeout may already have cleared NV. A failed
             * manual attempt must still boot in recovery on the next reset. */
            if (boot_read() != SAFE_MODE_BOOTS && !boot_save(SAFE_MODE_BOOTS)) return;
            if (boot_read() != SAFE_MODE_BOOTS) return;
            stable_since = g_uptime_s;
            clear_due = 1;
            app_radar_resume();
            g_safe_mode = 0;
        }
    }
    if (clear_due && g_uptime_s - stable_since >= SAFE_MODE_STABLE_S &&
        zcl_attr_imageUpgradeStatus == 0) {
        clear_due = 0;
        boot_save(0);
    }
}
