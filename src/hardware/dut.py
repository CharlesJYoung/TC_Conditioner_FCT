"""
DUT (Device Under Test) interface module.

This module provides a class for connecting to the DUT via Modbus TCP.
It follows a similar structure to p470.py and meter.py,
it adopts the register reading and unpacking
for accurate float decoding (little-endian 32-bit from two input registers).

- Uses config from src.utils.config.
- Class-based interface with connect() method.
- Simple connection test and status message.
- read_input_voltage() now matches spark.py: read_input_registers with count= and device_id= as keywords.

Requires: pymodbus library (add to requirements.txt if not present).
Requires: struct for float unpacking.
"""
import time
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

        for attempt in range(3):
            try:
                if self.client:
                    self.client.close()

                self.client = ModbusTcpClient(host, port=port, timeout=1.0)

                if self.client.connect():
                    self.connected = True
                    print(f"Successfully connected to DUT at {host}:{port}")
                    return True
                else:
                    print(f"Connect attempt {attempt + 1} failed")
                    time.sleep(0.5)

            except Exception as e:
                print(f"Connection error: {e}")
                time.sleep(0.5)

        print(f"Failed to connect to DUT at {host}:{port}")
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

        DUT channels are numbered 0–7.
        Each channel occupies two input registers:

            ch0 -> 140–141
            ch1 -> 142–143
            ...
            ch7 -> 154–155
        """

        if not 0 <= ch <= 7:
            raise ValueError(f"DUT channel must be 0–7, got {ch}")

        # Calculate starting register for requested channel
        start_register = 140 + (ch * 2)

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

    def write_serial_number(self, serial_string: str) -> bool:
        """
        Write the DUT serial number across registers:

            613 -> MSW (upper 16 bits of 32-bit serial number)
            614 -> LSW (lower 16 bits)
            615 -> ASCII code of revision letter

        Args:
            serial_string (str): Full serial (e.g. "12345678_A")

        Returns:
            bool: True if write successful, False otherwise
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            # ---- Parse serial string ----
            number_part, letter_part = serial_string.split("_")

            serial_int = int(number_part)
            revision_ascii = ord(letter_part)

            # ---- Split 32-bit integer into two 16-bit words ----
            msw = (serial_int >> 16) & 0xFFFF
            lsw = serial_int & 0xFFFF

            print(f"\nParsed Serial:")
            print(f"  Full Number: {serial_int}")
            print(f"  MSW (reg 613): {msw}")
            print(f"  LSW (reg 614): {lsw}")
            print(f"  Revision ASCII (reg 615): {revision_ascii}")

            # ---- Read BEFORE values ----
            before = self.client.read_holding_registers(address=613, count=3)   #should be 613
            if before.isError():
                print("Failed to read registers 613–615 before write")
                return False

            print("\nRegisters BEFORE write:")
            print(f"  613: {before.registers[0]}")
            print(f"  614: {before.registers[1]}")
            print(f"  615: {before.registers[2]}")

            # ---- Write MSW + LSW ----
            result = self.client.write_registers(
                address=613,
                values=[msw, lsw]
            )

            if result.isError():
                print("Failed writing MSW/LSW to 613–614")
                return False

            # ---- Write ASCII revision ----
            result_rev = self.client.write_register(
                address=615,
                value=revision_ascii
            )

            if result_rev.isError():
                print("Failed writing revision ASCII to 615")
                return False

            # ---- Read AFTER values ----
            after = self.client.read_holding_registers(address=613, count=3)
            if after.isError():
                print("Failed to read registers 613–615 after write")
                return False

            print("\nRegisters AFTER write:")
            print(f"  613: {after.registers[0]}")
            print(f"  614: {after.registers[1]}")
            print(f"  615: {after.registers[2]}")

            # ---- Verification ----
            if (after.registers[0] != msw or
                    after.registers[1] != lsw or
                    after.registers[2] != revision_ascii):
                print("WARNING: Readback mismatch!")
                return False

            print("\nSerial number successfully written and verified.")
            return True

        except Exception as e:
            print(f"Error writing serial number: {e}")
            return False


    def write_register(self, address: int, value: int):
        """
        Write a single holding register to the DUT.
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            result = self.client.write_register(address=address, value=value)

            if result.isError():
                print(f"Failed writing register {address}")
                return False

            return True

        except Exception as e:
            print(f"Error writing register {address}: {e}")
            return False


    def read_register(self, address: int):
        """
        Read a single holding register from the DUT.
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            result = self.client.read_holding_registers(address=address, count=1)

            if result.isError():
                print(f"Failed reading register {address}")
                return None

            return result.registers[0]

        except Exception as e:
            print(f"Error reading register {address}: {e}")
            return None

    def debug_connect_sense(self, duration_sec=30, interval=0.5):
        """
        Continuously read all connect sense discrete inputs for debugging.

        Args:
            duration_sec (int): How long to run the debug (seconds)
            interval (float): Time between reads (seconds)
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        print("\n=== CONNECT SENSE DEBUG START ===")

        start_time = time.time()

        while (time.time() - start_time) < duration_sec:
            states = []

            for ch in range(8):
                try:
                    result = self.client.read_discrete_inputs(address=ch, count=1)

                    if result.isError():
                        states.append("ERR")
                    else:
                        states.append(int(result.bits[0]))

                except Exception:
                    states.append("EXC")

            print(f"CH0-7: {states}")

            time.sleep(interval)

        print("=== CONNECT SENSE DEBUG END ===\n")

    def check_connect_sense(self, ch):
        """
        Returns True if connected, False if disconnected.
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            result = self.client.read_discrete_inputs(address=ch, count=1)

            if result.isError():
                print(f"Failed reading connect sense for ch{ch}")
                return None

            return bool(result.bits[0])

        except Exception as e:
            print(f"Error reading connect sense ch{ch}: {e}")
            return None

    def check_DISconnect_sense(self,ch):
        result = self.client.read_discrete_inputs(address=ch, count=1)

        if result.isError():
            return None

        return not bool(result.bits[0])

    def check_coldjunction(self):

        start_register = 130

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
        coldJunc_degC = struct.unpack("<f", byte_data)[0]

        if 35 >= coldJunc_degC >= 15:           #were apparently ok with ambient between 59 and 95 deg F
            result = "PASS"
        else:
            result = "FAIL"

        return coldJunc_degC, result

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()
        return False  # Re-raise any exceptions if needed

    def write_registers(self, start_address: int, values: list, chunk_size: int = 4):
        """
        Write multiple contiguous holding registers to the DUT in safe chunks.

        Args:
            start_address (int): Starting register address.
            values (list): List of integer values to write.
            chunk_size (int): Maximum number of registers to write per Modbus request.
                              Default is 4, safe for your 632-636 block.

        Returns:
            bool: True if all writes succeeded, False if any chunk failed.
        """
        if not self.connected:
            raise RuntimeError("DUT not connected")

        total = len(values)
        for i in range(0, total, chunk_size):
            chunk = values[i:i + chunk_size]
            addr = start_address + i
            try:
                result = self.client.write_registers(address=addr, values=chunk)
                if result.isError():
                    print(f"Failed writing registers {addr}–{addr + len(chunk) - 1}")
                    return False
            except Exception as e:
                print(f"Error writing registers {addr}–{addr + len(chunk) - 1}: {e}")
                return False

        return True

    def read_registers(self, start_address: int, count: int):
        """
        Read multiple holding registers in one transaction.
        """
        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            result = self.client.read_holding_registers(address=start_address, count=count)

            if result.isError():
                print(f"Failed reading registers {start_address}–{start_address + count - 1}")
                return None

            return result.registers

        except Exception as e:
            print(f"Error reading registers {start_address}–{start_address + count - 1}: {e}")
            return None

    def read_input_voltage_avg(self, ch: int, num_samples=10, delay=0.02):
        """
        Take multiple DUT voltage readings and return the average.

        Args:
            ch (int): Channel number (0–7)
            num_samples (int): Number of samples to average
            delay (float): Delay between samples (seconds)

        Returns:
            float or None: Averaged voltage in uV, or None if all reads fail
        """

        samples = []

        for _ in range(num_samples):
            val = self.read_input_voltage(ch)
            if val is not None:
                samples.append(val)
            time.sleep(delay)

        if not samples:
            return None

        avg_uv = sum(samples) / len(samples)
        avg_mv = avg_uv / 1000

        print(f"DUT Averaged Voltage: {avg_mv:.3f} mV over {len(samples)} samples")

        return avg_uv

    def write_mac(self, mac_string: str) -> bool:
        """
        Write MAC address to DUT and verify.

        Args:
            mac_string (str): format "00:11:22:33:44:55"

        Returns:
            bool: True if write + verify successful
        """

        if not self.connected:
            raise RuntimeError("DUT not connected")

        try:
            # ---- Convert string to bytes ----
            mac_bytes = [int(b, 16) for b in mac_string.split(":")]

            # ---- Pack into registers----
            mac_regs_to_write = [
                (mac_bytes[0] << 8) | mac_bytes[1],
                (mac_bytes[2] << 8) | mac_bytes[3],
                (mac_bytes[4] << 8) | mac_bytes[5],
            ]

            print(f"Writing MAC: {mac_string}")
            print(f"Registers: {mac_regs_to_write}")

            # ---- WRITE ALL REGISTERS AT ONCE (REQUIRED BY DUT) ----
            print("Writing MAC registers in one transaction...")

            success = self.write_registers(603, mac_regs_to_write, chunk_size=3)

            if not success:
                print("WARNING: Bulk write reported failure — will verify anyway")

            if not success:
                print("WARNING: One or more writes reported failure — continuing to verification")

            # ---- READ BACK (READ ALL AT ONCE — IMPORTANT) ----
            time.sleep(0.6)

            result = self.client.read_holding_registers(address=603, count=3)

            if result.isError():
                print("Failed to read back MAC registers")
                return False

            mac_regs_rb = result.registers

            # ---- Decode readback ----
            mac_bytes_rb = []
            for reg in mac_regs_rb:
                mac_bytes_rb.append((reg >> 8) & 0xFF)
                mac_bytes_rb.append(reg & 0xFF)

            mac_str_rb = ":".join(f"{b:02X}" for b in mac_bytes_rb)

            print(f"Readback MAC: {mac_str_rb}")

            # ---- VERIFY ----
            if mac_str_rb.upper() != mac_string.upper():
                print("MAC verification FAILED")
                return False

            print("MAC write + verification SUCCESS")
            return True

        except Exception as e:
            print(f"Error in write_mac: {e}")
            return False


    def check_eeprom(self, log):
        log("\nReading EEPROM registers (raw)...")

        doSelfTest = self.read_register(406)
        selfTestResult = self.read_register(407)    #These are not eeprom mapped to modbus

        eeprom_addresses = [                        #these are actually MODBUS Addresses...
            600,  # Board Rev
            603, 604, 605,  # MAC Address
            606, 607,  # IP Address
            612,  # Self Test Count
            624, 625  # Normalization Date
        ]

        # ---- DECODE EEPROM DATA ----

        board_rev = self.read_register(600)

        mac_regs = [self.read_register(603),
                    self.read_register(604),
                    self.read_register(605)]

        ip_regs = [self.read_register(606),
                   self.read_register(607)]

        self_test = self.read_register(612)

        date_reg = self.read_register(624)
        year_reg = self.read_register(625)

        # read & decode LED register
        led_reg = self.read_register(599)       #this is also not eeprom mapped to modbus

        # ---- Decode MAC ----
        mac_bytes = []
        for reg in mac_regs:
            mac_bytes.append((reg >> 8) & 0xFF)
            mac_bytes.append(reg & 0xFF)
        mac_str = ":".join(f"{b:02X}" for b in mac_bytes)

        # ---- Decode IP ----
        ip_bytes = []
        for reg in ip_regs:
            ip_bytes.append((reg >> 8) & 0xFF)
            ip_bytes.append(reg & 0xFF)
        ip_str = ".".join(str(b) for b in ip_bytes)

        # ---- Decode Date ----
        day = (date_reg >> 8) & 0xFF
        month = date_reg & 0xFF

        # Swap bytes for year
        year = ((year_reg & 0xFF) << 8) | ((year_reg >> 8) & 0xFF)

        #Decode or leave raw self test


        # ---- Display ----
        log("\n===== EEPROM DATA (DECODED) =====")
        log(f"Board Rev        : 0x{board_rev:04X}")
        log(f"MAC Address      : {mac_str}")
        log(f"IP Address       : {ip_str}")
        log(f"Self Test Count  : {self_test}")
        log(f"Normalization Date: {month:02}/{day:02}/{year}")
        log("=============================")
        log(f"LED Control Register 599 is: {led_reg}")
        log(f"Do Self Test register was read to be: {doSelfTest}")
        log(f"Self Test Result register was read to be: {selfTestResult} (0x{selfTestResult:04X})")

        return {
            "board_rev": board_rev,
            "mac": mac_str,
            "ip": ip_str,
            "self_test": selfTestResult,
            "self_test_pass": (selfTestResult == 0xFFFF and self_test!=0),
            "date": f"{month:02}/{day:02}/{year}",
            "led_reg": led_reg
        }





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