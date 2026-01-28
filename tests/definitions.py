"""
Test definitions and limits for TC Conditioner FCT.

This file is DATA ONLY.
no GUI interaction.
"""

# ---- P470 Simulator Tests ----

P470_OUTPUT_MV_TEST = {
    "name": "P470 Output Accuracy",
    "expected_mv": 75.0,
    "tolerance_mv": 1.0,
    "units": "mV",
    "used_by": ["channel_accuracy"]
}

# ---- DUT Input Tests ----

DUT_INPUT_MV_TEST = {
    "name": "DUT Input Accuracy",
    "expected_mv": 75.0,
    "tolerance_mv": 0.5,
    "units": "mV",
    "used_by": ["run_test_sequence"]
}
