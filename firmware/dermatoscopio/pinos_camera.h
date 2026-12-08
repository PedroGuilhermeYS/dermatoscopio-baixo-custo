#pragma once
// Pinos e particularidades de cada placa. A placa e escolhida em config.h.
#include <sdkconfig.h>

#include "config.h"

#if (defined(PLACA_ESP32_CAM_AITHINKER) + defined(PLACA_ESP32S3_CAM) + defined(PLACA_XIAO_ESP32S3_SENSE)) > 1
#error "Em config.h, deixe apenas UMA placa ativa."
#endif

// ---------------------------------------------------------------------------
#if defined(PLACA_ESP32_CAM_AITHINKER)
// ESP32-CAM com pinagem "AI-Thinker" (ESP32 comum, modulo ESP-32S).
// Inclui a ESP32-CAM-V2.0 com USB-C embutido e a ESP32-CAM com base ESP32-CAM-MB.
#if !defined(CONFIG_IDF_TARGET_ESP32)
#error "PLACA_ESP32_CAM_AITHINKER: escolha Ferramentas > Placa > esp32 > AI Thinker ESP32-CAM."
#endif
#define CAM_PINO_PWDN 32
#define CAM_PINO_RESET -1
#define CAM_PINO_XCLK 0
#define CAM_PINO_SDA 26
#define CAM_PINO_SCL 27
#define CAM_PINO_D0 5
#define CAM_PINO_D1 18
#define CAM_PINO_D2 19
#define CAM_PINO_D3 21
#define CAM_PINO_D4 36
#define CAM_PINO_D5 39
#define CAM_PINO_D6 34
#define CAM_PINO_D7 35
#define CAM_PINO_VSYNC 25
#define CAM_PINO_HREF 23
#define CAM_PINO_PCLK 22
// LED branco de flash da placa.
#define FLASH_PINO 4
// O GPIO 0 (botao IO0) e o relogio da camera: nao serve de botao aqui.
#define PLACA_TEM_BOTAO 0
#define PLACA_DICA_PSRAM "Ferramentas > Placa > AI Thinker ESP32-CAM"

// ---------------------------------------------------------------------------
#elif defined(PLACA_ESP32S3_CAM) || defined(PLACA_XIAO_ESP32S3_SENSE)
#if !defined(CONFIG_IDF_TARGET_ESP32S3)
#error "Esta placa e um ESP32-S3: escolha a placa ESP32-S3 certa em Ferramentas > Placa."
#endif
#define CAM_PINO_PWDN -1
#define CAM_PINO_RESET -1
#define PLACA_TEM_BOTAO 1
#define PLACA_DICA_PSRAM "Ferramentas > PSRAM > OPI PSRAM"

#if defined(PLACA_ESP32S3_CAM)
#define CAM_PINO_XCLK 15
#define CAM_PINO_SDA 4
#define CAM_PINO_SCL 5
#define CAM_PINO_D0 11
#define CAM_PINO_D1 9
#define CAM_PINO_D2 8
#define CAM_PINO_D3 10
#define CAM_PINO_D4 12
#define CAM_PINO_D5 18
#define CAM_PINO_D6 17
#define CAM_PINO_D7 16
#define CAM_PINO_VSYNC 6
#define CAM_PINO_HREF 7
#define CAM_PINO_PCLK 13
#else  // PLACA_XIAO_ESP32S3_SENSE
#define CAM_PINO_XCLK 10
#define CAM_PINO_SDA 40
#define CAM_PINO_SCL 39
#define CAM_PINO_D0 15
#define CAM_PINO_D1 17
#define CAM_PINO_D2 18
#define CAM_PINO_D3 16
#define CAM_PINO_D4 14
#define CAM_PINO_D5 12
#define CAM_PINO_D6 11
#define CAM_PINO_D7 48
#define CAM_PINO_VSYNC 38
#define CAM_PINO_HREF 47
#define CAM_PINO_PCLK 13
#endif

// ---------------------------------------------------------------------------
#else
#error "Em config.h, escolha uma placa."
#endif
