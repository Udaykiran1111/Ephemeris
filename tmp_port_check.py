import socket, sys

ports = [5432, 5435, 8000, 8001, 3000, 5173]
for port in ports:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.2)
    result = s.connect_ex(('127.0.0.1', port))
    if result == 0:
        print(f"Port {port}: OPEN", flush=True)
    else:
        print(f"Port {port}: CLOSED ({result})", flush=True)
    s.close()
