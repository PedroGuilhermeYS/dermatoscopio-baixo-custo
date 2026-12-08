#pragma once
#include <Arduino.h>

struct EnderecoServidor {
  String host;
  uint16_t porta = 0;
  bool valido() const { return host.length() > 0 && porta > 0; }
};

// Conecta na rede salva. Sem rede salva (ou se ela nao responder), abre o portal
// de configuracao; se ninguem configurar a tempo, reinicia e tenta de novo.
void conectarWifi();

// Apaga a rede e o servidor salvos e reinicia no portal de configuracao.
void esquecerRede();

// Endereco digitado no portal (vazio se o usuario deixou em branco).
EnderecoServidor servidorManual();

// Pergunta na rede local (broadcast UDP) onde esta o servidor.
EnderecoServidor descobrirServidor();

// Video por UDP, na porta da busca automatica. O TCP deste ESP32 tem fila de
// envio pequena (5,7 KB) e segura o video em poucos quadros por segundo; por UDP
// o quadro sai de uma vez, em pedacos. Protocolo em docs/ARQUITETURA.md.
bool abrirVideoUdp(const String &host);
bool enviarQuadroUdp(const uint8_t *dados, size_t tamanho);
void fecharVideoUdp();
