"""Probe each candidate serial port: send a ping/status, read 1.5 s of output,
classify as CONTROLLER vs WORKER based on the response shape."""
import sys, time, serial, glob

ports = sorted(glob.glob("/dev/cu.usbmodem*"))
if len(ports) < 2:
    print("need 2 ports, got", ports); sys.exit(1)

for p in ports:
    try:
        s = serial.Serial(p, 115200, timeout=0.2)
    except Exception as e:
        print(p, "->", e); continue
    time.sleep(0.5)
    s.reset_input_buffer()
    s.write(b"ping\nstatus\n")
    s.flush()
    buf = b""
    t0 = time.time()
    while time.time() - t0 < 2.5:
        chunk = s.read(512)
        if chunk: buf += chunk
    s.close()
    txt = buf.decode("utf-8", "replace")
    role = "?"
    if "pong" in txt or "[CMD]" in txt or "I2C Test Controller" in txt:
        role = "CONTROLLER"
    elif "[WORKER" in txt or "rx=" in txt or "addr=" in txt:
        role = "WORKER"
    print(f"{p}  →  role={role}")
    for line in txt.splitlines()[-12:]:
        print(f"   | {line}")
    print()
