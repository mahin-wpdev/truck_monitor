"""
hardware_controller.py — Arduino LED নিয়ন্ত্রণ
pyserial দিয়ে Arduino-তে কমান্ড পাঠানো
"""
import serial
import serial.tools.list_ports
import time
import threading
import logging

logger = logging.getLogger(__name__)


class HardwareController:
    """Arduino LED Controller"""

    LED_COMMANDS = {
        "green":        "G",   # গাড়ি চালানো যাবে
        "yellow":       "Y",   # সতর্কতা
        "red":          "R",   # চালানো নিষিদ্ধ
        "off":          "B",   # সব বন্ধ
        "flash_red":    "F",   # প্রবেশ নিষেধ / Error
        "pulse_green":  "P",   # লগইন সফল
        "flash_yellow": "W",   # ৪ ঘ. পার সতর্কতা
    }

    def __init__(self, port=None, baud=9600, mock=False):
        self.port = port
        self.baud = baud
        self.mock = mock          # True = হার্ডওয়্যার ছাড়া চালানো (demo mode)
        self._ser = None
        self._lock = threading.Lock()
        self._connected = False
        self._last_state = "off"

    def auto_detect_port(self):
        """Arduino পোর্ট স্বয়ংক্রিয়ভাবে খুঁজুন"""
        ports = serial.tools.list_ports.comports()
        for p in ports:
            desc = (p.description or "").lower()
            if any(x in desc for x in ["arduino", "ch340", "cp210", "usb serial", "uart"]):
                logger.info(f"[HW] Arduino পাওয়া গেছে: {p.device} ({p.description})")
                return p.device
        if ports:
            logger.error(
                "[HW] Arduino খুঁজে পাওয়া যায়নি। "
                "Manually specify the port using --port argument or in admin settings. "
                f"Available ports: {[p.device for p in ports]}"
            )
            return None
        logger.warning("[HW] কোনো সিরিয়াল পোর্ট পাওয়া যায়নি")
        return None

    def connect(self):
        """Arduino-এর সাথে সংযোগ করুন"""
        with self._lock:
            if self.mock:
                logger.info("[HW] Mock mode — হার্ডওয়্যার সিমুলেশন চালু")
                self._connected = True
                return True

            if not self.port:
                self.port = self.auto_detect_port()

            if not self.port:
                logger.error("[HW] কোনো Arduino পোর্ট পাওয়া যায়নি। Connection failed.")
                self._connected = False
                return False

            try:
                self._ser = serial.Serial(self.port, self.baud, timeout=2)
                time.sleep(2)  # Arduino reset সময় দিন
                # Read all pending startup lines (Arduino may print multiple)
                while self._ser.in_waiting:
                    try:
                        resp = self._ser.readline().decode("utf-8", errors="ignore").strip()
                        if resp:
                            logger.info(f"[HW] Arduino: {resp}")
                    except Exception as e:
                        logger.debug(f"[HW] Error reading startup line: {e}")
                        break
                self._connected = True
                logger.info(f"[HW] সংযুক্ত: {self.port} @ {self.baud} baud")
                return True
            except serial.SerialException as e:
                logger.error(f"[HW] সংযোগ ব্যর্থ: {e}")
                self._connected = False
                return False

    def send(self, command_name):
        """LED কমান্ড পাঠান"""
        cmd = self.LED_COMMANDS.get(command_name, "B")
        self._last_state = command_name

        if self.mock:
            state_labels = {
                "green": "🟢 সবুজ LED — চালানো যাবে",
                "yellow": "🟡 হলুদ LED — সতর্কতা",
                "red": "🔴 লাল LED — নিষিদ্ধ",
                "off": "⚫ সব LED বন্ধ",
                "flash_red": "🔴🔴 লাল FLASH — Error",
                "pulse_green": "🟢🟢 সবুজ PULSE — লগইন সফল",
                "flash_yellow": "🟡🟡 হলudo FLASH — সময় শেষ",
            }
            logger.info(f"[HW Mock] {state_labels.get(command_name, command_name)}")
            return True

        # Check connection status first
        if not self._connected or not self._ser or not self._ser.is_open:
            logger.warning("[HW] Send attempted while not connected")
            return False

        with self._lock:
            try:
                self._ser.write(cmd.encode())
                self._ser.flush()
                return True
            except serial.SerialException as e:
                logger.error(f"[HW] পাঠána ব্যর্থ: {e}")
                self._connected = False
                return False

    def set_driving(self):
        """ড্রাইভিং চলছে — সবুজ"""
        return self.send("green")

    def set_warning(self, flash=False):
        """সতর্কতা — হলুদ"""
        return self.send("flash_yellow" if flash else "yellow")

    def set_blocked(self):
        """নিষিদ্ধ — লাল"""
        return self.send("red")

    def set_off(self):
        """বন্ধ"""
        return self.send("off")

    def set_error(self):
        """প্রবেশ নিষেধ — লাল flash"""
        return self.send("flash_red")

    def set_login_success(self):
        """লগইন সফল — সবুজ pulse (Arduino ends with green ON)"""
        return self.send("pulse_green")

    @property
    def is_connected(self):
        return self._connected

    @property
    def is_mock(self):
        return self.mock

    @property
    def current_state(self):
        return self._last_state

    def disconnect(self):
        # Send off command first (thread-safe, uses its own lock)
        self.send("off")
        with self._lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.close()
                except Exception as e:
                    logger.warning(f"[HW] Close warning: {e}")
            self._connected = False
        logger.info("[HW] সংযোগ বিচ্ছিন্ন")

    def list_ports(self):
        """উপলব্ধ সিরিয়াল পোর্টের তালিকা"""
        return [
            {"device": p.device, "description": p.description}
            for p in serial.tools.list_ports.comports()
        ]
