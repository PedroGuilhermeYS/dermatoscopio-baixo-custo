"""Finge ser o ESP32 para testar o servidor e o site sem a placa.

    python ferramentas/simulador_esp32.py            (acha o servidor sozinho)
    python ferramentas/simulador_esp32.py --servidor 192.168.0.10:8000

As imagens são desenhos marcados como SIMULADOR, não fotos de pele.
Fala exatamente o mesmo protocolo do firmware (docs/ARQUITETURA.md).
"""

import argparse
import asyncio
import io
import json
import math
import socket
import time
import urllib.request

import websockets
from PIL import Image, ImageDraw

FPS = 12


def descobrir(porta_udp: int) -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.6)
        for _ in range(3):
            for destino in ("255.255.255.255", "127.0.0.1"):
                s.sendto(b"DERMATOSCOPIO?", (destino, porta_udp))
            try:
                dados, (ip, _) = s.recvfrom(64)
            except OSError:
                continue
            return f"{ip}:{dados.decode().removeprefix('DERMATOSCOPIO-SERVIDOR ')}"
    raise SystemExit("Servidor não encontrado. Ele está ligado?")


def desenhar_quadro() -> bytes:
    t = time.monotonic()
    img = Image.new("RGB", (800, 600), (205, 170, 150))
    d = ImageDraw.Draw(img)
    x, y = 400 + 30 * math.sin(t), 300 + 20 * math.cos(t * 1.3)
    d.ellipse((x - 120, y - 95, x + 120, y + 95), fill=(120, 80, 62))
    d.ellipse((x - 60, y - 50, x + 50, y + 45), fill=(88, 56, 44))
    d.text((24, 545), f"SIMULADOR  {time.strftime('%H:%M:%S')}", fill=(20, 20, 20), font_size=34)
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=85)
    return saida.getvalue()


def enviar_foto(url: str, jpeg: bytes, decorrido_ms: int) -> None:
    pedido = urllib.request.Request(
        url, data=jpeg, method="POST",
        headers={"Content-Type": "image/jpeg", "X-Decorrido-Ms": str(decorrido_ms)},
    )
    with urllib.request.urlopen(pedido, timeout=8):
        pass


async def capturar(servidor: str, sessao: str, total: int, intervalo_ms: int) -> None:
    inicio = time.monotonic()
    for n in range(1, total + 1):
        await asyncio.sleep(max(0, inicio + n * intervalo_ms / 1000 - time.monotonic()))
        decorrido = int((time.monotonic() - inicio) * 1000)
        url = f"http://{servidor}/api/sessoes/{sessao}/quadros/{n}"
        await asyncio.to_thread(enviar_foto, url, desenhar_quadro(), decorrido)
        print(f"foto {n}/{total} enviada aos {decorrido} ms")


async def transmitir(servidor: str) -> None:
    async with websockets.connect(f"ws://{servidor}/ws/dispositivo", origin="file://") as ws:
        print(f"conectado a {servidor}")
        await ws.send(json.dumps({"tipo": "ola", "id": "derma-simulador", "firmware": "simulador", "ip": "-"}))

        async def video():
            proximo_status = 0.0
            while True:
                await ws.send(desenhar_quadro())
                if time.monotonic() >= proximo_status:
                    await ws.send(json.dumps({"tipo": "status", "rssi": -55, "fps": FPS, "memoria": 200000}))
                    proximo_status = time.monotonic() + 5
                await asyncio.sleep(1 / FPS)

        tarefa_video = asyncio.create_task(video())
        capturas = set()
        try:
            async for comando in ws:
                partes = comando.split()
                if len(partes) == 4 and partes[0] == "CAPTURAR":
                    tarefa = asyncio.create_task(capturar(servidor, partes[1], int(partes[2]), int(partes[3])))
                    capturas.add(tarefa)
                    tarefa.add_done_callback(capturas.discard)
        finally:
            tarefa_video.cancel()


async def principal(args) -> None:
    while True:
        servidor = args.servidor or descobrir(args.porta_udp)
        try:
            await transmitir(servidor)
        except (OSError, websockets.WebSocketException) as erro:
            print("conexão perdida:", erro)
        await asyncio.sleep(2)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--servidor", help="endereço:porta (padrão: busca automática)")
    p.add_argument("--porta-udp", type=int, default=50505)
    try:
        asyncio.run(principal(p.parse_args()))
    except KeyboardInterrupt:
        pass
