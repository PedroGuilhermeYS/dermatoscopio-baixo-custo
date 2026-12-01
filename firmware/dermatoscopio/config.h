#pragma once
// ============================================================================
//  CONFIGURACAO DO DERMATOSCOPIO  -  normalmente so este arquivo e editado
// ============================================================================

#define FIRMWARE_VERSAO "1.0.0"

// --- Placa ------------------------------------------------------------------
// Deixe UMA linha ativa. Na duvida, use a primeira: e a pinagem das placas
// "ESP32-S3-CAM" genericas (N16R8), Freenove ESP32-S3-WROOM CAM e ESP32-S3-EYE.
#define PLACA_ESP32S3_CAM
// #define PLACA_XIAO_ESP32S3_SENSE

// --- Imagem -----------------------------------------------------------------
// Video e fotos usam a mesma resolucao: o que aparece na tela e o que a IA ve.
// Opcoes: FRAMESIZE_VGA (640x480), FRAMESIZE_SVGA (800x600),
//         FRAMESIZE_XGA (1024x768), FRAMESIZE_UXGA (1600x1200, video lento)
#define IMAGEM_RESOLUCAO FRAMESIZE_SVGA
#define IMAGEM_QUALIDADE_JPEG 10  // 4 (melhor, mais pesado) a 63 (pior, mais leve)
#define IMAGEM_INVERTER_VERTICAL false
#define IMAGEM_ESPELHAR false
#define VIDEO_FPS_MAXIMO 12

// --- Wi-Fi: rede criada pelo ESP quando ainda nao conhece a rede da casa ----
#define PORTAL_NOME_REDE "Dermatoscopio-Config"
#define PORTAL_SENHA "dermato123"  // minimo 8 caracteres
#define PORTAL_TEMPO_LIMITE_S 300

// --- Servidor ---------------------------------------------------------------
#define SERVIDOR_PORTA_PADRAO 8000
#define DESCOBERTA_PORTA_UDP 50505  // igual a DERMA_PORTA_DESCOBERTA no servidor

// --- Botao ------------------------------------------------------------------
// GPIO 0 = botao BOOT da placa. Toque: inicia captura. 5 s: apaga o Wi-Fi salvo.
#define BOTAO_PINO 0
#define BOTAO_TEMPO_RESET_MS 5000
