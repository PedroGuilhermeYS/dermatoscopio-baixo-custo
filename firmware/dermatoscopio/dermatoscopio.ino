// ============================================================================
//  DERMATOSCOPIO DE BAIXO CUSTO  -  firmware para ESP32-S3-CAM
//
//  1. Conecta no Wi-Fi da casa (portal de configuracao no primeiro uso).
//  2. Acha o servidor local sozinho e abre um WebSocket com ele.
//  3. Envia o video ao vivo o tempo todo.
//  4. Quando o servidor (ou o botao) pede, tira 1 foto a cada 2 s por 10 s
//     (5 fotos) e envia cada uma por HTTP, sem interromper o video.
//
//  Ajustes ficam em config.h. O protocolo esta em docs/ARQUITETURA.md.
// ============================================================================
#include <Arduino.h>
#include <WebSocketsClient.h>
#include <WiFi.h>
#include <esp_camera.h>

#include "camera_derma.h"
#include "config.h"
#include "envio.h"
#include "rede.h"

struct Captura {
  bool ativa = false;
  char sessao[33] = "";
  uint8_t total = 0;
  uint8_t proximo = 0;  // indice da proxima foto, comecando em 1
  uint32_t intervaloMs = 0;
  uint32_t inicio = 0;
  uint32_t proximaEm = 0;
};

static WebSocketsClient ws;
static EnderecoServidor servidor;
static Captura captura;
static bool wsConectado = false;
static bool tentarManual = true;
static uint32_t ultimaBusca = 0;
static uint32_t ultimoVideo = 0;
static uint32_t ultimoStatus = 0;
static uint32_t quadrosDesdeStatus = 0;
static uint32_t semWifiDesde = 0;
static char idDispositivo[24] = "";

// ---------------------------------------------------------------------------
//  Mensagens para o servidor
// ---------------------------------------------------------------------------
static void enviarApresentacao() {
  char texto[160];
  snprintf(texto, sizeof(texto), "{\"tipo\":\"ola\",\"id\":\"%s\",\"firmware\":\"%s\",\"ip\":\"%s\"}",
           idDispositivo, FIRMWARE_VERSAO, WiFi.localIP().toString().c_str());
  ws.sendTXT(texto);
}

static void enviarStatus(uint32_t agora) {
  float fps = quadrosDesdeStatus * 1000.0f / (float)(agora - ultimoStatus);
  char texto[128];
  snprintf(texto, sizeof(texto), "{\"tipo\":\"status\",\"rssi\":%d,\"fps\":%.1f,\"memoria\":%u}",
           (int)WiFi.RSSI(), fps, (unsigned)ESP.getFreeHeap());
  ws.sendTXT(texto);
  quadrosDesdeStatus = 0;
  ultimoStatus = agora;
}

static void avisarFalha(const char *motivo) {
  Serial.printf("[captura] Falhou: %s\n", motivo);
  if (wsConectado) {
    char texto[160];
    snprintf(texto, sizeof(texto), "{\"tipo\":\"captura_falhou\",\"sessao\":\"%s\",\"motivo\":\"%s\"}",
             captura.sessao, motivo);
    ws.sendTXT(texto);
  }
  captura.ativa = false;
}

// ---------------------------------------------------------------------------
//  Comandos vindos do servidor:  CAPTURAR <sessao> <total> <intervalo_ms>
// ---------------------------------------------------------------------------
static bool sessaoValida(const char *s) {
  size_t n = strlen(s);
  if (n == 0 || n > 32) return false;
  for (size_t i = 0; i < n; i++) {
    char c = s[i];
    if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') || c == '-')) return false;
  }
  return true;
}

static void tratarComando(const uint8_t *dados, size_t tamanho) {
  char texto[96];
  if (tamanho >= sizeof(texto)) return;
  memcpy(texto, dados, tamanho);
  texto[tamanho] = '\0';

  char sessao[33];
  unsigned total = 0;
  unsigned intervalo = 0;
  if (sscanf(texto, "CAPTURAR %32s %u %u", sessao, &total, &intervalo) == 3) {
    if (!sessaoValida(sessao) || total < 1 || total > 20 || intervalo < 500 || intervalo > 60000) return;
    strlcpy(captura.sessao, sessao, sizeof(captura.sessao));
    captura.total = (uint8_t)total;
    captura.proximo = 1;
    captura.intervaloMs = intervalo;
    captura.inicio = millis();
    captura.proximaEm = captura.inicio + intervalo;
    captura.ativa = true;
    Serial.printf("[captura] Sessao %s: %u fotos, uma a cada %u ms\n", sessao, total, intervalo);
  }
}

static void eventoWebSocket(WStype_t tipo, uint8_t *dados, size_t tamanho) {
  switch (tipo) {
    case WStype_CONNECTED:
      wsConectado = true;
      ultimoStatus = millis();
      quadrosDesdeStatus = 0;
      Serial.printf("[servidor] Conectado a %s:%u\n", servidor.host.c_str(), (unsigned)servidor.porta);
      enviarApresentacao();
      break;
    case WStype_DISCONNECTED:
      if (wsConectado) {
        Serial.println("[servidor] Conexao perdida");
        ultimaBusca = millis();
      }
      wsConectado = false;
      break;
    case WStype_TEXT:
      tratarComando(dados, tamanho);
      break;
    default:
      break;
  }
}

// ---------------------------------------------------------------------------
//  Conexao com o servidor
// ---------------------------------------------------------------------------
static void procurarServidor() {
  EnderecoServidor achado;
  if (tentarManual) achado = servidorManual();
  if (!achado.valido()) achado = descobrirServidor();
  // Na proxima vez alterna: se o endereco manual falhar, tenta a busca automatica.
  tentarManual = !tentarManual;
  ultimaBusca = millis();

  if (!achado.valido()) {
    Serial.println("[servidor] Nao encontrado. O servidor esta ligado e na mesma rede?");
    return;
  }
  // Mesmo endereco: a biblioteca ja reconecta sozinha, e cada begin() repetido
  // deixaria um cliente TCP preso na memoria.
  if (achado.host == servidor.host && achado.porta == servidor.porta) return;

  servidor = achado;
  Serial.printf("[servidor] Tentando %s:%u\n", servidor.host.c_str(), (unsigned)servidor.porta);
  ws.disconnect();
  ws.begin(servidor.host.c_str(), servidor.porta, "/ws/dispositivo", "");
}

static void cuidarDaConexao(uint32_t agora) {
  if (WiFi.status() != WL_CONNECTED) {
    if (semWifiDesde == 0) semWifiDesde = agora;
    if (agora - semWifiDesde > 60000) {
      Serial.println("[wifi] Sem rede ha 60 s. Reiniciando.");
      ESP.restart();
    }
    return;
  }
  semWifiDesde = 0;
  if (!wsConectado && !captura.ativa && agora - ultimaBusca > 10000) procurarServidor();
}

// ---------------------------------------------------------------------------
//  Video e fotos
// ---------------------------------------------------------------------------
static void enviarQuadroDeVideo(camera_fb_t *fb) {
  if (!wsConectado) return;
  if (ws.sendBIN(fb->buf, fb->len)) quadrosDesdeStatus++;
}

static void transmitirVideo(uint32_t agora) {
  ultimoVideo = agora;
  camera_fb_t *fb = esp_camera_fb_get();
  if (fb == nullptr) return;
  enviarQuadroDeVideo(fb);
  esp_camera_fb_return(fb);
}

static void tirarFoto(uint32_t agora) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (fb == nullptr) {
    avisarFalha("camera nao respondeu");
    return;
  }
  bool ok = enfileirarFoto(servidor.host.c_str(), servidor.porta, captura.sessao, captura.proximo,
                           agora - captura.inicio, fb->buf, fb->len);
  if (ok) enviarQuadroDeVideo(fb);
  esp_camera_fb_return(fb);
  ultimoVideo = agora;

  if (!ok) {
    avisarFalha("memoria insuficiente");
    return;
  }
  if (captura.proximo >= captura.total) {
    captura.ativa = false;
    return;
  }
  captura.proximo++;
  captura.proximaEm += captura.intervaloMs;
  // Se a rede travou e o horario ja passou, mantem o intervalo a partir de agora.
  if ((int32_t)(captura.proximaEm - agora) <= 0) captura.proximaEm = agora + captura.intervaloMs;
}

// ---------------------------------------------------------------------------
//  Botao: toque curto pede captura; segurar apaga o Wi-Fi salvo
// ---------------------------------------------------------------------------
static void tratarBotao(uint32_t agora) {
  static uint32_t pressionadoDesde = 0;
  bool pressionado = digitalRead(BOTAO_PINO) == LOW;

  if (pressionado) {
    if (pressionadoDesde == 0) pressionadoDesde = agora;
    if (agora - pressionadoDesde >= BOTAO_TEMPO_RESET_MS) esquecerRede();
    return;
  }
  if (pressionadoDesde != 0) {
    uint32_t duracao = agora - pressionadoDesde;
    pressionadoDesde = 0;
    if (duracao > 50 && duracao < 1500 && wsConectado) ws.sendTXT("{\"tipo\":\"botao\"}");
  }
}

// ---------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.printf("\nDermatoscopio %s\n", FIRMWARE_VERSAO);
  pinMode(BOTAO_PINO, INPUT_PULLUP);

  uint64_t mac = ESP.getEfuseMac();
  snprintf(idDispositivo, sizeof(idDispositivo), "derma-%06x", (unsigned)((mac >> 24) & 0xFFFFFF));

  conectarWifi();

  if (!iniciarCamera() || !iniciarEnvio()) {
    Serial.println("[erro] Nao foi possivel iniciar. Nova tentativa em 10 s.");
    delay(10000);
    ESP.restart();
  }

  ws.onEvent(eventoWebSocket);
  ws.setReconnectInterval(2000);
  ws.enableHeartbeat(15000, 4000, 2);
  procurarServidor();
}

void loop() {
  if (servidor.valido()) ws.loop();

  uint32_t agora = millis();
  cuidarDaConexao(agora);
  tratarBotao(agora);

  agora = millis();
  if (captura.ativa && (int32_t)(agora - captura.proximaEm) >= 0) {
    tirarFoto(agora);
  } else if (wsConectado && agora - ultimoVideo >= 1000 / VIDEO_FPS_MAXIMO) {
    transmitirVideo(agora);
  }

  if (wsConectado && agora - ultimoStatus >= 5000) enviarStatus(agora);
  delay(1);
}
