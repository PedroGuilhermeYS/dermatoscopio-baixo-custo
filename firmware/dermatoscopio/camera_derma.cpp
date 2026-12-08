#include "camera_derma.h"

#include <Arduino.h>
#include <Wire.h>
#include <esp_camera.h>
#include <string.h>

#include "config.h"
#include "pinos_camera.h"

// ---------------------------------------------------------------------------
//  Diagnostico: quando a camera nao inicia, pergunta a identificacao do sensor
//  em cada endereco usado pelos sensores dessas placas.
// ---------------------------------------------------------------------------
static int lerRegistro8(uint8_t endereco, uint8_t registro) {
  Wire.beginTransmission(endereco);
  Wire.write(registro);
  if (Wire.endTransmission(true) != 0) return -1;  // -1 = sensor nao respondeu
  if (Wire.requestFrom(endereco, (uint8_t)1) != 1) return -1;
  return Wire.read();
}

static int lerRegistro16(uint8_t endereco, uint16_t registro) {
  Wire.beginTransmission(endereco);
  Wire.write((uint8_t)(registro >> 8));
  Wire.write((uint8_t)(registro & 0xFF));
  if (Wire.endTransmission(true) != 0) return -1;
  if (Wire.requestFrom(endereco, (uint8_t)1) != 1) return -1;
  return Wire.read();
}

static void diagnosticarSensor() {
  Serial.println("[diagnostico] Lendo a identificacao do sensor...");
#if CAM_PINO_PWDN >= 0
  pinMode(CAM_PINO_PWDN, OUTPUT);
  digitalWrite(CAM_PINO_PWDN, LOW);  // LOW = sensor ligado
  delay(20);
#endif
  // Em repouso as duas linhas ficam em nivel alto. Uma presa em baixo indica
  // curto ou cabo flat torto/invertido.
  pinMode(CAM_PINO_SDA, INPUT_PULLUP);
  pinMode(CAM_PINO_SCL, INPUT_PULLUP);
  delay(5);
  int sda = digitalRead(CAM_PINO_SDA);
  int scl = digitalRead(CAM_PINO_SCL);
  Serial.printf("[diagnostico] Linha SDA: %s | linha SCL: %s\n", sda ? "ok" : "PRESA EM BAIXO",
                scl ? "ok" : "PRESA EM BAIXO");

  // Sem o relogio (XCLK) o sensor nao responde.
  bool relogio = ledcAttach(CAM_PINO_XCLK, 20000000, 1);
  if (relogio) {
    ledcWrite(CAM_PINO_XCLK, 1);
  } else {
    Serial.println("[diagnostico] Nao foi possivel gerar o relogio da camera.");
  }
  delay(50);

  Wire.begin(CAM_PINO_SDA, CAM_PINO_SCL, 100000);
  Wire.setTimeOut(50);
  // 0x30 OV2640 | 0x3C OV3660/OV5640/GC2145 | 0x21 OV7725/GC032A/GC0308
  // 0x6E BF3005 | 0x68 SC030 | 0x2A NT99141 | 0x24 HM1055 | 0x1F MEGA_CCM
  const uint8_t enderecos[] = {0x30, 0x3C, 0x21, 0x6E, 0x68, 0x2A, 0x24, 0x1F};
  int achados = 0;
  for (uint8_t a : enderecos) {
    Wire.beginTransmission(a);  // OV2640: seleciona o banco de registradores do sensor
    Wire.write((uint8_t)0xFF);
    Wire.write((uint8_t)0x01);
    if (Wire.endTransmission(true) != 0) continue;
    achados++;
    for (int vez = 1; vez <= 2; vez++) {
      int r0a = lerRegistro8(a, 0x0A);
      int r0b = lerRegistro8(a, 0x0B);
      int rf0 = lerRegistro8(a, 0xF0);
      int rf1 = lerRegistro8(a, 0xF1);
      int r300a = lerRegistro16(a, 0x300A);
      int r300b = lerRegistro16(a, 0x300B);
      Serial.printf("[diagnostico] Endereco 0x%02X, leitura %d | 0A=%02X 0B=%02X F0=%02X F1=%02X | 300A=%02X 300B=%02X\n",
                    a, vez, r0a & 0xFF, r0b & 0xFF, rf0 & 0xFF, rf1 & 0xFF, r300a & 0xFF, r300b & 0xFF);
    }
  }
  if (achados == 0) {
    Serial.println("[diagnostico] Nenhum sensor respondeu: cabo flat solto ou camera danificada.");
  } else {
    Serial.println("[diagnostico] Esperado: OV2640 em 0x30 com 0A=26 0B=41/42; OV3660 em 0x3C com "
                   "300A=36 300B=60; OV5640 em 0x3C com 300A=56 300B=40; GC2145 em 0x3C com F0=21 F1=45.");
  }
  Wire.end();
  if (relogio) ledcDetach(CAM_PINO_XCLK);
}

// ---------------------------------------------------------------------------
bool iniciarCamera() {
  if (!psramFound()) {
    Serial.println("[camera] PSRAM nao encontrada. Na Arduino IDE: " PLACA_DICA_PSRAM ".");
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
  c.xclk_freq_hz = 20000000;  // se falhar, tenta 10 MHz (alguns sensores clones exigem)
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
    Serial.printf("[camera] Falha a 20 MHz (0x%x). Tentando 10 MHz...\n", (unsigned)erro);
    delay(200);
    c.xclk_freq_hz = 10000000;
    erro = esp_camera_init(&c);
  }
  if (erro != ESP_OK) {
    Serial.printf("[camera] Falha ao iniciar: 0x%x. Confira o cabo flat e a placa em config.h.\n",
                  (unsigned)erro);
    diagnosticarSensor();
    return false;
  }

  sensor_t *sensor = esp_camera_sensor_get();
  if (sensor != nullptr) {
    sensor->set_vflip(sensor, IMAGEM_INVERTER_VERTICAL ? 1 : 0);
    sensor->set_hmirror(sensor, IMAGEM_ESPELHAR ? 1 : 0);
    Serial.printf("[camera] Sensor detectado, PID 0x%04x, relogio %d MHz\n", (unsigned)sensor->id.PID,
                  (int)(c.xclk_freq_hz / 1000000));
  }
  return true;
}

void iniciarFlash() {
#ifdef FLASH_PINO
  if (FLASH_BRILHO <= 0) {
    // Pino solto deixa o LED acendendo fraquinho.
    pinMode(FLASH_PINO, OUTPUT);
    digitalWrite(FLASH_PINO, LOW);
    return;
  }
  // Canal 15 (timer 3): longe do canal 0 / timer 0, que geram o relogio da camera.
  // 50 kHz e rapido o bastante para nao criar listras na imagem.
  if (!ledcAttachChannel(FLASH_PINO, 50000, 8, 15)) {
    Serial.println("[flash] Nao foi possivel controlar o LED de flash.");
    return;
  }
  ledcWrite(FLASH_PINO, FLASH_BRILHO > 255 ? 255 : FLASH_BRILHO);
  Serial.printf("[flash] LED aceso, brilho %d de 255\n", FLASH_BRILHO);
#endif
}
