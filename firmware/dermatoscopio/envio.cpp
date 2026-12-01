#include "envio.h"

#include <HTTPClient.h>
#include <WiFi.h>

static const int FILA_TAMANHO = 8;
static const int TENTATIVAS = 3;

struct Foto {
  char url[160];
  uint32_t decorridoMs;
  uint8_t indice;
  size_t tamanho;
  uint8_t *dados;
};

static QueueHandle_t fila = nullptr;

static bool enviarUmaVez(const Foto &foto, bool &definitivo) {
  definitivo = false;
  HTTPClient http;
  http.setConnectTimeout(4000);
  http.setTimeout(8000);
  http.setReuse(false);
  if (!http.begin(String(foto.url))) return false;
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Decorrido-Ms", String(foto.decorridoMs));
  int codigo = http.POST(foto.dados, foto.tamanho);
  http.end();

  if (codigo >= 200 && codigo < 300) return true;
  // 4xx: o servidor recusou (sessao encerrada, por exemplo); repetir nao adianta.
  definitivo = (codigo >= 400 && codigo < 500);
  Serial.printf("[envio] Foto %u falhou (codigo %d)\n", (unsigned)foto.indice, codigo);
  return false;
}

static void tarefaEnvio(void *) {
  Foto *foto = nullptr;
  for (;;) {
    if (xQueueReceive(fila, &foto, portMAX_DELAY) != pdTRUE) continue;
    for (int t = 0; t < TENTATIVAS; t++) {
      bool definitivo = false;
      if (enviarUmaVez(*foto, definitivo)) {
        Serial.printf("[envio] Foto %u enviada (%u bytes)\n", (unsigned)foto->indice,
                      (unsigned)foto->tamanho);
        break;
      }
      if (definitivo) break;
      vTaskDelay(pdMS_TO_TICKS(400));
    }
    free(foto->dados);
    free(foto);
  }
}

bool iniciarEnvio() {
  fila = xQueueCreate(FILA_TAMANHO, sizeof(Foto *));
  if (fila == nullptr) return false;
  return xTaskCreatePinnedToCore(tarefaEnvio, "envio", 8192, nullptr, 1, nullptr, 0) == pdPASS;
}

bool enfileirarFoto(const char *host, uint16_t porta, const char *sessao, uint8_t indice,
                    uint32_t decorridoMs, const uint8_t *jpeg, size_t tamanho) {
  Foto *foto = (Foto *)calloc(1, sizeof(Foto));
  if (foto == nullptr) return false;
  foto->dados = (uint8_t *)ps_malloc(tamanho);
  if (foto->dados == nullptr) {
    free(foto);
    return false;
  }
  memcpy(foto->dados, jpeg, tamanho);
  foto->tamanho = tamanho;
  foto->indice = indice;
  foto->decorridoMs = decorridoMs;
  snprintf(foto->url, sizeof(foto->url), "http://%s:%u/api/sessoes/%s/quadros/%u", host,
           (unsigned)porta, sessao, (unsigned)indice);

  if (xQueueSend(fila, &foto, 0) != pdTRUE) {
    free(foto->dados);
    free(foto);
    return false;
  }
  return true;
}
