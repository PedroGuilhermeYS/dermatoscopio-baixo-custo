#include "rede.h"

#include <Preferences.h>
#include <WiFi.h>
#include <WiFiManager.h>
#include <WiFiUdp.h>
#include <errno.h>
#include <unistd.h>
#include <esp_random.h>
#include <lwip/sockets.h>
#include <vector>

#include "config.h"

static const char *NVS_ESPACO = "derma";
static const char *NVS_SERVIDOR = "servidor";
static const char *PERGUNTA = "DERMATOSCOPIO?";
static const char *RESPOSTA = "DERMATOSCOPIO-SERVIDOR ";

static String lerServidorSalvo() {
  Preferences nvs;
  nvs.begin(NVS_ESPACO, false);
  String valor = nvs.getString(NVS_SERVIDOR, "");
  nvs.end();
  return valor;
}

static void salvarServidor(const String &valor) {
  Preferences nvs;
  nvs.begin(NVS_ESPACO, false);
  nvs.putString(NVS_SERVIDOR, valor);
  nvs.end();
}

void conectarWifi() {
  WiFi.mode(WIFI_STA);

  String salvo = lerServidorSalvo();
  WiFiManagerParameter campoServidor(
      "servidor", "Servidor (opcional, ex: 192.168.0.10:8000). Vazio = achar sozinho",
      salvo.c_str(), 63);

  WiFiManager wm;
  wm.setTitle("Dermatoscopio");
  std::vector<const char *> menu = {"wifi", "exit"};
  wm.setMenu(menu);
  wm.setShowInfoUpdate(false);
  wm.setHostname("dermatoscopio");
  wm.setConnectTimeout(20);
  wm.setConnectRetries(3);
  wm.setConfigPortalTimeout(PORTAL_TEMPO_LIMITE_S);
  wm.addParameter(&campoServidor);
  wm.setAPCallback([](WiFiManager *) {
    Serial.printf("[wifi] Portal aberto. Conecte o celular na rede \"%s\" (senha \"%s\") e abra http://192.168.4.1\n",
                  PORTAL_NOME_REDE, PORTAL_SENHA);
  });

  if (!wm.autoConnect(PORTAL_NOME_REDE, PORTAL_SENHA)) {
    Serial.println("[wifi] Sem conexao. Reiniciando para tentar de novo.");
    delay(500);
    ESP.restart();
  }

  String digitado = campoServidor.getValue();
  digitado.trim();
  if (digitado != salvo) salvarServidor(digitado);

  WiFi.setSleep(false);  // sem economia de energia: video mais fluido
  WiFi.setAutoReconnect(true);
  Serial.printf("[wifi] Conectado a \"%s\", IP %s, sinal %d dBm\n", WiFi.SSID().c_str(),
                WiFi.localIP().toString().c_str(), (int)WiFi.RSSI());
}

void esquecerRede() {
  Serial.println("[wifi] Apagando rede salva e reiniciando no modo de configuracao.");
  salvarServidor("");
  WiFiManager wm;
  wm.resetSettings();
  delay(500);
  ESP.restart();
}

EnderecoServidor servidorManual() {
  EnderecoServidor e;
  String texto = lerServidorSalvo();
  texto.replace("http://", "");
  int barra = texto.indexOf('/');
  if (barra >= 0) texto = texto.substring(0, barra);
  texto.trim();
  if (texto.length() == 0) return e;

  int doisPontos = texto.indexOf(':');
  if (doisPontos < 0) {
    e.host = texto;
    e.porta = SERVIDOR_PORTA_PADRAO;
  } else {
    e.host = texto.substring(0, doisPontos);
    long porta = texto.substring(doisPontos + 1).toInt();
    e.porta = (porta > 0 && porta < 65536) ? (uint16_t)porta : SERVIDOR_PORTA_PADRAO;
  }
  return e;
}

EnderecoServidor descobrirServidor() {
  EnderecoServidor e;
  WiFiUDP udp;
  if (!udp.begin(DESCOBERTA_PORTA_UDP + 1)) return e;

  const IPAddress destinos[] = {WiFi.broadcastIP(), IPAddress(255, 255, 255, 255)};
  for (int tentativa = 0; tentativa < 3 && !e.valido(); tentativa++) {
    for (const IPAddress &destino : destinos) {
      if (udp.beginPacket(destino, DESCOBERTA_PORTA_UDP)) {
        udp.write((const uint8_t *)PERGUNTA, strlen(PERGUNTA));
        udp.endPacket();
      }
    }

    uint32_t inicio = millis();
    while (millis() - inicio < 600 && !e.valido()) {
      if (udp.parsePacket() > 0) {
        char texto[48];
        int n = udp.read((uint8_t *)texto, sizeof(texto) - 1);
        if (n > 0) {
          texto[n] = '\0';
          if (strncmp(texto, RESPOSTA, strlen(RESPOSTA)) == 0) {
            long porta = atol(texto + strlen(RESPOSTA));
            if (porta > 0 && porta < 65536) {
              e.host = udp.remoteIP().toString();
              e.porta = (uint16_t)porta;
            }
          }
        }
      }
      delay(10);
    }
  }
  udp.stop();
  return e;
}

// ---------------------------------------------------------------------------
//  Video por UDP
// ---------------------------------------------------------------------------
static const size_t VIDEO_CABECALHO = 12;
static const size_t VIDEO_PEDACO = 1400;  // cabe em um pacote Wi-Fi sem fragmentar
static int videoSocket = -1;
static struct sockaddr_in videoDestino;
static uint32_t videoQuadro = 0;

bool abrirVideoUdp(const String &host) {
  fecharVideoUdp();
  IPAddress ip;
  if (!ip.fromString(host) && WiFi.hostByName(host.c_str(), ip) != 1) return false;

  videoSocket = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
  if (videoSocket < 0) return false;
  memset(&videoDestino, 0, sizeof(videoDestino));
  videoDestino.sin_family = AF_INET;
  videoDestino.sin_port = htons(DESCOBERTA_PORTA_UDP);
  videoDestino.sin_addr.s_addr = (uint32_t)ip;
  videoQuadro = esp_random();  // o servidor nao confunde com quadros de antes de reiniciar
  return true;
}

void fecharVideoUdp() {
  if (videoSocket >= 0) close(videoSocket);
  videoSocket = -1;
}

bool enviarQuadroUdp(const uint8_t *dados, size_t tamanho) {
  if (videoSocket < 0 || tamanho == 0) return false;
  size_t total = (tamanho + VIDEO_PEDACO - 1) / VIDEO_PEDACO;
  if (total > 0xFFFF) return false;

  static uint8_t pacote[VIDEO_CABECALHO + VIDEO_PEDACO];
  uint32_t quadro = ++videoQuadro;
  // Cabecalho em ordem de rede: "DV", versao 1, reservado, quadro, pedaco, total.
  pacote[0] = 'D';
  pacote[1] = 'V';
  pacote[2] = 1;
  pacote[3] = 0;
  pacote[4] = quadro >> 24;
  pacote[5] = quadro >> 16;
  pacote[6] = quadro >> 8;
  pacote[7] = quadro;
  pacote[10] = total >> 8;
  pacote[11] = total;

  for (size_t i = 0; i < total; i++) {
    size_t inicio = i * VIDEO_PEDACO;
    size_t n = tamanho - inicio < VIDEO_PEDACO ? tamanho - inicio : VIDEO_PEDACO;
    pacote[8] = i >> 8;
    pacote[9] = i;
    memcpy(pacote + VIDEO_CABECALHO, dados + inicio, n);
    int tentativas = 0;
    while (sendto(videoSocket, pacote, VIDEO_CABECALHO + n, 0, (struct sockaddr *)&videoDestino,
                  sizeof(videoDestino)) < 0) {
      // Fila do Wi-Fi cheia: espera ela andar. Outro erro: desiste do quadro.
      if ((errno != ENOMEM && errno != EAGAIN) || ++tentativas > 100) return false;
      delay(1);
    }
  }
  return true;
}
