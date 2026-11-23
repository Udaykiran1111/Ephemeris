import socket

with open("port_res.txt", "w") as f:
    for port in [5432, 5435, 8000, 8001]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        res = s.connect_ex(('127.0.0.1', port))
        s.close()
        msg = f"Port {port}: {'OPEN' if res == 0 else f'CLOSED ({res})'}\n"
        f.write(msg)
        print(msg)
