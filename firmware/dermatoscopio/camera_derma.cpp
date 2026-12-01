#include "camera_derma.h"

#include <Arduino.h>
#include <esp_camera.h>
#include <string.h>

#include "config.h"
#include "pinos_camera.h"

bool iniciarCamera() {
  if (!psramFound()) {
    Serial.println("[camera] PSRAM nao encontrada. Na Arduino IDE: Ferramentas > PSRAM > OPI PSRAM.");
    return false;
  }

  camera_config_t c;
  memset(&c, 0, sizeof(c));
  c.pin_pwdn = CAM_PINO_PWDN;
  c.pin_reset = CAM_PINO_RESET;
  c.pin_xclk = CAM_PINO_XCLK;
  c.pin_sccb_sda = CAM_PINO_SDA;
  c.pin_sccb_scl = CAM_PINO_SCL;
  c.pin_d0 = CAM_PINO_D0;
  c.pin_d1 = CAM_PINO_D1;
  c.pin_d2 = CAM_PINO_D2;
  c.pin_d3 = CAM_PINO_D3;
  c.pin_d4 = CAM_PINO_D4;
  c.pin_d5 = CAM_PINO_D5;
  c.pin_d6 = CAM_PINO_D6;
  c.pin_d7 = CAM_PINO_D7;
  c.pin_vsync = CAM_PINO_VSYNC;
  c.pin_href = CAM_PINO_HREF;
  c.pin_pclk = CAM_PINO_PCLK;
  c.xclk_freq_hz = 20000000;
  c.ledc_timer = LEDC_TIMER_0;
  c.ledc_channel = LEDC_CHANNEL_0;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = IMAGEM_RESOLUCAO;
  c.jpeg_quality = IMAGEM_QUALIDADE_JPEG;
  c.fb_count = 2;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;  // sempre o quadro mais novo, sem fila

  esp_err_t erro = esp_camera_init(&c);
  if (erro != ESP_OK) {
    Serial.printf("[camera] Falha ao iniciar: 0x%x. Confira o cabo flat e a placa em config.h.\n",
                  (unsigned)erro);
    return false;
  }

  sensor_t *sensor = esp_camera_sensor_get();
  if (sensor != nullptr) {
    sensor->set_vflip(sensor, IMAGEM_INVERTER_VERTICAL ? 1 : 0);
    sensor->set_hmirror(sensor, IMAGEM_ESPELHAR ? 1 : 0);
    Serial.printf("[camera] Sensor detectado, PID 0x%04x\n", (unsigned)sensor->id.PID);
  }
  return true;
}
