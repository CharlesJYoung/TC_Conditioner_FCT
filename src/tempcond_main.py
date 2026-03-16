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
import struct
from src.hardware.p470 import P470Interface  # Class for Ethernet control (host/port from config)
from src.hardware.meter import connect_daq, read_voltage, clear_errors  # DAQ functions (visa_str from config)
from src.utils.config import TEST_VOLTAGE_MV  # 75 mV test value
from src.hardware.dut import DUT #all the methods from dut.py
from src.logfile.setup import TestLogger
from tests.definitions import (
    P470_OUTPUT_MV_TEST,
    DUT_INPUT_MV_TEST
)
NORMALIZATION_POINTS_MV = [-10, 10, 30, 50, 70]


# src/tempcond_main.py
DEV_MODE = False

def compute_linear_regression(x_vals, y_vals):
    """
    Compute slope (gain) and intercept (offset)
    using least squares regression.
    """

    n = len(x_vals)

    sum_x = sum(x_vals)
    sum_y = sum(y_vals)

    sum_xx = sum(x*x for x in x_vals)
    sum_xy = sum(x*y for x, y in zip(x_vals, y_vals))

    slope = (n * sum_xy - sum_x * sum_y) / (n * sum_xx - sum_x**2)
    intercept = (sum_y - slope * sum_x) / n

    return slope, intercept


def float_to_modbus_registers(value):
    """
    Convert a Python float into two Modbus 16-bit registers
    (IEEE-754 big-endian float).

    Returns:
        upper_reg, lower_reg
    """

    packed = struct.pack(">f", value)  # big-endian float
    upper, lower = struct.unpack(">HH", packed)

    return upper, lower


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
    #p470 = None
    ch = 0

    if not DEV_MODE:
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
    else:
        log("DEV_MODE active -- Skipping P470 section")

    log("\n 2) \n")
    log("DAQ connecting/reading...")

    daq_measured_mv = None

    #new storage for normalization data
    actual_mv_points = []
    dut_mv_points = []


    if not DEV_MODE:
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
    else:
        log("DEV_MODE active -- skipping DAQ section")
        daq_measured_mv = DUT_INPUT_MV_TEST["expected_mv"]  # Fake reference

    if not DEV_MODE and p470:
    # Reconnect P470 if needed for DUT phase
        if p470.connect():
            log("P470 connected to application again!--routing stimulus back to DUT")
            p470.UNroute_to_test_output()
        else:
            log("P470 failed to reconnect to app")
    else:
        log("DEV_MODE active -- skipping P470 relay restore")

    if not DEV_MODE and p470:
        time.sleep(5)
        p470.UNroute_to_test_output()


    log(f"Stimulus that was sent to DUT is: {daq_measured_mv:.3f} mV (post-relay restore)")

    dut = DUT()

    DUT_CHANNEL = 1

    log("\n 4) \n")
    if dut.connect():
        log("SUCCESS! DUT connected-configuring for test...")

        # ---- WRITE SERIAL NUMBER TO DUT ----
        log("Writing Serial Number to DUT registers 613/614/615...")
        dut.write_serial_number(serial_number)
        log("Serial Number write complete.")

        log("Beginning normalization sweep...")

        for stimulus_mv in NORMALIZATION_POINTS_MV:

            log(f"\n--- Normalization Point: {stimulus_mv} mV ---")

            # Set new stimulus
            if not DEV_MODE:
                p470.set_channel_value(ch, stimulus_mv)
                time.sleep(1)       #stimulus settle

            # Route to DAQ
            if not DEV_MODE:
                p470.route_to_test_output(ch)
                time.sleep(1)       #meter settle

            # DAQ measurement (ground truth)
            daq = connect_daq()
            if daq:
                measured_v = read_voltage(daq)
                if measured_v is not None:
                    actual_mv = measured_v * 1000
                else:
                    log("DAQ read failed during normalization point")
                    continue
                daq.close()
            else:
                log("DAQ connection failed during normalization")
                continue

            # Route stimulus back to DUT
            if not DEV_MODE:
                p470.UNroute_to_test_output()

            time.sleep(2.0)

            # Read DUT
            time.sleep(0.5)         #modbus catchup
            dut_reported_uv = dut.read_input_voltage(DUT_CHANNEL)

            if dut_reported_uv is None:
                log("DUT read failed during normalization")
                continue

            dut_mv = dut_reported_uv / 1000

            log(f"DAQ Actual: {actual_mv:.3f} mV | DUT Reported: {dut_mv:.3f} mV")

            # Store points
            actual_mv_points.append(actual_mv)
            dut_mv_points.append(dut_mv)

            # Log CSV row
            log_step(
                event="MEASURE",
                step="NORMALIZATION_POINT",
                measured=f"{dut_mv:.3f}",
                expected=f"{actual_mv:.3f}",
                units="mV",
                message=f"Stimulus={stimulus_mv} mV"
            )


        log("\nComputing normalization coefficients...")

        gain, offset = compute_linear_regression(dut_mv_points, actual_mv_points)

        log(f"Normalization Gain  : {gain:.8f}")
        log(f"Normalization Offset: {offset:.6f} mV")

        log("\nConverting coefficients to Modbus registers...")

        gain_upper, gain_lower = float_to_modbus_registers(gain)
        offset_upper, offset_lower = float_to_modbus_registers(offset)

        log(f"Gain Registers   -> 632:{gain_upper} 633:{gain_lower}")
        log(f"Offset Registers -> 634:{offset_upper} 635:{offset_lower}")



        log("\nWriting normalization coefficients to DUT...")

        dut.write_registers(632, [gain_upper, gain_lower, offset_upper, offset_lower], chunk_size=4)

        #dut.write_registers(632, [gain_upper,gain_lower])
        #dut.write_register(633, gain_lower)

        #dut.write_registers(634, [offset_upper,offset_lower])
        #dut.write_register(635, offset_lower)

        log("Normalization registers written.")



        log_step(
            event="CALC",
            step="NORMALIZATION_REGRESSION",
            measured=f"gain={gain:.8f}, offset={offset:.6f}",
            units="mV",
            message="Linear regression normalization result"
        )


        log("\nVerifying written registers...")

        r_gain_upper = dut.read_register(632)
        r_gain_lower = dut.read_register(633)

        r_offset_upper = dut.read_register(634)
        r_offset_lower = dut.read_register(635)

        log(f"Readback Gain   -> 632:{r_gain_upper} 633:{r_gain_lower}")
        log(f"Readback Offset -> 634:{r_offset_upper} 635:{r_offset_lower}")

        if (gain_upper == r_gain_upper and
            gain_lower == r_gain_lower and
            offset_upper == r_offset_upper and
            offset_lower == r_offset_lower):

            log("Normalization registers verified successfully.")

            log_step(
                event="WRITE",
                step="NORMALIZATION_WRITE",
                result="PASS",
                message=f"gain={gain:.8f}, offset={offset:.6f}"
            )

        else:
            log("ERROR: Register verification failed!")

            overall_result = "FAIL"

            log_step(
                event="WRITE",
                step="NORMALIZATION_WRITE",
                result="FAIL",
                message="Register verification mismatch"
            )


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
                log(f"THIS DUT PASSED!! The upper limit was {upper_lim}mV and the lower limit was {lower_lim}mV")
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
