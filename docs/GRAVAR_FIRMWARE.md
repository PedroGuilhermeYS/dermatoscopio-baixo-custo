# Gravar o firmware no ESP32-S3

> O firmware foi escrito com base nas versões abaixo, conferindo o código das bibliotecas, mas **ainda não foi compilado nem testado na placa**. Se a Arduino IDE mostrar erro, guarde a mensagem completa.

## 1. Preparar a Arduino IDE (uma vez)

1. Em **Arquivo > Preferências > URLs adicionais**, adicione:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. Em **Ferramentas > Placa > Gerenciador de placas**, instale **esp32 by Espressif Systems**, versão **3.3.13**. Evite a 4.0.0 por enquanto: é muito recente e o WiFiManager 2.0.17 é anterior a ela.
3. Em **Ferramentas > Gerenciar bibliotecas**, instale:
   - **WebSockets**, de Markus Sattler, versão **2.7.2**
   - **WiFiManager**, de tzapu, versão **2.0.17**

## 2. Escolher a placa

Abra `firmware/dermatoscopio/dermatoscopio.ino`. Em `config.h`, deixe ativa a linha da sua placa:

| Placa | Opção |
|---|---|
| ESP32-S3-CAM genérica (N16R8), Freenove ESP32-S3-WROOM CAM, ESP32-S3-EYE | `PLACA_ESP32S3_CAM` (padrão) |
| Seeed XIAO ESP32S3 Sense | `PLACA_XIAO_ESP32S3_SENSE` |

No menu **Ferramentas** (ESP32-S3-CAM N16R8):

| Opção | Valor |
|---|---|
| Placa | ESP32S3 Dev Module |
| PSRAM | **OPI PSRAM** (sem isso a câmera não inicia) |
| Flash Size | 16MB |
| Partition Scheme | Huge APP (3MB No OTA/1MB SPIFFS) |
| USB CDC On Boot | Enabled na porta USB nativa, Disabled na porta UART/COM |

Para a XIAO, escolha a placa **XIAO_ESP32S3** e PSRAM **OPI PSRAM**.

## 3. Gravar

Conecte o cabo USB, escolha a porta e clique em **Carregar**. Se a placa não for reconhecida, segure **BOOT**, aperte e solte **RESET**, solte **BOOT** e tente de novo.

## 4. Conferir

Abra o **Monitor Serial** em 115200. O esperado:

```
Dermatoscopio 1.0.0
[wifi] Conectado a "MinhaRede", IP 192.168.100.50, sinal -52 dBm
[camera] Sensor detectado, PID 0x0026
[servidor] Tentando 192.168.100.124:8000
[servidor] Conectado a 192.168.100.124:8000
```

| Mensagem | Solução |
|---|---|
| `PSRAM nao encontrada` | Ajuste **Ferramentas > PSRAM** |
| `[camera] Falha ao iniciar` | Encaixe o cabo flat de novo; confira a placa em `config.h` |
| Imagem de cabeça para baixo ou espelhada | `IMAGEM_INVERTER_VERTICAL` e `IMAGEM_ESPELHAR` em `config.h` |
