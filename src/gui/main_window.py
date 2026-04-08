# src/gui/main_window.py

import os
import sys
import re
import time
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QStackedWidget,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QToolButton# For multi-line setup text
)
from PySide6.QtCore import (
    Qt,
    QSize,
    QThread,
    Signal,
)
from PySide6.QtGui import QIcon
from src.tempcond_main import (run_test_sequence, DUT)
from src.logfile.setup import TestLogger

skipLED_Test = False

# Hard-coded plugin path (your working fix - keep it)
os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = (
    r"C:\Users\youngc\OneDrive - Illinois Tool Works, Inc\Desktop"
    r"\TC_Conditioner_FCT\tc_env\Lib\site-packages\PySide6\plugins\platforms"
)

class Worker(QThread):
    log_signal = Signal(str, str)   # Signal: (message, color) for GUI-safe logging
    result_signal = Signal(str)

    def __init__(self, serial, parent=None):
        super().__init__(parent)                    #first attempt to pass parent to QThread base class and fix type error
        self.serial = serial

    def run(self):
        # Run the test, passing a callback that emits the signal
        def callback(message):
            self.log_signal.emit(message, "black")  # Default color; enhance later

        self.log_signal.emit(f"Beginning test on SN {self.serial}...", "darkgreen")
        result = run_test_sequence(self.serial, log_callback=callback)
        self.final_result = result
        self.log_signal.emit("Test Sequence Complete", "darkblue")

        self.result_signal.emit(self.final_result)

class MainWindow(QMainWindow):
    def store_test_result(self, result):
        self.test_result = result

    def __init__(self):
        super().__init__()
        self.setWindowTitle("FCT Test Suite")
        self.setGeometry(100, 100, 600, 500)  # Adjustable size

        # Stacked widget to manage multiple screens
        self.stacked = QStackedWidget()
        self.setCentralWidget(self.stacked)

        # Screen 1: Product Selection
        screen1 = QWidget()
        layout1 = QVBoxLayout(screen1)
        layout1.setContentsMargins(20, 20, 20, 20)
        title1 = QLabel("Hello! What would you like to test today?")
        title1.setAlignment(Qt.AlignCenter)
        title1.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout1.addWidget(title1)

        # Horizontal layout for product buttons (add more here later)
        products_layout = QHBoxLayout()
        products_layout.setAlignment(Qt.AlignCenter)
        layout1.addLayout(products_layout)

        # Example product button (with image icon)
        # Assume image in 'resources/tempcond.png' - replace with your file path
        tempcond_btn = QToolButton()
        tempcond_btn.setIcon(QIcon("resources/tempcond.png"))
        tempcond_btn.setIconSize(QSize(180, 180))  # Larger looks better with text below
        tempcond_btn.setText("Temperature Conditioner")
        tempcond_btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)  # ← Magic line: text centered below icon
        tempcond_btn.setStyleSheet("""
            QToolButton {
                border: 1px solid #a0a0a0;
                border-radius: 4px;
                background-color: #f8f8f8;
                padding: 4px;
                font-size: 16px;
            }
            QToolButton:hover {
                background-color: #e0e0e0;
            }
            QToolButton:pressed {
                background-color: #d0d0d0;
            }
            QToolButton::icon {
                padding-bottom: 50px;   
            }
            QToolButton::text {
                padding-top: 0px;
            }
        """)
        tempcond_btn.clicked.connect(lambda: self.stacked.setCurrentIndex(1))
        products_layout.addWidget(tempcond_btn)

        """ tempcond_btn = QPushButton()
        tempcond_btn.setIcon(QIcon("resources/tempcond.png"))  # Load image as icon
        tempcond_btn.setIconSize(QSize(150, 150))  # Adjust size
        tempcond_btn.setText("TempCond")  # Text below icon
        tempcond_btn.setStyleSheet("font-size: 16px; padding: 10px;")
        tempcond_btn.clicked.connect(lambda: self.stacked.setCurrentIndex(1))  # To screen 2
        products_layout.addWidget(tempcond_btn) """

        # Add more products like this:
        # another_btn = QPushButton()
        # another_btn.setIcon(QIcon("resources/another_product.png"))
        # ... etc.

        self.stacked.addWidget(screen1)

        # Screen 2: Preliminary Setup Instructions
        screen2 = QWidget()
        layout2 = QVBoxLayout(screen2)
        layout2.setContentsMargins(20, 20, 20, 20)
        title2 = QLabel("Preliminary Setup Instructions")
        title2.setAlignment(Qt.AlignCenter)
        title2.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout2.addWidget(title2)

        # Scrollable text area for long instructions
        instructions_text = QTextEdit()
        instructions_text.setReadOnly(True)
        instructions_text.setStyleSheet("font-size: 17px;")
        instructions_text.setText(
            "1. Connect the Mini Thermocouple Connector block to the DUT. \n"
            "\n"
            "2. Power On the Blue P470 box by connecting the Power Cable. \n"
            "\n"
            "3. Ensure the P470 and DUT are now connected via both ends of \n" 
            "   the cable in step 1. \n"
            "\n"
            "4. Power on the Keysight DAQ970A, ensure it is connected. \n"
            "\n"
            "5. Check Network cables are fully seated on both ends to the swith and \n"
            "    each of the following: Test PC, DUT, P470, Keysight DAQ970A. \n"
            "\n"
            "6. Once everything is connected and Powered on, press 'Next' below, \n"
            "   Scan the Serial Number of the DUT, and press 'Start Test' "
        )  # Customize based on your PDFs/schematics
        scroll_area = QScrollArea()
        scroll_area.setWidget(instructions_text)
        scroll_area.setWidgetResizable(True)
        layout2.addWidget(scroll_area)

        # Next button
        next_btn = QPushButton("Next")
        next_btn.setStyleSheet("font-size: 16px; padding: 10px;")
        next_btn.clicked.connect(lambda: self.stacked.setCurrentIndex(2))  # To screen 3
        layout2.addWidget(next_btn, alignment=Qt.AlignCenter)

        self.stacked.addWidget(screen2)

        # Screen 3: Serial Input + Start (your existing code)
        screen3 = QWidget()
        layout3 = QVBoxLayout(screen3)
        layout3.setContentsMargins(20, 20, 20, 20)
        layout3.setSpacing(15)

        title3 = QLabel("Enter Device Serial Number")
        title3.setAlignment(Qt.AlignCenter)
        title3.setStyleSheet("font-size: 26px; font-weight: bold;")
        layout3.addWidget(title3)

        self.serial_input = QLineEdit()
        self.serial_input.setPlaceholderText("e.g. 12345678_A")
        self.serial_input.setMaxLength(10)
        self.serial_input.setStyleSheet("font-size: 18px; padding: 6px;")
        layout3.addWidget(self.serial_input)

        # Start button (replaces returnPressed for explicit action)
        start_btn = QPushButton("Start Test")
        start_btn.setStyleSheet("font-size: 23px; font-weight: bold; padding: 10px;")
        start_btn.clicked.connect(self.validate_and_start)
        layout3.addWidget(start_btn)

        self.status_label = QLabel("")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet("font-size: 14px; color: gray;")
        layout3.addWidget(self.status_label)

        self.stacked.addWidget(screen3)

        #
        # Progress log area (scrollable, read-only)
        self.progress_log = QTextEdit()
        self.progress_log.setReadOnly(True)
        self.progress_log.setStyleSheet("""
            font-size: 16px;
            background-color: #f8f8f8;
            border: 1px solid #c0c0c0;
            padding: 8px;
        """)
        self.progress_log.setMinimumHeight(180)  # Adjust as needed
        scroll_log = QScrollArea()
        scroll_log.setWidget(self.progress_log)
        scroll_log.setWidgetResizable(True)
        scroll_log.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout3.addWidget(scroll_log)
        #

    def validate_and_start(self):
        serial = self.serial_input.text().strip().upper()
        if not serial:
            self.status_label.setText("Please enter a serial number")
            self.status_label.setStyleSheet("font-size: 22px; font-weight: bold; color: orange;")
            return

        pattern = r'^\d{8}_[A-Z]$'  # noqa: W605  # Silences warning

        if re.match(pattern, serial):
            self.status_label.setText(f"Valid: {serial}")
            self.status_label.setStyleSheet("font-size:22px; color: green; font-weight: bold;")
            QMessageBox.information(self, "Success", f"Serial accepted:\n{serial}")

            self.test_start_time = time.time()    #Starts Test timer

            self.progress_log.clear()  # Clear old log

            # Disable Start button to prevent re-clicks
            start_btn = self.sender()  # The clicked button
            start_btn.setEnabled(False)
            self.serial_input.setEnabled(False)

            # Start thread
            self.worker = Worker(serial, parent=self)
            self.worker.log_signal.connect(self.log_message)  # Real-time log updates
            self.worker.finished.connect(lambda: self.on_test_finished(start_btn))
            self.worker.start()

        else:
            self.status_label.setText("Invalid format — use 8 digits _ LETTER (e.g. 12345678_A)")
            self.status_label.setStyleSheet("font-size: 22px; font-weight: bold; color: red;")
            QMessageBox.warning(self, "Invalid Serial", "Format must be 12345678_A")

        self.worker.result_signal.connect(self.store_test_result)

    def on_test_finished(self, start_btn):
        start_btn.setEnabled(True)

        # Run LED test
        led_result = "PASS"
        if not skipLED_Test:
            led_result = self.run_led_test()

        # Combine results
        final_result = "PASS"
        if self.test_result != "PASS" or led_result != "PASS":
            final_result = "FAIL"

        #End test timer
        end_time = time.time()
        elapsed_time = end_time - self.test_start_time
        self.log_message(f"TOTAL TEST TIME: {elapsed_time:.2f} seconds", "blue")

        logger = TestLogger(self.serial_input.text().strip().upper())

        logger.log(
            event="INFO",
            step="TEST END & TIME",
            measured=f"{elapsed_time:.2f}",
            units="sec",
            result=final_result,
            message=f"Full test duration including LED test. Final Test Result was {final_result}"
        )


        logger.close()

        # Display prominently
        if final_result == "PASS":
            QMessageBox.information(self, "FINAL RESULT", "PASS")
            self.log_message("FINAL RESULT: PASS", "green")
        else:
            QMessageBox.critical(self, "FINAL RESULT", "FAIL")
            self.log_message("FINAL RESULT: FAIL", "red")

    def log_message(self, message, color="black"):
        """Append a colored message to the progress log and auto-scroll"""
        html = f'<span style="color:{color};">{message}</span><br>'
        self.progress_log.append(html)
        # Auto-scroll to bottom
        self.progress_log.verticalScrollBar().setValue(self.progress_log.verticalScrollBar().maximum())


    #

    def run_led_test(self):
        """
        Operator-driven LED verification test.
        """
        led_overall_result = "PASS"
        # ---- Initial instruction prompt ----
        reply = QMessageBox.information(
            self,
            "LED Test",
            "The LED test is about to begin.\n\n"
            "You will see a series of prompts asking you to verify the LED color on the DUT.\n\n"
            "Press OK to continue.",
            QMessageBox.Ok
        )

        # ---- Connect to DUT ----
        dut = DUT()
        test_logger = TestLogger(self.serial_input.text().strip().upper())
        if not dut.connect():
            QMessageBox.critical(self, "Error", "Failed to connect to DUT for LED test.")
            return

        # ---- LED Test Steps ----
        led_steps = [
            (4, "BLUE"),
            (1, "RED"),
            (2, "GREEN")
        ]

        for value, color in led_steps:

            # Write register to change LED
            success = dut.write_register(599, value)

            if not success:
                self.log_message(f"LED {color}: WRITE FAILED", "red")
                continue

            # Prompt operator
            reply = QMessageBox.question(
                self,
                "LED Verification",
                f"Check the LED.\n\nIs it {color}?\n\n"
                "Press YES for PASS, NO for FAIL.",
                QMessageBox.Yes | QMessageBox.No
            )

            if reply == QMessageBox.Yes:
                self.log_message(f"LED {color}: PASS", "green")
                result = "PASS"
            else:
                self.log_message(f"LED {color}: FAIL", "red")
                result = "FAIL"
                led_overall_result = "FAIL"

            test_logger.log(
                event="MEASURE",
                step="LED_TEST",
                measured=color,
                result=result,
                message=f"Operator verified LED color {color}"
            )

        # ---- Done ----
        dut.disconnect()
        test_logger.close()
        QMessageBox.information(
            self,
            "LED Test Complete",
            "LED test complete."
        )

        return led_overall_result

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())