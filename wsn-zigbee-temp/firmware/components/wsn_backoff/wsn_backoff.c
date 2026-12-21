#include "wsn_backoff.h"
#include "esp_random.h"

void wsn_backoff_init(wsn_backoff_t *bo, uint32_t min_ms, uint32_t max_ms, uint8_t max_retries)
{
    if (!bo) {
        return;
    }
    bo->min_backoff_ms = (min_ms > 0) ? min_ms : 200U;
    bo->max_backoff_ms = (max_ms >= bo->min_backoff_ms) ? max_ms : bo->min_backoff_ms;
    bo->max_retries = max_retries;
    bo->attempt = 0;
}

void wsn_backoff_reset(wsn_backoff_t *bo)
{
    if (bo) {
        bo->attempt = 0;
    }
}

bool wsn_backoff_next_delay(wsn_backoff_t *bo, uint32_t *out_delay_ms)
{
    if (!bo || bo->attempt >= bo->max_retries) {
        return false;
    }
    bo->attempt++;

    /* Truncated Binary Exponential Backoff: W_k = min(max_ms, min_ms * 2^attempt) */
    uint8_t shift = (bo->attempt > 10) ? 10 : bo->attempt;
    uint64_t window = (uint64_t)bo->min_backoff_ms << shift;
    if (window > bo->max_backoff_ms) {
        window = bo->max_backoff_ms;
    }
    uint32_t half = (uint32_t)(window / 2U);
    uint32_t span = (uint32_t)window - half;
    uint32_t delay = half + ((span > 0) ? (esp_random() % (span + 1U)) : 0U);
    if (out_delay_ms) {
        *out_delay_ms = (delay > 20U) ? delay : 20U;
    }
    return true;
}

uint32_t wsn_jitter_period_ms(uint32_t base_ms, uint8_t jitter_pct)
{
    if (jitter_pct == 0 || base_ms < 200U) {
        return (base_ms < 200U) ? 200U : base_ms;
    }
    if (jitter_pct > 40U) {
        jitter_pct = 40U;
    }
    uint32_t delta = (uint32_t)(((uint64_t)base_ms * jitter_pct) / 100ULL);
    if (delta == 0) {
        return base_ms;
    }
    uint32_t r = esp_random() % (2U * delta + 1U);
    int64_t val = (int64_t)base_ms - (int64_t)delta + (int64_t)r;
    return (val < 200) ? 200U : (uint32_t)val;
}
