# Gravar o firmware no ESP32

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
| ESP32-CAM-V2.0 com USB-C na própria placa (módulo ESP-32S, ex.: Kuongshun) | `PLACA_ESP32_CAM_AITHINKER` (padrão) |
| ESP32-CAM AI-Thinker comum com a base ESP32-CAM-MB | `PLACA_ESP32_CAM_AITHINKER` (padrão) |
| ESP32-S3-CAM genérica (N16R8), Freenove ESP32-S3-WROOM CAM, ESP32-S3-EYE | `PLACA_ESP32S3_CAM` |
| Seeed XIAO ESP32S3 Sense | `PLACA_XIAO_ESP32S3_SENSE` |

### ESP32-CAM (V2.0 com USB-C ou AI-Thinker com base)

As duas têm a mesma pinagem e o mesmo chip. Na **ESP32-CAM-V2.0** o conversor USB (**CH340**) e os botões **IO0** e **RESET** ficam na própria placa, ao lado do conector USB-C, e não há base separada. Na ESP32-CAM comum eles ficam na base ESP32-CAM-MB (micro USB).

Se o Windows não mostrar uma porta COM nova ao conectar o cabo (Gerenciador de Dispositivos > Portas), instale o driver CH340 do fabricante (WCH). Use um cabo **de dados**: muitos cabos só carregam.

No menu **Ferramentas**:

| Opção | Valor |
|---|---|
| Placa | esp32 > **AI Thinker ESP32-CAM** (a PSRAM já vem ligada) |
| Partition Scheme | Huge APP (3MB No OTA/1MB SPIFFS) |
| Porta | a COM que aparece ao conectar a placa |

Particularidades desta placa:

- O **GPIO 0** é o relógio da câmera, então o botão **IO0** não serve como botão do aparelho. Ele só é usado na gravação. Inicie a captura pelo site e, para apagar o Wi-Fi salvo, digite `esquecer` no Monitor Serial.
- O LED branco ao lado da câmera (GPIO 4) é controlado por `FLASH_BRILHO` em `config.h`. Ele vem apagado.
- Na V2.0 a câmera fica no verso, presa por um cabo flat no conector largo. Na carcaça, cuide para não dobrar esse cabo.
- A lente vem focada para longe. Para enxergar a pele a 1 ou 2 cm, gire a lente devagar no sentido anti-horário até a imagem ficar nítida de perto (às vezes há um ponto de cola que precisa ser quebrado com cuidado).

### ESP32-S3-CAM N16R8

No menu **Ferramentas**:

| Opção | Valor |
|---|---|
| Placa | ESP32S3 Dev Module |
| PSRAM | **OPI PSRAM** (sem isso a câmera não inicia) |
| Flash Size | 16MB |
| Partition Scheme | Huge APP (3MB No OTA/1MB SPIFFS) |
| USB CDC On Boot | Enabled na porta USB nativa, Disabled na porta UART/COM |

Para a XIAO, escolha a placa **XIAO_ESP32S3** e PSRAM **OPI PSRAM**.

## 3. Gravar

Conecte o cabo USB, escolha a porta e clique em **Carregar**. Normalmente a placa entra sozinha no modo de gravação. Se aparecer `Failed to connect to ESP32`, segure **IO0** (nas S3, **BOOT**), aperte e solte **RESET**, solte **IO0** e tente de novo. Depois de gravar, aperte **RESET** uma vez se o programa não começar sozinho.

## 4. Conferir

Abra o **Monitor Serial** em 115200. O esperado:

```
Dermatoscopio 2.2.0
[wifi] Conectado a "MinhaRede", IP 192.168.100.50, sinal -52 dBm
[camera] Sensor detectado, PID 0x0026
[servidor] Tentando 192.168.100.124:8000
[servidor] Conectado a 192.168.100.124:8000
[video] Enviando por UDP
```

No site, ao lado dos quadros por segundo, aparece **(UDP)**. Com sinal bom, o vídeo em 800×600 deve passar de 20 quadros/s.

| Mensagem | Solução |
|---|---|
| `PSRAM nao encontrada` | ESP32-CAM: confira a placa **AI Thinker ESP32-CAM**. S3: ajuste **Ferramentas > PSRAM** |
| `Brownout detector was triggered` (reinicia sem parar) | Falta energia: troque o cabo, use uma porta USB traseira do PC ou uma fonte de 5 V / 2 A |
| Monitor Serial em branco | Confira 115200 e aperte **RESET** |
| `[camera] Falha ao iniciar` | Desligue da energia, encaixe o cabo flat da câmera de novo (trava preta levantada, cabo até o fim, trava abaixada) e confira a placa em `config.h` |
| `[video] O servidor nao recebeu o UDP` | Rode `configurar_firewall.ps1` como Administrador e confira se o servidor está atualizado. O vídeo continua pelo WebSocket, mais lento |
| Vídeo lento mesmo por UDP | Veja o sinal no site: abaixo de -70 dBm, aproxime o aparelho do roteador. Resoluções acima de 800×600 ficam em ~12 quadros/s na câmera OV2640 (`PID 0x0026`) |
| Imagem borrada | Ajuste o foco da lente (veja acima) |
| Imagem de cabeça para baixo ou espelhada | `IMAGEM_INVERTER_VERTICAL` e `IMAGEM_ESPELHAR` em `config.h` |
