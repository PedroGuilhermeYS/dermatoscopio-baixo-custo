#pragma once
#include <Arduino.h>

// Cria a tarefa que envia as fotos em paralelo, sem parar o video.
bool iniciarEnvio();

// Copia o JPEG e o coloca na fila de envio. Retorna false se faltar memoria ou fila.
bool enfileirarFoto(const char *host, uint16_t porta, const char *sessao, uint8_t indice,
                    uint32_t decorridoMs, const uint8_t *jpeg, size_t tamanho);
