"""Recording HTTP(S) proxy for the rehearsal: logs one line per request it receives ("REQ <first line>") and
answers 502 without forwarding anything. Used by deploy/smoke_test.py to prove the scheduler container makes no
outbound request while its switches are off. It runs on the internal `dbnet` network, which has no internet route.

    python -m deploy.mock_proxy [port]
"""
import asyncio
import sys


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        line = await asyncio.wait_for(reader.readline(), 10)
        print("REQ", line.decode("latin-1").strip(), flush=True)
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def main(port: int) -> None:
    server = await asyncio.start_server(handle, "0.0.0.0", port)
    print(f"mock proxy listening on {port}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8888))
