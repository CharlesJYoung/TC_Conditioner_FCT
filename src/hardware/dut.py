"""
DUT (Device Under Test) interface module.

This module provides a class for connecting to the DUT via Modbus TCP.
It follows a similar structure to p470.py and meter.py for consistency,
while adopting the register reading and unpacking approach from spark.py
for accurate float decoding (little-endian 32-bit from two input registers).

- Uses config from src.utils.config.
- Class-based interface with connect() method.
- Simple connection test and status message.
- read_input_voltage() now matches spark.py: read_input_registers with count= and device_id= as keywords.

Requires: pymodbus library (add to requirements.txt if not present).
Requires: struct for float unpacking.
"""

import struct
from pymodbus.client import ModbusTcpClient  # Note: Correct import path for pymodbus v3+
from pymodbus.exceptions import ModbusException
from src.utils.config import DUT_CONFIG

class DUT:
    """
    Class for interfacing with the Device Under Test (DUT) via Modbus TCP.

    Example usage:
        dut = DUT()
        dut.connect()
        voltage = dut.read_input_voltage()
        print(f"Input voltage: {voltage} uV")
        dut.disconnect()
    """

    def __init__(self):
        self.config = DUT_CONFIG
        self.client = None
        self.connected = False

    def connect(self):
        """
        Establish connection to the DUT.

        Returns:
            bool: True if connected successfully, False otherwise.
        """
        host = self.config['host']
        port = self.config['port']
        timeout = 0.05  # Short timeout for quick connect test

        try:
            self.client = ModbusTcpClient(host, port=port, timeout=timeout)
            if self.client.connect():
                self.connected = True
                print("Successfully connected to DUT at {}:{}".format(host, port))
                return True
            else:
                print("Failed to connect to DUT at {}:{}".format(host, port))
                return False
        except ModbusException as e:
            print("Modbus connection error: {}".format(e))
            return False
        except Exception as e:
            print("Unexpected error during DUT connection: {}".format(e))
            return False

    def disconnect(self):
        """
        Close the connection to the DUT.
        """
        if self.client:
            self.client.close()
            self.connected = False
            print("Disconnected from DUT")

    def read_input_voltage(self):
        """
        Read input voltage from input registers 146 (upper word) and 147 (lower word)
        as 32-bit float in microvolts, matching the approach in spark.py.

        Returns:
            float: Voltage in uV if successful, None otherwise.
        """
        if not self.connected:
            print("Not connected to DUT. Call connect() first.")
            return None

        try:
            # Match spark.py: address pos, then count= and device_id= as keywords
            # (fixes pos arg error: count is kw-only after * in pymodbus sig)
            result = self.client.read_input_registers(146, count=2, device_id=1)
            if result.isError():
                print("Modbus read error: {}".format(result))
                return None

            # Match spark.py unpacking: Combine as (reg146 << 16) | reg147, then little-endian bytes
            combined = (result.registers[0] << 16) | result.registers[1]
            byte_data = combined.to_bytes(4, byteorder='little')

            # Unpack as IEEE 754 float (little-endian)
            voltage_uv = struct.unpack('<f', byte_data)[0]
            return voltage_uv

        except ModbusException as e:
            print("Modbus read error: {}".format(e))
            return None
        except struct.error as e:
            print("Float unpack error: {}".format(e))
            return None
        except Exception as e:
            print("Unexpected error during read: {}".format(e))
            return None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()
        return False  # Re-raise any exceptions if needed

# For quick testing: Run a simple connection test and read
if __name__ == "__main__":
    dut = DUT()
    connected = dut.connect()
    if connected:
        voltage = dut.read_input_voltage()
        if voltage is not None:
            print("Input voltage: {:.3f} uV".format(voltage))
        else:
            print("Failed to read input voltage")
    else:
        print("Connection failed")
    dut.disconnect()