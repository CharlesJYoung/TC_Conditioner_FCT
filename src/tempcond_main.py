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
from datetime import datetime
from src.hardware.p470 import P470Interface  # Class for Ethernet control (host/port from config)
from src.hardware.meter import connect_daq, read_voltage, clear_errors, read_voltage_avg  # DAQ functions (visa_str from config)
from src.utils.config import TEST_VOLTAGE_MV  # 75 mV test value
from src.hardware.dut import DUT #all the methods from dut.py
from src.logfile.setup import TestLogger
from tests.definitions import (
    P470_OUTPUT_MV_TEST,
    DUT_INPUT_MV_TEST
)
import csv
from pathlib import Path

NORMALIZATION_POINTS_MV = [-10, 10, 30, 50, 70]


# src/tempcond_main.py
DEV_MODE = False             #Dev mode makes it so no issues if the p470 or DAQ is not connected
SKIP_NORMALIZATION = False
UNDO_NORMALIZATION = False  #This will make it so normalization registers are overwritten with default values
SKIP_EEPROM_TEST = True    #other various registers mapped to EEPROM can be skipped
                           #This is a developement test intended to be permanently skipped for production
                            #skipping eeprom write will skip both normalization and undo norm (i think)
skip_connectSenseTest = False
skip_connectSenseDebug = True

MAC_TRACKER_PATH = Path("src/utils/MACtracker.csv")
AVAILABLE_MACS_PATH = Path("src/utils/availableMACs.csv")


def get_mac_from_tracker(serial_number):
    """
    Check if serial already has a MAC assigned.

    Returns:
        mac (str) if found
        None if not found

    this makes a dictionary out of mactracker file looking like {"serial": "...", "mac":"...", "timestamp":"..."}
    if there is any serial value that matches the input of the function within the file, then the mac that comes immediately after it.
    """
    print(f"Looking for the following serian number: '{serial_number}")
    if not MAC_TRACKER_PATH.exists():
        print(f"MAC_Tracker.csv NOT FOUND")
        return None

    with open(MAC_TRACKER_PATH, mode="r", newline="") as file:
        reader = csv.DictReader(file)

        for row in reader:
            print(f"row read: {row}")
            if row["serial"].strip() == serial_number.strip():
                print("MATCH FOUND")
                return row["mac"]
    print("No match found in tracker")
    return None

def get_next_available_mac():
    """
    Get the next available MAC from availableMACs.csv
    and remove it from the file.

    Returns:
        mac (str) if available
        None if file empty
    """

    if not AVAILABLE_MACS_PATH.exists():
        print("availableMACs.csv NOT FOUND")
        return None

    # Read all MACs
    with open(AVAILABLE_MACS_PATH, mode="r", newline="") as file:
        lines = file.readlines()

    if len(lines) <= 1:
        print("No MAC addresses available")
        return None

    # First line is header
    header = lines[0]
    first_mac_line = lines[1].strip()

    print(f"Next available MAC: {first_mac_line}")

    # Remove the used MAC (keep header + remaining lines)
    remaining_lines = [header] + lines[2:]

    # Write back updated file
    with open(AVAILABLE_MACS_PATH, mode="w", newline="") as file:
        file.writelines(remaining_lines)

    return first_mac_line

def append_to_mactracker(serial_number, mac_address):
    """
    Append a new serial ↔ MAC mapping to MACtracker.csv
    """

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    row = f"{serial_number},{mac_address},{timestamp}\n"

    with open(MAC_TRACKER_PATH, mode="a", newline="") as file:
        file.write(row)

    print(f"Logged to MACtracker: {serial_number} → {mac_address}")

def average_samples(read_func, num_samples=5, delay=0.02):
    samples = []

    for _ in range(num_samples):
        val = read_func()
        if val is not None:
            samples.append(val)
        time.sleep(delay)

    if not samples:
        return None

    return sum(samples) / len(samples)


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
    Convert float to two Modbus registers:
    - Register order stays: [UPPER, LOWER]
    - Each register stores bytes in LITTLE-ENDIAN format
    """

    packed = struct.pack("<f", value)  # little-endian float → [B0 B1 B2 B3]

    lower = packed[0] | (packed[1] << 8)   # B0 B1
    upper = packed[2] | (packed[3] << 8)   # B2 B3

    return upper, lower


def run_test_sequence(serial_number, log_callback=None):
    """
    Orchestrate P470 set + DAQ read/compare for instrument validation.
    Optional log_callback: callable that accepts (message: str) for GUI logging.
    """

    test_logger = TestLogger(serial_number)

    #test area for mac addr stuff
    #test_mac = get_mac_from_tracker(serial_number)
    #print(f"Tracker lookup result: {test_mac}")

    #test_mac = get_next_available_mac()
    #print(f"Pulled MAC: {test_mac}")
    #append_to_mactracker("TEST_SN", "00:11:22:33:44:AA")
    #end of test area

    if UNDO_NORMALIZATION and not SKIP_NORMALIZATION:
        log("WARNING: UNDO_NORMALIZATION overrides computed normalization")
        log("Consider closing the application and changing test settings")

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
    log("====================================")
    log("Plan:")
    log("1) Connect instruments")
    log("2) Check EEPROM")                  #also checks self test and LED registe
    log("3) Cold Junction & Disconnect Sense")
    log("4) Normalization of All channels")
    log("5) Verification Test of all channels")
    log("6) LED Test")
    log("7) Pass or Fail -- MAC ADDRESS")
    log("=========================================")

    log("\n Beginning Test Section 1) and connecting instruments \n")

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

    log("DAQ connecting/reading...")

    daq_measured_mv = None

    #new storage for normalization data
    actual_mv_points = []
    dut_mv_points = []


    if not DEV_MODE:
        daq = connect_daq()
        if daq:
            clear_errors(daq)
            measured_v = read_voltage_avg(daq, num_samples=5)
            log_step(  # NEW: record successful daq setup
                event="INFO",
                step="DAQ_CONFIG",
                message="DAQ_970 CONNECTED and READ successfully"
            )
            if measured_v is not None:
                daq_measured_mv = measured_v * 1000

                log(f"DAQ Measured Voltage: {daq_measured_mv:.3f} mV")  # NEW: clear DAQ ground truth print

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

    DUT_CHANNEL = 0

    log("=========================================")
    log("\n Beginning Test Section 2) and connecting DUT \n")



    if dut.connect():
        log("SUCCESS! DUT connected-configuring for test...")

        # DEBUG: Connect sense live monitoring
        if not skip_connectSenseDebug:
            dut.debug_connect_sense(duration_sec=90, interval=0.5)

        #more mac addr test real estate#########################################################################################
        #test_mac = "00:11:22:33:44:AA"

        #result = dut.write_mac(test_mac)

        #print(f"MAC write result: {result}")

        #end of test area
        eeprom_data = dut.check_eeprom(log)

        log_step(
            event="MEASURE",
            step="EEPROM_CHECK",
            measured=f"{eeprom_data['self_test']} (0x{eeprom_data['self_test']:04X})",
            expected="0xFFFF",
            result="PASS" if eeprom_data["self_test_pass"] else "FAIL",
            message=(
                f"MAC={eeprom_data['mac']} | "
                f"IP={eeprom_data['ip']} | "
                f"Date={eeprom_data['date']} | "
                f"BoardRev=0x{eeprom_data['board_rev']:04X}"
            )
        )

        if not SKIP_EEPROM_TEST:
            # ---- WRITE + VERIFY EEPROM BLOCK ----
            log("\nWriting EEPROM fields (Board Rev, MAC, IP, Date)...")

            # ---------------------------
            # VALUES TO WRITE (EDIT HERE)
            # ---------------------------
            board_rev_to_write = 0x1234
            testled = 5                                                                                        #LED
            mac_to_write = [0x00, 0x11, 0x22, 0x33, 0x44, 0x55]  # 00:11:22:33:44:55
            ip_to_write = [192, 168, 100, 30]  # 192.168.100.50

            #day = 25
            #month = 12
            #year = 2025

            # ---------------------------
            # PACK DATA INTO REGISTERS
            # ---------------------------

            # MAC → 3 registers
            mac_regs_to_write = [
                (mac_to_write[0] << 8) | mac_to_write[1],
                (mac_to_write[2] << 8) | mac_to_write[3],
                (mac_to_write[4] << 8) | mac_to_write[5],
            ]

            # IP → 2 registers
            ip_regs_to_write = [
                (ip_to_write[0] << 8) | ip_to_write[1],
                (ip_to_write[2] << 8) | ip_to_write[3],
            ]

            # Date
            #date_reg_to_write = (day << 8) | month
            #year_reg_to_write = ((year & 0xFF) << 8) | ((year >> 8) & 0xFF)

            # ---------------------------
            # WRITE TO DUT
            # ---------------------------
            write_ok = True
            write_ok &= dut.write_register(599, testled)                                               #LED
            time.sleep(0.1)
            write_ok &= dut.write_register(600, board_rev_to_write)
            time.sleep(0.1)

            write_ok &= dut.write_registers(603, mac_regs_to_write, chunk_size=3)
            time.sleep(0.1)
            write_ok &= dut.write_registers(606, ip_regs_to_write, chunk_size=2)
            time.sleep(0.1)

            # Date MUST be written together (firmware requirement)
            #write_ok &= dut.write_registers(624, [date_reg_to_write, year_reg_to_write], chunk_size=2)
            #time.sleep(0.1)
            # ---------------------------
            # READ BACK
            # ---------------------------
            board_rev_rb = dut.read_register(600)

            mac_regs_rb = [dut.read_register(603),
                           dut.read_register(604),
                           dut.read_register(605)]

            ip_regs_rb = [dut.read_register(606),
                          dut.read_register(607)]

            #date_reg_rb = dut.read_register(624)
            #year_reg_rb = dut.read_register(625)
            time.sleep(0.2)
            led_rb = dut.read_register(599)                                                                             #LED
            # ---------------------------
            # DECODE READBACK
            # ---------------------------

            # MAC
            mac_bytes_rb = []
            for reg in mac_regs_rb:
                mac_bytes_rb.append((reg >> 8) & 0xFF)
                mac_bytes_rb.append(reg & 0xFF)
            mac_str_rb = ":".join(f"{b:02X}" for b in mac_bytes_rb)

            mac_str_expected = ":".join(f"{b:02X}" for b in mac_to_write)

            # IP
            ip_bytes_rb = []
            for reg in ip_regs_rb:
                ip_bytes_rb.append((reg >> 8) & 0xFF)
                ip_bytes_rb.append(reg & 0xFF)
            ip_str_rb = ".".join(str(b) for b in ip_bytes_rb)

            ip_str_expected = ".".join(str(b) for b in ip_to_write)

            # Date
            #day_rb = (date_reg_rb >> 8) & 0xFF
            #month_rb = date_reg_rb & 0xFF
            #year_rb = ((year_reg_rb & 0xFF) << 8) | ((year_reg_rb >> 8) & 0xFF)

            #date_str_rb = f"{month_rb:02}/{day_rb:02}/{year_rb}"
            #date_str_expected = f"{month:02}/{day:02}/{year}"

            # ---------------------------
            # VERIFY
            # ---------------------------
            overall_pass = True

            overall_pass &= (board_rev_rb == board_rev_to_write)
            overall_pass &= (mac_str_rb == mac_str_expected)
            overall_pass &= (ip_str_rb == ip_str_expected)
            #overall_pass &= (date_str_rb == date_str_expected)

            result = "PASS" if overall_pass else "FAIL"

            # ---------------------------
            # OUTPUT
            # ---------------------------
            output = (
                "\n===== EEPROM WRITE CHECK =====\n"
                f"Board Rev : 0x{board_rev_rb:04X} (expected 0x{board_rev_to_write:04X})\n"
                f"MAC       : {mac_str_rb} (expected {mac_str_expected})\n"
                f"IP        : {ip_str_rb} (expected {ip_str_expected})\n"
                
                f"RESULT    : {result}\n"
                f"LED Control Register 599 is: {led_rb}\n"                                                                   #LED
                "=================================\n"
            )


            log(output)

        # ---- WRITE SERIAL NUMBER TO DUT ----
        log("Writing Serial Number to DUT registers 613/614/615...")
        dut.write_serial_number(serial_number)
        log("Serial Number write complete.")

        all_coefficients = []
        register_values = []
        expected_register_map = {}

        log("=========================================")
        log("Beginning Test Section 3)\n"
            "Checking Cold Junction")

        cj_reading = dut.check_coldjunction()

        log(f"the cj reading was read to be {cj_reading}")
        log_step(
            event="MEASURE",
            step="ColdJunction_CHECK",
            measured=f"{cj_reading[0]})",
            expected="15-35",
            result=f"{cj_reading[1]}",
            message=(
                f"Cold Junction was read to be {cj_reading[0]}, which is a {cj_reading[1]}"
            )
        )
        if not skip_connectSenseTest:

            log(f"checking the connect sense now...")
            ch_list = [0,1,2,3,4,5,6,7]
            p470.set_channel_value("01234567",30)
            time.sleep(1)
            for ch in ch_list:
                #p470.set_channel_value(ch,10)
                #p470.route_to_test_output(ch)
                #time.sleep(5)
                if dut.check_connect_sense(ch):
                    log(f"Ch{ch} is showing as connected which is a PASS")
                    log_step(
                        event="MEASURE",
                        step=f"Connect Sense Check for Ch{ch}",
                        measured=f"Connected",
                        expected="Connected",
                        result=f"PASS",
                    )
                else:
                    log(f"Ch{ch} is showing as {dut.check_connect_sense(ch)} which is a FAIL")
                    log_step(
                        event="MEASURE",
                        step=f"Connect Sense Check for Ch{ch}",
                        measured=f"Disconnected",
                        expected="Connected",
                        result=f"FAIL",
                    )

                    overall_result = "FAIL"

            #time.sleep(5)
            log(f"checking the disconnect sense now...")
            p470.set_channel_value("01234567", 80)
            time.sleep(1)
            for ch in ch_list:
                #p470.set_channel_value(ch,80)
                #p470.route_to_test_output(ch)
                #time.sleep(5)
                if not dut.check_connect_sense(ch):
                    log(f"Ch{ch} is showing as DISconnected which is a PASS")
                    log_step(
                        event="MEASURE",
                        step=f"Connect Sense Check for Ch{ch}",
                        measured=f"DISConnected",
                        expected="DISConnected",
                        result=f"PASS",
                    )
                else:
                    log(f"Ch{ch} is showing as {dut.check_connect_sense(ch)} which is a FAIL")
                    log_step(
                        event="MEASURE",
                        step=f"DISConnect Sense Check for Ch{ch}",
                        measured=f"Connected",
                        expected="Disconnected",
                        result=f"FAIL",
                    )
                    overall_result = "FAIL"

        if not SKIP_NORMALIZATION:
            log("=========================================")
            log("Beginning Test Section 4)\n"
                "Checking eeprom is defaults, and correcting errors")

            for ch in range(8):
                gain, offset = 1, 0
                all_coefficients.append((gain, offset))

                log(f"Channel {ch} Gain  : {gain:.8f}")
                log(f"Channel {ch} Offset: {offset:.6f} mV")

                # Log to CSV
                log_step(
                    event="CALC",
                    step="NORMALIZATION_REGRESSION",
                    measured=f"ch{ch}: gain={gain:.8f}, offset={offset:.6f}",
                    units="mV",
                    message="Per-channel normalization result"
                )

                log("\nConverting coefficients to Modbus registers...")

                register_values = []

            expected_register_map = {}  # NEW: track expected values per register
            #turn the gains and offsets into writable binary
            for ch, (gain, offset) in enumerate(all_coefficients):
                gain_upper, gain_lower = float_to_modbus_registers(gain)
                offset_upper, offset_lower = float_to_modbus_registers(offset)

                base_addr = 632 + (ch * 4)

                log(f"\nChannel {ch} Register Map:")
                log(f"  Gain   -> {base_addr}:{gain_upper}  {base_addr + 1}:{gain_lower}")
                log(f"  Offset -> {base_addr + 2}:{offset_upper}  {base_addr + 3}:{offset_lower}")

                # Store expected values for verification
                expected_register_map[base_addr] = gain_upper
                expected_register_map[base_addr + 1] = gain_lower
                expected_register_map[base_addr + 2] = offset_upper
                expected_register_map[base_addr + 3] = offset_lower

                register_values.extend([
                    gain_upper,
                    gain_lower,
                    offset_upper,
                    offset_lower
                ])

            log(f"attempting to undo normalization by writing {register_values}")
            time.sleep(3)
            dut.write_registers(632, register_values, chunk_size=32)

            log("Verifying undo normalization write (bulk read)...")

            read_values = dut.read_registers(632, 32)

            verification_pass = True

            if read_values is None:
                log("ERROR: Failed to read back normalization registers")
                verification_pass = False
            else:
                for i, (expected, actual) in enumerate(zip(register_values, read_values)):
                    addr = 632 + i

                    if actual != expected:
                        verification_pass = False
                        log(f"MISMATCH @ {addr}: expected {expected}, got {actual}")
                    else:
                        log(f"OK @ {addr}: {actual}")

            # ---- Log to CSV ----
            log_step(
                event="WRITE",
                step="UNDO_NORMALIZATION_VERIFY",
                result="PASS" if verification_pass else "FAIL",
                message="Bulk read verification of normalization registers"
            )

            if verification_pass:
                log("UNDO normalization verification PASSED")
            else:
                log("UNDO normalization verification FAILED")

            log("Starting Normalization sweep...")

            for ch in range(8):
                log(f"\n===============================")
                log(f"Normalizing Channel {ch}")
                log(f"===============================")

                actual_mv_points = []
                dut_mv_points = []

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
                        measured_v = read_voltage_avg(daq, num_samples=5)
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
                    dut_reported_uv = dut.read_input_voltage_avg(ch, num_samples=5)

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

                # ---- Compute regression for THIS channel ----
                gain, offset = compute_linear_regression(dut_mv_points, actual_mv_points)
                all_coefficients[ch] = (gain, offset)

                log(f"Channel {ch} Gain  : {gain:.8f}")
                log(f"Channel {ch} Offset: {offset:.6f} mV")

                # Log to CSV
                log_step(
                    event="CALC",
                    step="NORMALIZATION_REGRESSION",
                    measured=f"ch{ch}: gain={gain:.8f}, offset={offset:.6f}",
                    units="mV",
                    message="Per-channel normalization result"
                )

                log("\nConverting coefficients to Modbus registers...")

                register_values = []

                expected_register_map = {}  # NEW: track expected values per register

            for ch, (gain, offset) in enumerate(all_coefficients):
                gain_upper, gain_lower = float_to_modbus_registers(gain)
                offset_upper, offset_lower = float_to_modbus_registers(offset)

                base_addr = 632 + (ch * 4)

                log(f"\nChannel {ch} Register Map:")
                log(f"  Gain   -> {base_addr}:{gain_upper}  {base_addr + 1}:{gain_lower}")
                log(f"  Offset -> {base_addr + 2}:{offset_upper}  {base_addr + 3}:{offset_lower}")

                # Store expected values for verification
                expected_register_map[base_addr] = gain_upper
                expected_register_map[base_addr + 1] = gain_lower
                expected_register_map[base_addr + 2] = offset_upper
                expected_register_map[base_addr + 3] = offset_lower

                register_values.extend([
                    gain_upper,
                    gain_lower,
                    offset_upper,
                    offset_lower
                ])

        log(f"Writing {len(register_values)} normalization registers to DUT...")

        # ---- NEW: Handle UNDO_NORMALIZATION ----
        log(f"Preparing normalization register write...")

        # Total registers = 8 channels × 4 regs each
        TOTAL_REGS = 32

        #Gain registers include 632,633,636,637,640,641,644,645,648,649,652,653,656,657,660,661
        #offset regs include 634,635,638,639,642,643,646,647,650,651,654,655,658,659,662,663

        if UNDO_NORMALIZATION:
            log("UNDO_NORMALIZATION active — restoring default normalization values to all channels")
            for ch in range(8):
                gain, offset = 1, 0
                all_coefficients.append((gain, offset))

                log(f"Channel {ch} Gain  : {gain:.8f}")
                log(f"Channel {ch} Offset: {offset:.6f} mV")

                # Log to CSV
                log_step(
                    event="CALC",
                    step="NORMALIZATION_REGRESSION",
                    measured=f"ch{ch}: gain={gain:.8f}, offset={offset:.6f}",
                    units="mV",
                    message="Per-channel normalization result"
                )

                log("\nConverting coefficients to Modbus registers...")

                register_values = []

            expected_register_map = {}  # NEW: track expected values per register
            #turn the gains and offsets into writable binary
            for ch, (gain, offset) in enumerate(all_coefficients):
                gain_upper, gain_lower = float_to_modbus_registers(gain)
                offset_upper, offset_lower = float_to_modbus_registers(offset)

                base_addr = 632 + (ch * 4)

                log(f"\nChannel {ch} Register Map:")
                log(f"  Gain   -> {base_addr}:{gain_upper}  {base_addr + 1}:{gain_lower}")
                log(f"  Offset -> {base_addr + 2}:{offset_upper}  {base_addr + 3}:{offset_lower}")

                # Store expected values for verification
                expected_register_map[base_addr] = gain_upper
                expected_register_map[base_addr + 1] = gain_lower
                expected_register_map[base_addr + 2] = offset_upper
                expected_register_map[base_addr + 3] = offset_lower

                register_values.extend([
                    gain_upper,
                    gain_lower,
                    offset_upper,
                    offset_lower
                ])
            #old commented test, where everything is zero just to see if registers were being used by firmware yet
            #register_values = [0] * TOTAL_REGS
            #expected_register_map = {632 + i: 0 for i in range(TOTAL_REGS)}

        elif not SKIP_NORMALIZATION:
            log(f"Writing {len(register_values)} normalization registers to DUT...")

            # expected_register_map already built during conversion

        else:
            log("SKIP_NORMALIZATION active — not modifying normalization registers")
            register_values = None

        if register_values is not None:
            dut.write_registers(632, register_values, chunk_size=32)
            log("Normalization registers written.")

        if not SKIP_NORMALIZATION:
            log_step(
                event="CALC",
                step="NORMALIZATION_REGRESSION",
                measured="Per-channel gains/offsets computed",
                units="mV",
                message="Linear regression normalization completed"
            )

        if register_values is not None:

            log("\nVerifying ALL normalization registers...")

            verification_pass = True

            for addr, expected in expected_register_map.items():
                read_val = dut.read_register(addr)

                if read_val != expected:
                    verification_pass = False
                    log(f"MISMATCH @ {addr}: expected {expected}, got {read_val}")

                    log_step(
                        event="WRITE",
                        step="NORMALIZATION_VERIFY",
                        result="FAIL",
                        message=f"Addr {addr}: expected {expected}, got {read_val}"
                    )
                else:
                    log(f" OK @ {addr}: {read_val}")

            if verification_pass:
                log("\nALL normalization registers verified successfully!")
                log("\nWriting Normalization Date to EEPROM.")

                now = datetime.now()
                day = now.day
                month = now.month
                year = now.year

                date_reg_to_write = (day << 8) | month
                year_reg_to_write = ((year & 0xFF) << 8) | ((year >> 8) & 0xFF)
                dut.write_registers(624, [date_reg_to_write, year_reg_to_write], chunk_size=2)

                #verify normalization date:

                date_reg_rb = dut.read_register(624)
                year_reg_rb = dut.read_register(625)

                day_rb = (date_reg_rb >> 8) & 0xFF
                month_rb = date_reg_rb & 0xFF
                year_rb = ((year_reg_rb & 0xFF) << 8) | ((year_reg_rb >> 8) & 0xFF)

                date_str_rb = f"{month_rb:02}/{day_rb:02}/{year_rb}"
                date_str_expected = f"{month:02}/{day:02}/{year}"

                log(f"Date      : {date_str_rb} (expected {date_str_expected})")

                log_step(
                    event="WRITE",
                    step="NORMALIZATION_WRITE",
                    result="PASS",
                    message="All normalization registers verified"
                )
            else:
                log("\n ERROR: One or more register mismatches detected!")

                overall_result = "FAIL"

                log_step(
                    event="WRITE",
                    step="NORMALIZATION_WRITE",
                    result="FAIL",
                    message="Register verification mismatch detected"
                )

        else:
            log("Skipping normalization verification (no registers written)")

        #DUT_CHANNEL = 0
        p470.UNroute_to_test_output()
        time.sleep(5)
        dut_reported_uv = dut.read_input_voltage_avg(DUT_CHANNEL, num_samples=5)  # NEW: value reported internally by DUT
        if dut_reported_uv is not None:
            dut_reported_mv = dut_reported_uv / 1000  # NEW: DUT-reported voltage in mV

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

    # =========================================================
    # 30 mV VERIFICATION TEST (ALL CHANNELS)
    # =========================================================
    if not DEV_MODE:
        log("=========================================")
        log("Beginning Test Section 5)")
        log("\nStarting 30 mV verification across all channels...still has additional verification voltages active!!")

        #VERIFY_MV = 30.0
        verification_list = [30.0]
        #above list included -20 and 60 for normalization studies

        for ch in range(8):
            for voltage in verification_list:
                log(f"\n--- Channel {ch} {voltage} mV Verification ---")

                # Set stimulus
                if not DEV_MODE:
                    p470.set_channel_value(ch, voltage)
                    time.sleep(1)

                    p470.route_to_test_output(ch)
                    time.sleep(1)

                # Measure with DAQ (ground truth)
                if not DEV_MODE:
                    daq = connect_daq()
                    if daq:
                        measured_v = read_voltage_avg(daq, num_samples=5)
                        if measured_v is not None:
                            actual_mv = measured_v * 1000
                        else:
                            log(f"DAQ read failed on channel {ch}")
                            continue
                        daq.close()
                    else:
                        log(f"DAQ connect failed on channel {ch}")
                        continue
                else:
                    actual_mv = voltage  # Fake reference in dev mode

                # Route back to DUT
                if not DEV_MODE:
                    p470.UNroute_to_test_output()

                time.sleep(2.0)

                # Read DUT
                dut_reported_uv = dut.read_input_voltage_avg(ch, num_samples=5)
                if dut_reported_uv is None:
                    log(f"DUT read failed on channel {ch}")
                    continue

                dut_mv = dut_reported_uv / 1000

                error_mv = dut_mv - actual_mv

                log(f"DAQ Actual: {actual_mv:.3f} mV | DUT: {dut_mv:.3f} mV | Error: {error_mv:.3f} mV")

                # Simple pass/fail (you can tighten later)
                tolerance = 0.5  # mV

                if abs(error_mv) <= tolerance:
                    log(f"PASS (±{tolerance} mV)")
                    result = "PASS"
                else:
                    log(f"FAIL (±{tolerance} mV)")
                    result = "FAIL"
                    overall_result = "FAIL"

                # CSV log
                log_step(
                    event="MEASURE",
                    step=f"[{voltage}]MV_VERIFICATION",
                    measured=f"{dut_mv:.3f}",
                    expected=f"{actual_mv:.3f}",
                    tolerance=str(tolerance),
                    units="mV",
                    result=result,
                    message=f"Channel {ch}"
                )
    # =========================
    # MAC ADDRESS MANAGEMENT
    # =========================

    log("\n--- MAC ADDRESS MANAGEMENT ---")
    if overall_result == "PASS":
        existing_mac = get_mac_from_tracker(serial_number)
        if existing_mac is None:
            log("No MAC found for this serial — assigning new one")
            next_mac = get_next_available_mac()
            if next_mac is None:
                log("ERROR: No MAC addresses available!")
                log_step(
                    event="MAC Address",
                    step=f"Retrieving Next MAC Address",
                    measured=f"None",
                    expected=f"Not None",
                    result="FAIL",
                    message=f"ERROR: No MAC addresses available!"
                )
                overall_result = "FAIL"
            else:
                write_success = dut.write_mac(next_mac)
                if write_success:
                    append_to_mactracker(serial_number, next_mac)
                    log_step(
                        event="MAC Address",
                        step=f"Writing Next MAC Address",
                        result="PASS",
                        measured= f"{next_mac}",
                        message=f"Successfully wrote new mac and appended mac tracker"
                    )
                else:
                    log("MAC write failed — NOT logging")
                    log_step(
                        event="MAC Address",
                        step=f"Writing Next MAC Address",
                        result="FAIL",
                        #measured=f"{next_mac}",
                        message=f"MAC write failed"
                    )
                    overall_result = "FAIL"
        else:
            log(f"This Serial Number already has MAC: {existing_mac}")
            # Read current DUT MAC
            result = dut.client.read_holding_registers(address=603, count=3)
            if not result.isError():
                regs = result.registers
                mac_bytes = []
                for reg in regs:
                    mac_bytes.append((reg >> 8) & 0xFF)
                    mac_bytes.append(reg & 0xFF)
                dut_mac = ":".join(f"{b:02X}" for b in mac_bytes)
                log(f"DUT MAC currently: {dut_mac}")
                if (dut_mac == "00:00:00:00:00:00") or (dut_mac == "00:03:CA:00:00:04"):
                    log("DUT has default MAC — restoring from tracker")
                    dut.write_mac(existing_mac)
                    log_step(
                        event="MAC Address",
                        step=f"Restoring MAC Address",
                        result="PASS",
                        measured=f"MAC at Default... expected: {existing_mac}",
                        message=f"Successfully restored mac and to match mac tracker"
                    )
                else:
                    log("DUT MAC already set — no action needed")
                    log_step(
                        event="MAC Address",
                        step=f"Verifying MAC Address",
                        result="PASS",
                        measured=f"{existing_mac}",
                        message=f"Successfully Identified DUT's MAC within the tracker"
                    )
            else:
                log("Failed to read DUT MAC")
                log_step(
                    event="MAC Address",
                    step=f"Reading DUT's MAC",
                    result="FAIL",
                    measured=f"NONE",
                    expected=f"not NONE",
                    message=f"Failed to read DUT MAC"
                )
                overall_result = "FAIL"
    else:
        log("Test FAILED — skipping MAC assignment")
    # Ensure DUT connection is closed before GUI LED test
    try:
        dut.disconnect()
        log("DUT connection closed.")
    except Exception:
        log("DUT disconnect skipped or failed.")

    time.sleep(0.3)

    log("\n ============================================ ")
    log("\n Beginning Test Section 6")
    log("\n Starting LED Test")





    test_logger.close()
    return overall_result


if __name__ == "__main__":
    run_test_sequence()  # Standalone: uses print only
