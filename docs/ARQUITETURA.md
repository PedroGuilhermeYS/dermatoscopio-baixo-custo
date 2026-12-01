# Arquitetura e protocolo

## Decisões

| Decisão | Motivo |
|---|---|
| O ESP32 envia; o servidor não busca | O servidor não precisa saber o IP do ESP32, e só o computador precisa de regra no firewall |
| Vídeo por WebSocket, fotos por HTTP | O vídeo pode perder quadros; as fotos não. Cada foto tem confirmação e até 3 tentativas |
| Mesma resolução no vídeo e nas fotos (800×600) | O que se vê é o que a IA analisa; trocar de resolução travaria o vídeo a cada foto |
| O ESP32 marca o tempo das fotos | O intervalo de 2 s não varia com a demora da rede |
| Cada navegador guarda só o quadro mais novo | Celular lento perde quadros em vez de acumular atraso |
| Sessões em pastas (JPEG + JSON) | Fáceis de abrir e de usar no TCC, sem banco de dados |
| Sem IA não há resultado | O sistema nunca mostra classificação inventada |

## Descoberta do servidor (UDP 50505)

| Quem | Mensagem |
|---|---|
| ESP32, em broadcast | `DERMATOSCOPIO?` |
| Servidor | `DERMATOSCOPIO-SERVIDOR 8000` (a porta HTTP; o IP é o de quem respondeu) |

## WebSocket `/ws/dispositivo` (ESP32 ↔ servidor)

| Sentido | Mensagem |
|---|---|
| → servidor, binário | um quadro JPEG do vídeo |
| → servidor, texto | `{"tipo":"ola","id":"derma-a1b2c3","firmware":"1.0.0","ip":"..."}` |
| → servidor, texto | `{"tipo":"status","rssi":-55,"fps":11.8,"memoria":200000}` a cada 5 s |
| → servidor, texto | `{"tipo":"botao"}` |
| → servidor, texto | `{"tipo":"captura_falhou","sessao":"...","motivo":"..."}` |
| → ESP32, texto | `CAPTURAR <sessao> <total> <intervalo_ms>`, ex.: `CAPTURAR 20261201-162357-df1c 5 2000` |

## HTTP

| Rota | Uso |
|---|---|
| `GET /api/estado` | aparelho, captura em andamento, IA e endereço do site |
| `POST /api/capturar` | inicia uma captura (503 sem aparelho, 409 se já houver uma) |
| `POST /api/sessoes/{id}/quadros/{n}` | ESP32 envia a foto `n` (JPEG no corpo, cabeçalho `X-Decorrido-Ms`) |
| `GET /api/sessoes` e `/api/sessoes/{id}` | histórico e detalhe |
| `GET /api/sessoes/{id}/quadros/{n}` | foto |
| `POST /api/sessoes/{id}/analisar` | analisa de novo as fotos salvas |
| `GET /api/qr.svg` | QR Code do endereço |

O site recebe vídeo e eventos em `/ws/visualizador`.

## Estados de uma sessão

```
capturando ──5 fotos──▶ analisando ──▶ concluida
    │                       ├────────▶ sem_ia   (IA não instalada)
    └──faltou foto──▶ incompleta └───▶ erro     (a IA falhou)
```

`sem_ia`, `erro` e `concluida` podem ser analisadas de novo.

## Configuração do servidor (variáveis de ambiente)

| Variável | Padrão | |
|---|---|---|
| `DERMA_PORTA` | 8000 | porta do site |
| `DERMA_PORTA_DESCOBERTA` | 50505 | precisa ser igual em `config.h` |
| `DERMA_QUADROS` | 5 | fotos por captura |
| `DERMA_INTERVALO` | 2 | segundos entre fotos |
| `DERMA_MARGEM` | 20 | espera extra antes de marcar como incompleta |
| `DERMA_DADOS` | `servidor/dados` | onde as fotos ficam |

Quantidade e intervalo das fotos são definidos aqui e enviados ao ESP32, sem precisar regravar o firmware.

## Segurança

O servidor aceita qualquer aparelho da rede local, sem senha. Pedidos feitos por páginas de outros sites são recusados (verificação de `Origin`), e o script de firewall só libera a sub-rede local.
