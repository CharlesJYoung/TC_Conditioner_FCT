# meter.py - Keysight DAQ970A Control Module
# This module handles connection, configuration, and measurement operations
# for the DAQ970A data acquisition system via SCPI over VISA (HiSLIP/Ethernet).
from enum import nonmember

#Imports
# Explanation:
# - 'pyvisa' is the core library for instrument control using VISA (Virtual Instrument Software Architecture).
#   It abstracts communication over various backends like TCP/IP for HiSLIP (High-Speed LAN Instrument Protocol),
#   which is the preferred method for the DAQ970A over Ethernet as per the programming guide (pages 21-22 on LAN port usages).
# - We import the DAQ970A_CONFIG dict from config.py (located in the same project root as meter.py, per our file structure).
#   This keeps connection details centralized and easy to update without touching this file.
# - 'time' module is imported here for potential future use in timeouts or delays during reads/writes,
#   but we won't use it yet—it's a common utility for SCPI scripts to handle response settling.
# Type this by hand, save as meter.py in your project root (e.g., FCT_TempConditioner/meter.py), then run `python meter.py` in terminal
# to test imports (should print nothing if successful; errors will show immediately, e.g., if PyVISA isn't installed via pip).

import pyvisa
from src.utils.config import DAQ970A_CONFIG
import time

#connection function below
#use the 'visa_str' from config for the HiSLIP resource spec (TCP::IP::hislip0::INSTR;
# 'hislip0' is the DAQ970A's default port per p.21; port 0 means auto).
# Open the resource, set timeout_ms from config (2000ms gives ~2s for responses, safe for Ethernet latency).
# query '*IDN?' (SCPI common command, p.19) to verify: writes the cmd (auto-appends \n), reads the response.
# basic try/except for common fails (e.g., connection refused if IP's off—check config's 192.168.56.99).
# call connect_daq() at the bottom for standalone test (prints ID or error)
# maybe add a close() in a class wrapper
# Test: Run from root; expect print like "Connected: Keysight Technologies,DAQ970A,US12345678,01.02.00".

def connect_daq():
    rm = pyvisa.ResourceManager()
    try:
        daq = rm.open_resource(DAQ970A_CONFIG['visa_str'])
        daq.timeout = DAQ970A_CONFIG['timeout']
        #daq.write_termination = '\n'
        #daq.read_termination = '\n'                 #this and line above attempt to solve -420 error on daq and a failure to read new meter
        idn = daq.query('*IDN?')
        print(f"Connected: {idn.strip()}")
        return daq
    except pyvisa.VisaIOError as e:
        print(f"Connection failed: {e}")
        return None


def clear_errors(daq):
    err_list = []
    while True:
        err_str = daq.query("SYST:ERR?").strip()
        if err_str.startswith("+0,"):
            break
        err_list.append(err_str)
    if err_list:
        print(f"Cleared errors, which included: {err_list}")
    else:
        print("Cleared errors: [] (No errors found)")
    return err_list  # Or return None if not needed


"""  #first attempt at this function below...poor logic flow and execution, result: only one error cleared, and no logfile
def clear_errors():
    err_chk = daq.query(f"SYST:ERR?")
    err_list = []
    err_list.append({err_chk.strip})
    if err_chk.strip == "=0,'NO error'":
        print(f"Cleared all errors, which included: {err_list}")
        return None
    else:
        err_list.append({err_chk.strip})"""

def read_voltage(daq):      #used to have 2nd arg '101'
    try:
        value_str = daq.query(f"READ?")#daq.query(f'MEASure:VOLTage:DC? @{channel}')
        value_v = float(value_str.strip())
        value_mv = value_v * 1000
        print(f"Voltage on Meter: {value_v:.6f} V ({value_mv:.3f} mV)")
        return value_v
    except pyvisa.VisaIOError as e:
        print(f"Read failed on Meter: {e}")
        return None
def read_voltage_avg(daq, num_samples=10, delay=0.02):
    """
    Take multiple voltage readings and return the average.

    Args:
        daq: DAQ instrument handle
        num_samples (int): Number of samples to average
        delay (float): Delay between samples (seconds)

    Returns:
        float or None: Averaged voltage in volts, or None if all reads fail
    """
    samples = []

    for _ in range(num_samples):
        value = read_voltage(daq)
        if value is not None:
            samples.append(value)
        time.sleep(delay)

    if not samples:
        return None

    avg_v = sum(samples) / len(samples)
    avg_mv = avg_v * 1000

    print(f"DAQ Averaged Voltage: {avg_v:.6f} V ({avg_mv:.3f} mV) over {len(samples)} samples")

    return avg_v

if __name__ =="__main__":
    daq = connect_daq()
    if daq:
        clear_errors()
        read_voltage(daq) #change this if another channel is used
        clear_errors()
        daq.close()



