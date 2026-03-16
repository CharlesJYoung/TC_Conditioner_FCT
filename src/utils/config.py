# Your P470 IP from web UI/PuTTY tests
P470_CONFIG = {'host': '192.168.100.100', 'port': 2000}  # Edit to match
    #'host': '172.17.1.11'
    #'host': '192.168.56.100', 'port': 2000

#for meter connection, see manual, likely change IP addr later
DAQ970A_CONFIG = {'host': '192.168.100.9', 'port': 0,
                  'visa_str': 'TCPIP0::192.168.100.9::inst0::INSTR',
                  'timeout': 2000}
#'host': '172.17.1.3'

DUT_CONFIG = {'host': '192.168.100.30', 'port': 502}
    #'host': '192.168.56.10'
    #'host': '172.17.1.10'

TEST_VOLTAGE_MV = 75