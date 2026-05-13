#!/usr/bin/env python3
"""Tiny helper: list every USB serial port so you can pick the controller / worker."""

import serial.tools.list_ports

for p in serial.tools.list_ports.comports():
    print(f"{p.device}\t{p.description}\t{p.manufacturer}\t{p.serial_number}")
