# Your P470 IP from web UI/PuTTY tests
P470_CONFIG = {'host': '192.168.56.100', 'port': 2000}  # Edit to match

#for meter connection, see manual, likely change IP addr later
DAQ970A_CONFIG = {'host': '192.168.56.99', 'port': 0,
                  'visa_str': 'TCPIP0::192.168.56.99::inst0::INSTR',
                  'timeout': 2000}

DUT_CONFIG = {'host': '192.168.56.10', 'port': 502}

TEST_VOLTAGE_MV = 75