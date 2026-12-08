"""Finge ser o ESP32 para testar o servidor e o site sem a placa.

    python ferramentas/simulador_esp32.py            (acha o servidor sozinho)
    python ferramentas/simulador_esp32.py --servidor 192.168.0.10:8000
    python ferramentas/simulador_esp32.py --websocket   (vídeo sem UDP)

Só transmite vídeo, como o firmware: as fotos da IA são separadas pelo servidor.
As imagens são desenhos marcados como SIMULADOR, não fotos de pele.
Fala exatamente o mesmo protocolo do firmware (docs/ARQUITETURA.md).
"""

import argparse
import asyncio
import io
import json
import math
import random
import socket
import time

import websockets
from PIL import Image, ImageDraw

FPS = 25
PEDACO = 1400  # igual ao firmware


def pacotes_udp(jpeg: bytes, quadro: int) -> list[bytes]:
    partes = [jpeg[i:i + PEDACO] for i in range(0, len(jpeg), PEDACO)]
    return [b"DV" + bytes([1, 0]) + quadro.to_bytes(4, "big") + i.to_bytes(2, "big") + len(partes).to_bytes(2, "big") + p
            for i, p in enumerate(partes)]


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


async def transmitir(servidor: str, porta_udp: int, usar_udp: bool) -> None:
    async with websockets.connect(f"ws://{servidor}/ws/dispositivo", origin="file://") as ws:
        print(f"conectado a {servidor}")
        await ws.send(json.dumps({"tipo": "ola", "id": "derma-simulador", "firmware": "simulador", "ip": "-"}))
        host = servidor.rsplit(":", 1)[0]
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        estado = {"udp": usar_udp, "confirmado": 0.0, "inicio": time.monotonic()}
        quadro = random.getrandbits(32)

        async def video():
            nonlocal quadro
            proximo_status = 0.0
            while True:
                jpeg = desenhar_quadro()
                if estado["udp"] and time.monotonic() - max(estado["confirmado"], estado["inicio"]) > 3:
                    print("servidor não confirmou o UDP: usando o WebSocket")
                    estado["udp"] = False
                if estado["udp"]:
                    quadro = (quadro + 1) & 0xFFFFFFFF
                    for pacote in pacotes_udp(jpeg, quadro):
                        udp.sendto(pacote, (host, porta_udp))
                else:
                    await ws.send(jpeg)
                if time.monotonic() >= proximo_status:
                    await ws.send(json.dumps({"tipo": "status", "rssi": -55, "fps": FPS, "memoria": 200000}))
                    proximo_status = time.monotonic() + 5
                await asyncio.sleep(1 / FPS)

        tarefa_video = asyncio.create_task(video())
        try:
            async for msg in ws:
                if isinstance(msg, str) and json.loads(msg).get("tipo") == "video_udp":
                    if estado["udp"] and not estado["confirmado"]:
                        print("vídeo indo por UDP")
                    estado["confirmado"] = time.monotonic()
        finally:
            tarefa_video.cancel()
            udp.close()


async def principal(args) -> None:
    while True:
        servidor = args.servidor or descobrir(args.porta_udp)
        try:
            await transmitir(servidor, args.porta_udp, not args.websocket)
        except (OSError, websockets.WebSocketException) as erro:
            print("conexão perdida:", erro)
        await asyncio.sleep(2)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--servidor", help="endereço:porta (padrão: busca automática)")
    p.add_argument("--porta-udp", type=int, default=50505)
    p.add_argument("--websocket", action="store_true", help="manda o vídeo pelo WebSocket, sem UDP")
    try:
        asyncio.run(principal(p.parse_args()))
    except KeyboardInterrupt:
        pass
