#include "gw_time.h"
#include <sys/time.h>
#include <time.h>
#include "esp_log.h"
#include "esp_netif_sntp.h"
#include "esp_timer.h"

static const char *TAG = "gw_time";
#define MIN_VALID_EPOCH_MS 1704067200000LL /* 2024-01-01T00:00:00Z */

static bool s_sntp_started = false;
static int64_t s_server_offset_ms = 0;

void gw_time_start_sntp(void)
{
    if (s_sntp_started) {
        return;
    }
    esp_sntp_config_t cfg = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
    if (esp_netif_sntp_init(&cfg) == ESP_OK) {
        s_sntp_started = true;
        ESP_LOGI(TAG, "SNTP client started");
    }
}

void gw_time_sync_from_server(int64_t server_epoch_ms)
{
    if (server_epoch_ms < MIN_VALID_EPOCH_MS) {
        return;
    }
    int64_t up_ms = esp_timer_get_time() / 1000LL;
    s_server_offset_ms = server_epoch_ms - up_ms;

    struct timeval tv = {
        .tv_sec  = (time_t)(server_epoch_ms / 1000LL),
        .tv_usec = (suseconds_t)((server_epoch_ms % 1000LL) * 1000LL),
    };
    settimeofday(&tv, NULL);
}

bool gw_time_is_synced(void)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    int64_t sys_ms = (int64_t)tv.tv_sec * 1000LL + (int64_t)(tv.tv_usec / 1000LL);
    return (sys_ms >= MIN_VALID_EPOCH_MS) || (s_server_offset_ms > 0);
}

int64_t gw_time_now_ms(void)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    int64_t sys_ms = (int64_t)tv.tv_sec * 1000LL + (int64_t)(tv.tv_usec / 1000LL);
    if (sys_ms >= MIN_VALID_EPOCH_MS) {
        return sys_ms;
    }
    int64_t up_ms = esp_timer_get_time() / 1000LL;
    if (s_server_offset_ms > 0) {
        return up_ms + s_server_offset_ms;
    }
    return up_ms;
}
