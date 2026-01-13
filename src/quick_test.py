# src/quick_test.py - Main Orchestrator for TC Conditioner FCT
# This script serves as the entry point, instantiating P470Interface from p470.py and using meter.py functions
# to coordinate a test sequence: Connect P470 → Set ch1 to mV mode → Set 75mV → Route to D9 test output →
# Connect DAQ → Clear errors → Read voltage → Compare measured vs expected → Clear errors.
# Explanation:
# - Imports: P470Interface class from src.hardware.p470 (no need for sys.path hack here, as quick_test.py runs from src/ via -m).
#   meter.py functions (connect_daq, read_voltage, clear_errors). Config for shared TEST_VOLTAGE_MV=75.
#   time for settle delay post-set (P470 outputs stabilize ~100ms per manual p.8 on operation).
# - Sequence: Mirrors p470.py's __main__ test but integrates DAQ read (assumes cabling: P470 D9 pins 6/7 to DAQ @101 low/high).
#   Logs via p470's logger (INFO level); adds prints for unified terminal output.
# - Run: From root (TC_Conditioner_FCT/): `python -m src.main` (tc_env active). Expects P470 logs + DAQ prints interleaved.
#   Success: "Set ch1 to 75.000 mV" → "Voltage on Meter: 0.075 V (75.0 mV)" → "Diff: 0.1 mV" (tolerance <1mV per your stub).
# - Assumptions: Single ch1 (@101 on DAQ); no save_settings() call (optional for non-persist); if route fails, read may be 0V.
#   Error handling: Skips steps on connect fails, but sequences forward.
# - Future: Threading for concurrent set/read, logging to src/logs/, or args for ch/mv.
# Type by hand into src/quick_test.py, save, test—paste output for diffs/tweaks (e.g., if read=0, check ROUT:SCAN? @101 on DAQ).

import time
from src.hardware.p470 import P470Interface  # Class for Ethernet control (host/port from config)
from src.hardware.meter import connect_daq, read_voltage, clear_errors  # DAQ functions (visa_str from config)
from src.utils.config import TEST_VOLTAGE_MV  # 75 mV test value
from src.hardware.dut import DUT #all the methods from dut.py

def run_test_sequence():
    """Orchestrate P470 set + DAQ read/compare for instrument validation"""
    print("======================= TC Conditioner FCT Test Sequence Started =======================\n========================================================================================")
    print("Plan: \n"
          "1) connect and set P470\n"
          "2) DAQ Read/compare\n"
          "3) error calc between P470 (Sim) and DAQ\n"
          "4) Connect and set DUT\n"
          "5) Read DUT and calc error, Print Pass/Fail\n"
          "\n"
          "\n"
          "1)\n")

    # P470: Connect, configure ch1 (mV mode), set value, route to D9
    p470 = P470Interface()  # Uses P470_CONFIG['host/port'] (192.168.56.100:2000)
    ch = 1  # Fixed for your setup (k8 k1 routing)
    if p470.connect():  # Logs connect/HELP reply
        print(f"P470 connected—Configuring ch{ch} for {TEST_VOLTAGE_MV} mV test...")
        if (p470.set_channel_type_mv(ch) and  # TYPE M (millivolt)
                p470.set_channel_value(ch, TEST_VOLTAGE_MV) and  # VALUE 1 75.000
                p470.route_to_test_output(ch)):  # RELAYS k8 k1 (D9 pins 6/7)
            print(f"P470 ch{ch} set/routed—Settling 1s...")
            time.sleep(1)  # DAC/output settle (per schematic: 20-bit DAC, <1ms typ but safe buffer)
            # Optional: p470.save_settings()  # Persist if needed (uncomment for reboot-proof)
        else:
            print("P470 config failed—skipping to DAQ read (may read 0V)")
        p470.disconnect()  # Clean close
    else:
        print("P470 connect failed—skipping set")
    print("\n 2) \n")
    # DAQ: Connect, clear, read, compare
    print("DAQ connecting/reading...")
    daq = connect_daq()  # Logs *IDN?
    if daq:
        clear_errors(daq)  # Now passes daq—drains queue
        measured_v = read_voltage(daq)  # Already passes daq
        if measured_v is not None:
            measured_mv = measured_v * 1000
            diff_mv = abs(TEST_VOLTAGE_MV - measured_mv)
            percent_diff = (diff_mv / TEST_VOLTAGE_MV * 100) if TEST_VOLTAGE_MV != 0 else 0
            tolerance = 1.0  # mV; tweak per P470 spec (~0.1mV acc @75mV full-scale)
            status = "PASS" if diff_mv < tolerance else "FAIL"
            seebeck_mv_per_c = 0.040  # mV/°C avg for K-type
            delta_temp_c = diff_mv / seebeck_mv_per_c
            print(
                    f"Meter Measured: {measured_mv:.3f} mV | Expected: {TEST_VOLTAGE_MV} mV | \n"
                    "\n 3) \n"
                    f"\nDiff: {diff_mv:.3f} mV ({percent_diff:.2f}%) | {status}")
            print(
                f"Error between Meter and P470 is equivalent for Type K TC: {delta_temp_c:.2f} °C (at {seebeck_mv_per_c * 1000:.0f} µV/°C Seebeck)")
        else:
            print("DAQ read failed—no comparison")
            clear_errors(daq)  # Post-read
            daq.close()
    else:
        print("DAQ connect failed—no read")

    if p470.connect():  # Reconnect if needed (though it was not disconnected here—adjust if closed earlier)
        print(f"P470 connected to application again!")
        p470.UNroute_to_test_output()
    else:
        print(f"P470 failed to reconnect to app")

    time.sleep(2)

    dut = DUT()

    print("\n 4) \n")

    if dut.connect():
        print("SUCCESS! DUT connected-configuring for test...")
        if dut.connect():
            voltage = dut.read_input_voltage()
            voltageMV = voltage / 1000
            upper_lim = TEST_VOLTAGE_MV + 0.5
            lower_lim = TEST_VOLTAGE_MV - 0.5
            if voltage is not None:
                print("DUT Input voltage: {:.3f} uV".format(voltage))
                print("raw microvolts reading is:", voltage)
                print("mili volts is:", voltageMV)
                print("\n 5) \n")
                if voltageMV < upper_lim and voltageMV > lower_lim:
                    print("THIS DUT PASSED!!"
                          "The upper limit was", upper_lim, " and the lower limit was ", lower_lim )
                elif voltageMV < lower_lim:
                    print("THIS DUT FAILED!!"
                          "The measured voltage was: ", voltageMV, "which was under ", lower_lim)

            else:
                print("Failed to read input voltage")
    else:
        print("Failed to connect to DUT")

    print("\n ======================= Test Sequence Complete ======================= ")


if __name__ == "__main__":
    run_test_sequence()