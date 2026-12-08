#pragma once
// ============================================================================
//  CONFIGURACAO DO DERMATOSCOPIO  -  normalmente so este arquivo e editado
// ============================================================================

#define FIRMWARE_VERSAO "2.2.0"

// --- Placa ------------------------------------------------------------------
// Deixe UMA linha ativa.
//  - PLACA_ESP32_CAM_AITHINKER: ESP32-CAM com modulo ESP-32S e pinagem AI-Thinker.
//    Serve para a ESP32-CAM-V2.0 (USB-C e botoes IO0/RESET na propria placa)
//    e para a ESP32-CAM comum com a base programadora ESP32-CAM-MB.
//  - PLACA_ESP32S3_CAM: placas "ESP32-S3-CAM" genericas (N16R8), Freenove
//    ESP32-S3-WROOM CAM e ESP32-S3-EYE.
#define PLACA_ESP32_CAM_AITHINKER
// #define PLACA_ESP32S3_CAM
// #define PLACA_XIAO_ESP32S3_SENSE

// --- Imagem -----------------------------------------------------------------
// As fotos da IA sao quadros do proprio video: o que aparece na tela e o que a IA ve.
// Opcoes: FRAMESIZE_VGA (640x480), FRAMESIZE_SVGA (800x600),
//         FRAMESIZE_XGA (1024x768), FRAMESIZE_HD (1280x720),
//         FRAMESIZE_UXGA (1600x1200)
// Na camera OV2640 (a mais comum), 800x600 e o maximo que chega a ~25 quadros/s.
// Acima disso o proprio sensor fica em ~12 quadros/s, mesmo com Wi-Fi sobrando.
#define IMAGEM_RESOLUCAO FRAMESIZE_SVGA
#define IMAGEM_QUALIDADE_JPEG 10  // 4 (melhor, mais pesado) a 63 (pior, mais leve)
#define IMAGEM_INVERTER_VERTICAL false
#define IMAGEM_ESPELHAR false
// Teto de quadros por segundo. O real depende do Wi-Fi e da camera, e aparece no site.
#define VIDEO_FPS_MAXIMO 25
// true: video por UDP (bem mais rapido). Se o servidor nao confirmar que esta
// recebendo, o ESP volta sozinho para o WebSocket. false: sempre WebSocket.
#define VIDEO_POR_UDP true

// --- Wi-Fi: rede criada pelo ESP quando ainda nao conhece a rede da casa ----
#define PORTAL_NOME_REDE "Dermatoscopio-Config"
#define PORTAL_SENHA "dermato123"  // minimo 8 caracteres
#define PORTAL_TEMPO_LIMITE_S 300

// --- Servidor ---------------------------------------------------------------
#define SERVIDOR_PORTA_PADRAO 8000
#define DESCOBERTA_PORTA_UDP 50505  // igual a DERMA_PORTA_DESCOBERTA no servidor

// --- LED de flash (so na ESP32-CAM, GPIO 4: o LED ao lado da camera) ---------
// 0 = apagado, 255 = maximo. O LED e muito forte, esquenta e reflete na pele:
// para testar, comece com 10 a 30. Na carcaca, prefira LEDs proprios.
#define FLASH_BRILHO 0

// --- Botao ------------------------------------------------------------------
// GPIO 0 = botao BOOT da placa. Toque: inicia captura. 5 s: apaga o Wi-Fi salvo.
// Na ESP32-CAM AI-Thinker o GPIO 0 e o relogio da camera, entao o botao fica
// desligado: use "Iniciar captura" no site e, para apagar o Wi-Fi, digite
// "esquecer" no Monitor Serial.
#define BOTAO_PINO 0
#define BOTAO_TEMPO_RESET_MS 5000
