#include "rede.h"

#include <Preferences.h>
#include <WiFi.h>
#include <WiFiManager.h>
#include <WiFiUdp.h>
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
