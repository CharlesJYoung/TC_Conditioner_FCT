# src/hardware/p470.py: Minimal Ethernet for P470 – Set mV, route to D9 test, read, save (p.21-26)

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # Up 3 to root (remove for tempcond_main.py)

import socket
import logging
from typing import Optional
from src.utils.config import P470_CONFIG

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class P470Interface:
    def __init__(self, host: str = P470_CONFIG['host'], port: int = P470_CONFIG['port']):
        self.host = host
        self.port = port
        self.sock: Optional[socket.socket] = None
        self.connected = False

    def connect(self) -> bool:
        logger.info(f"Connecting to P470 at {self.host}:{self.port}...")
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(5)
            self.sock.connect((self.host, self.port))
            self.connected = True
            reply = self._send_raw("HELP\r\n")
            logger.info(f"SUCCESS: Connected! (Reply starts: {reply.strip()[:50]}...)")
            return True
        except socket.error as e:
            logger.error(f"FAILED: Connect error - {e}")
            return False

    def set_channel_type_mv(self, ch: int) -> bool:
        """SET <ch> TYPE M (p.21: Millivolt mode). Returns True if 'OK'."""
        if not 0 <= ch <= 7:
            logger.error("Invalid channel (0-7)")
            return False
        cmd = f"SET {ch} TYPE M\r\n"
        reply = self._send_raw(cmd)
        if reply.strip() == "OK":
            logger.info(f"SUCCESS: Set ch{ch} type to M (mV mode)")
            return True
        logger.error(f"FAILED: Type reply '{reply.strip()}' != OK")
        return False

    def set_channel_value(self, ch, mv: float) -> bool:
        """VALUE <ch> <mv> (p.23: Set mV). Returns True if 'OK'."""
        #if not 0 <= ch <= 7 or ch == "01234567":
         #   logger.error("Invalid channel (0-7)")
          #  return False
        cmd = f"VALUE {ch} {mv:.3f}\r\n"
        reply = self._send_raw(cmd)
        if reply.strip() == "OK":
            logger.info(f"SUCCESS: Set ch{ch} to {mv:.3f} mV")
            return True
        logger.error(f"FAILED: Value reply '{reply.strip()}' != OK")
        return False

    def route_to_test_output(self, ch: int) -> bool:
        """RELAYS k8 k<n> to route ch to D9 pins 6/7 via BIST bus (p.26, order per example K8 K5). Returns True if 'OK'."""
        if not (0 <= ch <= 7):
            logger.error("Invalid channel (0-7)")
            return False
        k_ch = ch #-1  # k1 for ch2
        cmd = f"RELAYS k8 k{k_ch}\r\n"  # k8 first (BIST to D9), then k<n> (ch to BIST)
        reply = self._send_raw(cmd)
        if reply.strip() == "OK":
            logger.info(f"SUCCESS: Routed ch{ch} (k8 k{k_ch}) to D9 pins 6/7")
            return True
        logger.error(f"FAILED: Relay reply '{reply.strip()}' != OK")
        return False

    def UNroute_to_test_output(self):
        cmd = f"RELAYS OFF\r\n" #turns all relays off, putting output that was on test back to dut
                        #this was primarily made for the demo
        reply = self._send_raw(cmd)
        if reply.strip() == "OK":
            logger.info(f"SUCCESS: Test output relay turned off")
            return True
        logger.error(f"FAILED: to turn off test Relay reply '{reply.strip()}' != OK")
        return False

#   THIS WHOLE FUNCTION IS A GOOD IDEA, BUT P470 DOESNT HAVE COMMAND TO CHECK RELAY STATE
   # def get_relay_state(self) -> str:
       # """Query RELAYS state (p.26)."""
        #cmd = "RELAYS\r\n"
    #    reply = self._send_raw(cmd).strip()
     #   logger.info(f"Current relay state: {reply}")
      #  return reply

    def save_settings(self) -> bool:
        """SAVE ALL to persist type/value/relays (p.25). Returns True if 'OK'."""
        cmd = "SAVE ALL\r\n"
        reply = self._send_raw(cmd)
        if reply.strip() == "OK":
            logger.info("SUCCESS: Settings saved (persists on reboot)")
            return True
        logger.error(f"FAILED: Save reply '{reply.strip()}' != OK")
        return False

    def get_channel_value(self, ch: int) -> Optional[float]:
        """VALUE <ch> query (p.23: Returns current mV)."""
        cmd = f"VALUE {ch}\r\n"
        reply = self._send_raw(cmd)
        stripped = reply.strip()
        if stripped != "ERR":
            try:
                value = float(stripped)
                logger.info(f"SUCCESS: Read ch{ch} = {value:.3f} mV")
                return value
            except ValueError:
                logger.error(f"FAILED: Invalid mV in reply '{stripped}'")
        else:
            logger.error("FAILED: VALUE returned ERR")
        return None

    def _send_raw(self, cmd: str) -> str:
        if not self.connected or not self.sock:
            return "ERR: Not connected"
        try:
            self.sock.sendall(cmd.encode('ascii'))
            reply = self.sock.recv(1024).decode('ascii')
            return reply
        except Exception as e:
            logger.error(f"Send error: {e}")
            return "ERR"

    def disconnect(self):
        if self.sock:
            self.sock.close()
        self.connected = False
        logger.info("Disconnected from P470")

# Test: Connect → Type M → Set 75mV → Route to D9 → Query relay → Save → Read → Stub verify
if __name__ == "__main__":
    p470 = P470Interface()
    if p470.connect():
        ch, test_mv = 1, 75.0  # Channel 1 for k8 k1
        if (p470.set_channel_type_mv(ch) and
            p470.set_channel_value(ch, test_mv) and
            p470.route_to_test_output(ch)):
          # p470.get_relay_state()  # Confirm "k8 k1"
            #if p470.save_settings():
            read_mv = p470.get_channel_value(ch)
            if read_mv is not None:
                meter_mv = read_mv - 0.001  # Stub drop
                logger.info(f"Verify: P470={read_mv:.3f} mV, Meter stub={meter_mv:.3f} mV")
                if abs(read_mv - test_mv) < 0.01:
                    logger.info("PASS: Within spec (check real meter on D9 pins 6/7)")
                else:
                    logger.error("FAIL: Out of tolerance")
            else:
                logger.error("Verify skipped—read failed")
        p470.disconnect()
    else:
        logger.error("Test aborted—no connection")