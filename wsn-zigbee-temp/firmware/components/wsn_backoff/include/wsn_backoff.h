#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @file wsn_backoff.h
 * @brief Application-layer Collision Avoidance & Retransmission Backoff
 *
 * Complements IEEE 802.15.4 MAC Unslotted CSMA/CA:
 *  1. At PHY/MAC layer, ESP32-H2/C6 IEEE 802.15.4 hardware runs Unslotted CSMA/CA
 *     (NB=0, BE=macMinBE..macMaxBE, random delay in [0, 2^BE - 1] * 320 us,
 *     CCA check over 8 symbols = 128 us, MAC ACK turnaround 192 us).
 *     Wireless transceivers use CSMA/CA rather than CSMA/CD because half-duplex
 *     RF radios cannot detect collisions at the receiver while transmitting
 *     (TX/RX power ratio > 80 dB) and because of the Hidden Terminal problem.
 *
 *  2. At Multi-Hop / Application layer, simultaneous periodic wake-ups of N sensor
 *     nodes cause multi-hop funneling congestion at Relays and Coordinator (Test T4).
 *     This module implements:
 *       - Periodic Desynchronization Jitter: T_next = T_base +/- rand(jitter_pct)
 *       - Truncated Binary Exponential Backoff (BEB) with full random jitter
 *         for end-to-end Application ACK retries.
 */

typedef struct {
    uint32_t min_backoff_ms;    /* Initial retry window base (e.g. 250 ms) */
    uint32_t max_backoff_ms;    /* Truncation cap (e.g. 4000 ms) */
    uint8_t  max_retries;       /* Max application retries (e.g. 3) */
    uint8_t  attempt;           /* Current retry count (0 = initial transmission) */
} wsn_backoff_t;

/**
 * @brief Initialize backoff state machine.
 */
void wsn_backoff_init(wsn_backoff_t *bo, uint32_t min_ms, uint32_t max_ms, uint8_t max_retries);

/**
 * @brief Reset attempt counter after successful delivery or before a new packet.
 */
void wsn_backoff_reset(wsn_backoff_t *bo);

/**
 * @brief Advance retry counter and compute next BEB wait time in milliseconds.
 * @param bo            Backoff state.
 * @param out_delay_ms  Computed random delay in [min_ms * 2^(k-1) / 2, min(max_ms, min_ms * 2^k)].
 * @return true if another retry is permitted (attempt <= max_retries), false if exhausted.
 */
bool wsn_backoff_next_delay(wsn_backoff_t *bo, uint32_t *out_delay_ms);

/**
 * @brief Add uniform random jitter (+/- jitter_pct %) to a periodic interval
 *        to prevent multi-node periodic collision synchronization.
 * @param base_ms       Nominal period in ms.
 * @param jitter_pct    Percentage jitter (e.g. 10 means +/- 10%).
 * @return Jittered period in ms (at least 200 ms).
 */
uint32_t wsn_jitter_period_ms(uint32_t base_ms, uint8_t jitter_pct);

#ifdef __cplusplus
}
#endif
