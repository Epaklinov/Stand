#include "mtb_safety_policy.h"
#include "mtb_messages.h"

_Static_assert(MTB_ARM_RESULT_OK == MTB_COMMAND_RESULT_OK, "ARM OK result mismatch");
_Static_assert(MTB_ARM_RESULT_INVALID == MTB_COMMAND_RESULT_INVALID, "ARM INVALID result mismatch");
_Static_assert(MTB_ARM_RESULT_NOT_ARMED == MTB_COMMAND_RESULT_NOT_ARMED, "ARM NOT_ARMED result mismatch");
_Static_assert(MTB_ARM_RESULT_SAFETY_INHIBIT == MTB_COMMAND_RESULT_SAFETY_INHIBIT, "ARM safety result mismatch");
_Static_assert(MTB_ARM_RESULT_OUTPUT_DISABLED == MTB_COMMAND_RESULT_OUTPUT_DISABLED, "ARM output result mismatch");
_Static_assert(MTB_ARM_RESULT_REPLAY == MTB_COMMAND_RESULT_REPLAY, "ARM replay result mismatch");
_Static_assert(MTB_ARM_RESULT_HOST_DISCONNECTED == MTB_COMMAND_RESULT_HOST_DISCONNECTED, "ARM host result mismatch");
_Static_assert(MTB_ARM_RESULT_ALREADY_ARMED == MTB_COMMAND_RESULT_ALREADY_ARMED, "ARM already-armed result mismatch");

#include <assert.h>
#include <stdio.h>
#include <stddef.h>

#define HEARTBEAT_TIMEOUT_MS 1500u
#define OVERCURRENT_TRIP_MA 30000u
#define OVERTEMPERATURE_TRIP_CENTI_C 8000

static mtb_safety_input_t safe_input(void) {
    mtb_safety_input_t input = {0};
    input.host_connected = true;
    input.hardware_interlock_configured = true;
    input.last_host_heartbeat_ms = 10000u;
    input.current_ma = 1000u;
    input.temperature_centi_c = 2500;
    return input;
}

static mtb_safety_decision_t evaluate(const mtb_safety_input_t *input, uint64_t now_ms) {
    return mtb_safety_evaluate(
        input,
        now_ms,
        HEARTBEAT_TIMEOUT_MS,
        OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C
    );
}

static void test_heartbeat_timeout_boundary(void) {
    mtb_safety_input_t input = safe_input();
    mtb_safety_decision_t decision = evaluate(&input, 11500u);

    assert(!decision.host_heartbeat_timeout);
    assert(!decision.latch_safety_fault);
    assert(!decision.inhibit_output);

    decision = evaluate(&input, 11501u);
    assert(decision.host_heartbeat_timeout);
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_clock_regression_does_not_underflow(void) {
    mtb_safety_input_t input = safe_input();
    mtb_safety_decision_t decision = evaluate(&input, 9999u);

    assert(!decision.host_heartbeat_timeout);
}

static void test_overcurrent_trip_boundary(void) {
    mtb_safety_input_t input = safe_input();
    mtb_safety_decision_t decision;

    input.current_ma = OVERCURRENT_TRIP_MA;
    decision = evaluate(&input, 10500u);
    assert(!decision.overcurrent_trip);
    assert(!decision.latch_safety_fault);

    input.current_ma = OVERCURRENT_TRIP_MA + 1u;
    decision = evaluate(&input, 10500u);
    assert(decision.overcurrent_trip);
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_overtemperature_trip_boundary(void) {
    mtb_safety_input_t input = safe_input();
    mtb_safety_decision_t decision;

    input.temperature_centi_c = OVERTEMPERATURE_TRIP_CENTI_C;
    decision = evaluate(&input, 10500u);
    assert(!decision.overtemperature_trip);

    input.temperature_centi_c = OVERTEMPERATURE_TRIP_CENTI_C + 1;
    decision = evaluate(&input, 10500u);
    assert(decision.overtemperature_trip);
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_sensor_fault_inhibits_output(void) {
    mtb_safety_input_t input = safe_input();
    input.sensor_fault = true;

    const mtb_safety_decision_t decision = evaluate(&input, 10500u);
    assert(!decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_disconnected_host_inhibits_output(void) {
    mtb_safety_input_t input = safe_input();
    input.host_connected = false;

    const mtb_safety_decision_t decision = evaluate(&input, 10500u);
    assert(decision.inhibit_output);
    assert(!decision.host_heartbeat_timeout);
}

static void test_unconfigured_interlock_fails_closed(void) {
    mtb_safety_input_t input = safe_input();
    input.hardware_interlock_configured = false;

    const mtb_safety_decision_t decision = evaluate(&input, 10500u);
    assert(decision.inhibit_output);
}

static void test_latched_fault_cannot_be_cleared_by_healthy_inputs(void) {
    mtb_safety_input_t input = safe_input();
    input.safety_latched = true;

    const mtb_safety_decision_t decision = evaluate(&input, 10500u);
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_estop_latches_fault(void) {
    mtb_safety_input_t input = safe_input();
    input.hardware_estop_active = true;

    const mtb_safety_decision_t decision = evaluate(&input, 10500u);
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

static void test_arm_policy_requires_all_interlocks(void) {
    mtb_safety_input_t input = safe_input();

    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x12345678u, 0u
    ) == MTB_ARM_RESULT_OK);

    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, false, 0x12345679u, 0u
    ) == MTB_ARM_RESULT_OUTPUT_DISABLED);

    input.sensor_fault = true;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Au, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.last_host_heartbeat_ms = 10000u;
    assert(mtb_safety_evaluate_arm(
        &input, 11501u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Du, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.current_ma = OVERCURRENT_TRIP_MA + 1u;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Eu, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.temperature_centi_c = OVERTEMPERATURE_TRIP_CENTI_C + 1;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Fu, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.safety_latched = true;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x12345670u, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.hardware_interlock_configured = false;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Bu, 0u
    ) == MTB_ARM_RESULT_SAFETY_INHIBIT);

    input = safe_input();
    input.host_connected = false;
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x1234567Cu, 0u
    ) == MTB_ARM_RESULT_HOST_DISCONNECTED);

    input = safe_input();
    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x12345678u, 0x12345678u
    ) == MTB_ARM_RESULT_REPLAY);

    assert(mtb_safety_evaluate_arm(
        &input, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0u, 0u
    ) == MTB_ARM_RESULT_INVALID);

    assert(mtb_safety_evaluate_arm(
        NULL, 10500u, HEARTBEAT_TIMEOUT_MS, OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C, true, 0x12345671u, 0u
    ) == MTB_ARM_RESULT_INVALID);
}

static void test_null_input_fails_closed(void) {
    const mtb_safety_decision_t decision = mtb_safety_evaluate(
        NULL,
        0u,
        HEARTBEAT_TIMEOUT_MS,
        OVERCURRENT_TRIP_MA,
        OVERTEMPERATURE_TRIP_CENTI_C
    );
    assert(decision.latch_safety_fault);
    assert(decision.inhibit_output);
}

int main(void) {
    test_heartbeat_timeout_boundary();
    test_clock_regression_does_not_underflow();
    test_overcurrent_trip_boundary();
    test_overtemperature_trip_boundary();
    test_sensor_fault_inhibits_output();
    test_disconnected_host_inhibits_output();
    test_unconfigured_interlock_fails_closed();
    test_latched_fault_cannot_be_cleared_by_healthy_inputs();
    test_estop_latches_fault();
    test_arm_policy_requires_all_interlocks();
    test_null_input_fails_closed();
    puts("firmware safety policy tests: OK");
    return 0;
}
