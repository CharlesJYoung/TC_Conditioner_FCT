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

    def read_input_voltage(self, ch: int):
        """
        Read input voltage for a given DUT channel.

        DUT channels are numbered 1–8.
        Each channel occupies two holding registers:
            ch1 -> 140–141
            ch2 -> 142–143
            ...
            ch8 -> 154–155
        """

        if not 1 <= ch <= 8:
            raise ValueError(f"DUT channel must be 1–8, got {ch}")

        # Calculate starting register for requested channel
        start_register = 138 + (ch * 2)

        regs = self.client.read_input_registers(start_register, count=2)
        if not regs or not regs.registers:
            return None

        # Combine two 16-bit registers into 32-bit little-endian float
        high_word = regs.registers[0]
        low_word = regs.registers[1]

        # Reassemble raw 32-bit value
        combined = (high_word << 16) | low_word

        # Convert to bytes using DUT's byte order
        byte_data = combined.to_bytes(4, byteorder="little")

        # Decode IEEE-754 float32
        value_mv = struct.unpack("<f", byte_data)[0]

        return value_mv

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