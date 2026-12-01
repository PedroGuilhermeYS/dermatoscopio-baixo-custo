#pragma once
#include "config.h"

#if defined(PLACA_ESP32S3_CAM) && defined(PLACA_XIAO_ESP32S3_SENSE)
#error "Em config.h, deixe apenas UMA placa ativa."
#endif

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
#elif defined(PLACA_XIAO_ESP32S3_SENSE)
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
#else
#error "Em config.h, escolha uma placa."
#endif

#define CAM_PINO_PWDN -1
#define CAM_PINO_RESET -1
