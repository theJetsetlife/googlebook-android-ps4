#!/usr/bin/env python3
"""Send the existing recovery-v2 loader to GoldHEN BinLoader on port 9090."""
import argparse
import hashlib
from pathlib import Path
import socket

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('ps4_ip')
parser.add_argument('--payload', type=Path, default=Path(__file__).with_name('googlebook-loader.bin'))
args = parser.parse_args()
payload = args.payload.read_bytes()
if hashlib.sha256(payload).hexdigest() != '6e6a84e5adc966c55c74cfa5fde3451d3c1cd5177b2f63f06675cb221744edfe':
    raise SystemExit('Existing loader hash mismatch')
with socket.create_connection((args.ps4_ip, 9090), timeout=15) as connection:
    connection.sendall(payload)
print('Recovery-v2 loader sent to GoldHEN BinLoader on port 9090')
