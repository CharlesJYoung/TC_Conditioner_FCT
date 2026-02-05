# src/tempcond_main.py - Main Orchestrator for TC Conditioner FCT
# This script serves as the entry point, instantiating P470Interface from p470.py and using meter.py functions
# to coordinate a test sequence: Connect P470 → Set ch1 to mV mode → Set 75mV → Route to D9 test output →
# Connect DAQ → Clear errors → Read voltage → Compare measured vs expected → Clear errors.
# Explanation:
# - Imports: P470Interface class from src.hardware.p470 (no need for sys.path hack here, as tempcond_main.py runs from src/ via -m).
#   meter.py functions (connect_daq, read_voltage, clear_errors). Config for shared TEST_VOLTAGE_MV=75.
#   time for settle delay post-set (P470 outputs stabilize ~100ms per manual p.8 on operation).
# - Sequence: Mirrors p470.py's __main__ test but integrates DAQ read (assumes cabling: P470 D9 pins 6/7 to DAQ @101 low/high).
#   Logs via p470's logger (INFO level); adds prints for unified terminal output.
# - Run: From root (TC_Conditioner_FCT/): `python -m src.main` (tc_env active). Expects P470 logs + DAQ prints interleaved.
#   Success: "Set ch1 to 75.000 mV" → "Voltage on Meter: 0.075 V (75.0 mV)" → "Diff: 0.1 mV" (tolerance <1mV per your stub).
# - Assumptions: Single ch1 (@101 on DAQ); no save_settings() call (optional for non-persist); if route fails, read may be 0V.
#   Error handling: Skips steps on connect fails, but sequences forward.
# - Future: Threading for concurrent set/read, logfile to src/logs/, or args for ch/mv.
# Type by hand into src/tempcond_main.py, save, test—paste output for diffs/tweaks (e.g., if read=0, check ROUT:SCAN? @101 on DAQ).

import time
from src.hardware.p470 import P470Interface  # Class for Ethernet control (host/port from config)
from src.hardware.meter import connect_daq, read_voltage, clear_errors  # DAQ functions (visa_str from config)
from src.utils.config import TEST_VOLTAGE_MV  # 75 mV test value
from src.hardware.dut import DUT #all the methods from dut.py
from src.logfile.setup import TestLogger
from tests.definitions import (
    P470_OUTPUT_MV_TEST,
    DUT_INPUT_MV_TEST
)

# src/tempcond_main.py
# ... (your existing imports unchanged)

def run_test_sequence(serial_number, log_callback=None):
    """
    Orchestrate P470 set + DAQ read/compare for instrument validation.
    Optional log_callback: callable that accepts (message: str) for GUI logging.
    """

    test_logger = TestLogger(serial_number)

    # NEW: helper to enforce consistent CSV logging everywhere
    def log_step(*, event, step, result="", message="",
                 measured="", expected="", tolerance="", units=""):
        test_logger.log(
            event=event,
            step=step,
            measured=measured,
            expected=expected,
            tolerance=tolerance,
            units=units,
            result=result,
            message=message
        )

    # NEW: assume PASS unless a failure is recorded
    overall_result = "PASS"

    log_step(
        event="INFO",
        step="TEST_START",
        message="Test sequence started"
    )

    def log(msg):
        print(msg)  # Always keep console output
        if log_callback:
            log_callback(msg)

    log("==== TC Conditioner FCT Test Sequence Started ====")
    log("=========================================")
    log("Plan:")
    log("1) connect and set P470\n")
    log("2) DAQ Read/compare\n")
    log("3) error calc between P470 (Sim) and DAQ\n")
    log("4) Connect and set DUT\n")
    log("5) Read DUT and calc error, Print Pass/Fail\n")

    log("1)\n")

    p470 = P470Interface()  # Uses P470_CONFIG['host/port']
    ch = 0

    if p470.connect():  # This is your "successful connection" check
        log(f"P470 connected—Configuring ch{ch} for {P470_OUTPUT_MV_TEST['expected_mv']} mV test...")
        if (p470.set_channel_type_mv(ch) and
            p470.set_channel_value(ch, P470_OUTPUT_MV_TEST["expected_mv"]) and
            p470.route_to_test_output(ch)):
            log(f"P470 ch{ch} set/routed—Settling 1s...")
            time.sleep(1)

            log_step(  # NEW: record successful simulator setup
                event="INFO",
                step="P470_CONFIG",
                message="P470 configured and routed successfully"
            )
        else:
            log("P470 config failed—skipping to DAQ read (may read 0V)")
            overall_result = "FAIL"  # NEW
            log_step(
                event="ERROR",
                step="P470_CONFIG",
                result="FAIL",
                message="Failed during P470 configuration"
            )
    else:
        log("P470 connect failed—skipping set")
        overall_result = "FAIL"  # NEW
        log_step(
            event="ERROR",
            step="P470_CONNECT",
            result="FAIL",
            message="Failed to connect to P470"
        )

    log("\n 2) \n")
    log("DAQ connecting/reading...")

    daq = connect_daq()
    if daq:
        clear_errors(daq)
        measured_v = read_voltage(daq)
        if measured_v is not None:
            daq_measured_mv = measured_v * 1000
            expected_mv = P470_OUTPUT_MV_TEST["expected_mv"]
            tolerance = P470_OUTPUT_MV_TEST["tolerance_mv"]

            diff_mv = abs(expected_mv - daq_measured_mv)
            percent_diff = (diff_mv / expected_mv * 100) if expected_mv != 0 else 0
            status = "PASS" if diff_mv < tolerance else "FAIL"

            if status == "FAIL":
                overall_result = "FAIL"  # NEW

            seebeck_mv_per_c = 0.040
            delta_temp_c = diff_mv / seebeck_mv_per_c

            log(f"Meter Measured: {daq_measured_mv:.3f} mV | Expected: {expected_mv} mV | "
                f"\nDiff: {diff_mv:.3f} mV ({percent_diff:.2f}%) | {status}")
            log("\n 3) \n")
            log(f"Error between Meter and P470 is equivalent for Type K TC: "
                f"{delta_temp_c:.2f} °C (at {seebeck_mv_per_c * 1000:.0f} µV/°C Seebeck)")

            log(f"DAQ Measured Voltage: {daq_measured_mv:.3f} mV")  # NEW: clear DAQ ground truth print

            log_step(
                event="MEASURE",
                step="DAQ_READ",
                measured=f"{daq_measured_mv:.3f}",
                expected=f"{expected_mv}",
                tolerance=f"{tolerance}",
                units=P470_OUTPUT_MV_TEST["units"],
                result=status,
                message=f"Diff={diff_mv:.3f} mV ({percent_diff:.2f}%)"
            )


        else:
            log("DAQ read failed—no comparison")
            overall_result = "FAIL"  # NEW
            log_step(
                event="ERROR",
                step="DAQ_READ",
                result="FAIL",
                message="DAQ read returned None"
            )
        clear_errors(daq)
        daq.close()
    else:
        log("DAQ connect failed—no read")
        overall_result = "FAIL"  # NEW
        log_step(
            event="ERROR",
            step="DAQ_CONNECT",
            result="FAIL",
            message="Failed to connect to DAQ"
        )

    # Reconnect P470 if needed for DUT phase
    if p470.connect():
        log("P470 connected to application again!--routing stimulus back to DUT")
        p470.UNroute_to_test_output()
    else:
        log("P470 failed to reconnect to app")

    time.sleep(5)
    p470.UNroute_to_test_output()


    log(f"Stimulus that was sent to DUT is: {daq_measured_mv:.3f} mV (post-relay restore)")

    dut = DUT()
    log("\n 4) \n")
    if dut.connect():
        log("SUCCESS! DUT connected-configuring for test...")
        DUT_CHANNEL = 1
        p470.UNroute_to_test_output()
        time.sleep(5)
        dut_reported_uv = dut.read_input_voltage(DUT_CHANNEL)  # NEW: value reported internally by DUT
        if dut_reported_uv is not None:
            dut_reported_mv = dut_reported_uv / 1000  # NEW: DUT-reported voltage in mV
            expected_mv = DUT_INPUT_MV_TEST["expected_mv"]
            tolerance = DUT_INPUT_MV_TEST["tolerance_mv"]

            upper_lim = expected_mv + tolerance
            lower_lim = expected_mv - tolerance

            log(f"DUT Reported Voltage: {dut_reported_mv:.3f} mV")  # NEW: honest DUT value
            log(f"Reference (DAQ) Voltage: {daq_measured_mv:.3f} mV")  # NEW: comparison reference

            log("\n 5) \n")
            if lower_lim < dut_reported_mv < upper_lim:
                log(f"THIS DUT PASSED!! The upper limit was {upper_lim} and the lower limit was {lower_lim}")
                log_step(
                    event="MEASURE",
                    step="DUT_READ",
                    measured=f"{dut_reported_mv:.3f}",
                    expected=f"{expected_mv}",
                    tolerance=f"±{tolerance}",
                    units=DUT_INPUT_MV_TEST["units"],
                    result="PASS",
                    message="DUT within limits"
                )

            else:
                overall_result = "FAIL"  # NEW
                log(f"THIS DUT FAILED!! DUT reported {dut_reported_mv:.3f} mV")
                log_step(
                    event="MEASURE",
                    step="DUT_READ",
                    measured=f"{dut_reported_mv:.3f}",
                    expected=f"{expected_mv}",
                    tolerance=f"±{tolerance}",
                    units=DUT_INPUT_MV_TEST["units"],
                    result="FAIL",
                    message="DUT out of limits"
                )
        else:
            overall_result = "FAIL"  # NEW
            log("Failed to read input voltage")
            log_step(
                event="ERROR",
                step="DUT_READ",
                result="FAIL",
                message="DUT voltage read returned None"
            )
    else:
        log("Failed to connect to DUT")
        overall_result = "FAIL"  # NEW
        log_step(
            event="ERROR",
            step="DUT_CONNECT",
            result="FAIL",
            message="Failed to connect to DUT"
        )

    log("\n ======== Test Sequence Complete ======== ")

    log_step(  # NEW: final summary row
        event="INFO",
        step="TEST_END",
        result=overall_result,
        message="Test sequence complete"
    )

    test_logger.close()


if __name__ == "__main__":
    run_test_sequence()  # Standalone: uses print only
