// ============================================================================
//  DERMATOSCOPIO DE BAIXO CUSTO  -  firmware para ESP32-CAM / ESP32-S3-CAM
//
//  1. Conecta no Wi-Fi da casa (portal de configuracao no primeiro uso).
//  2. Acha o servidor local sozinho e abre um WebSocket com ele.
//  3. Envia o video ao vivo o tempo todo, por UDP (ou pelo WebSocket, se o UDP
//     nao passar). E so isso: as fotos que a IA analisa sao quadros desse
//     mesmo video, separados pelo servidor.
//  4. O botao BOOT pede ao servidor que inicie uma captura (nas placas que
//     podem usar o botao; na ESP32-CAM a captura e pelo site).
//  5. No Monitor Serial, o comando "esquecer" apaga o Wi-Fi salvo.
//
//  Ajustes ficam em config.h. O protocolo esta em docs/ARQUITETURA.md.
// ============================================================================
#include <Arduino.h>
#include <WebSocketsClient.h>
#include <WiFi.h>
#include <esp_camera.h>

#include "camera_derma.h"
#include "config.h"
#include "pinos_camera.h"
#include "rede.h"

static WebSocketsClient ws;
static EnderecoServidor servidor;
static bool wsConectado = false;
static bool tentarManual = true;
static uint32_t ultimaBusca = 0;
static uint32_t ultimoVideo = 0;
static uint32_t ultimoStatus = 0;
static uint32_t quadrosDesdeStatus = 0;
static uint32_t semWifiDesde = 0;
static bool videoUdp = false;              // enviando o video por UDP agora
static bool udpConfirmado = false;         // o servidor ja confirmou que recebe
static uint32_t ultimaConfirmacaoUdp = 0;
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

static bool contem(const uint8_t *dados, size_t tamanho, const char *trecho) {
  size_t n = strlen(trecho);
  for (size_t i = 0; i + n <= tamanho; i++) {
    if (memcmp(dados + i, trecho, n) == 0) return true;
  }
  return false;
}

static void usarWebSocketParaVideo(const char *motivo) {
  if (videoUdp) Serial.printf("[video] %s Usando o WebSocket (mais lento).\n", motivo);
  videoUdp = false;
  fecharVideoUdp();
}

static void eventoWebSocket(WStype_t tipo, uint8_t *dados, size_t tamanho) {
  switch (tipo) {
    case WStype_CONNECTED:
      wsConectado = true;
      ultimoStatus = millis();
      quadrosDesdeStatus = 0;
      Serial.printf("[servidor] Conectado a %s:%u\n", servidor.host.c_str(), (unsigned)servidor.porta);
      enviarApresentacao();
      udpConfirmado = false;
      ultimaConfirmacaoUdp = millis();
      videoUdp = VIDEO_POR_UDP && abrirVideoUdp(servidor.host);
      break;
    case WStype_DISCONNECTED:
      if (wsConectado) {
        Serial.println("[servidor] Conexao perdida");
        ultimaBusca = millis();
      }
      wsConectado = false;
      videoUdp = false;
      fecharVideoUdp();
      break;
    case WStype_TEXT:
      // A unica mensagem do servidor: "estou recebendo o video por UDP".
      if (contem(dados, tamanho, "\"video_udp\"")) {
        ultimaConfirmacaoUdp = millis();
        if (videoUdp && !udpConfirmado) Serial.println("[video] Enviando por UDP");
        udpConfirmado = true;
      }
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
  if (!wsConectado && agora - ultimaBusca > 10000) procurarServidor();
}

// ---------------------------------------------------------------------------
//  Video
// ---------------------------------------------------------------------------
static void transmitirVideo(uint32_t agora) {
  ultimoVideo = agora;
  // Sem confirmacao do servidor (firmware novo com servidor antigo, firewall
  // bloqueando UDP...), volta para o WebSocket ate a proxima conexao.
  if (videoUdp && millis() - ultimaConfirmacaoUdp > 3000) {
    usarWebSocketParaVideo(udpConfirmado ? "O servidor parou de receber o UDP." : "O servidor nao recebeu o UDP.");
  }
  camera_fb_t *fb = esp_camera_fb_get();
  if (fb == nullptr) return;
  bool enviado = videoUdp ? enviarQuadroUdp(fb->buf, fb->len) : ws.sendBIN(fb->buf, fb->len);
  if (enviado) quadrosDesdeStatus++;
  esp_camera_fb_return(fb);
}

// ---------------------------------------------------------------------------
//  Botao: toque curto pede captura; segurar apaga o Wi-Fi salvo
// ---------------------------------------------------------------------------
#if PLACA_TEM_BOTAO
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
#endif

// ---------------------------------------------------------------------------
//  Comandos digitados no Monitor Serial (115200, com "Nova linha")
// ---------------------------------------------------------------------------
static void tratarSerial() {
  static char linha[24];
  static uint8_t n = 0;
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c != '\r' && c != '\n') {
      if (n < sizeof(linha) - 1) linha[n++] = c;
      continue;
    }
    linha[n] = '\0';
    if (n > 0) {
      if (strcmp(linha, "esquecer") == 0) {
        esquecerRede();
      } else if (strcmp(linha, "ip") == 0) {
        Serial.printf("[wifi] IP %s, sinal %d dBm, servidor %s\n", WiFi.localIP().toString().c_str(),
                      (int)WiFi.RSSI(), wsConectado ? "conectado" : "desconectado");
      } else {
        Serial.println("[serial] Comandos: ip (mostra a conexao), esquecer (apaga o Wi-Fi salvo)");
      }
    }
    n = 0;
  }
}

// ---------------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.printf("\nDermatoscopio %s\n", FIRMWARE_VERSAO);
#if PLACA_TEM_BOTAO
  pinMode(BOTAO_PINO, INPUT_PULLUP);
#endif

  uint64_t mac = ESP.getEfuseMac();
  snprintf(idDispositivo, sizeof(idDispositivo), "derma-%06x", (unsigned)((mac >> 24) & 0xFFFFFF));

  conectarWifi();

  if (!iniciarCamera()) {
    Serial.println("[erro] Nao foi possivel iniciar a camera. Nova tentativa em 10 s.");
    delay(10000);
    ESP.restart();
  }
  iniciarFlash();

  ws.onEvent(eventoWebSocket);
  ws.setReconnectInterval(2000);
  ws.enableHeartbeat(15000, 4000, 2);
  procurarServidor();
}

void loop() {
  if (servidor.valido()) ws.loop();

  uint32_t agora = millis();
  cuidarDaConexao(agora);
  tratarSerial();
#if PLACA_TEM_BOTAO
  tratarBotao(agora);
#endif

  agora = millis();
  if (wsConectado && agora - ultimoVideo >= 1000 / VIDEO_FPS_MAXIMO) transmitirVideo(agora);
  if (wsConectado && agora - ultimoStatus >= 5000) enviarStatus(agora);
  delay(1);
}
