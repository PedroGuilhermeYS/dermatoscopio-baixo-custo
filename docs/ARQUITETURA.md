# Arquitetura e protocolo

## Decisões

| Decisão | Motivo |
|---|---|
| O ESP32 envia; o servidor não busca | O servidor não precisa saber o IP do ESP32, e só o computador precisa de regra no firewall |
| O ESP32 só transmite vídeo | As fotos da IA são quadros do próprio vídeo, separados pelo servidor. O aparelho não faz trabalho dobrado e o vídeo nunca para por causa de uma foto |
| Vídeo por UDP, com o WebSocket de reserva | O TCP do ESP32 no pacote Arduino tem fila de envio de só 5,7 KB, o que prende o vídeo em 3 a 12 quadros/s. Por UDP o quadro sai de uma vez. Se o servidor não confirmar o recebimento, o ESP32 volta sozinho ao WebSocket |
| O servidor repassa o vídeo antes de qualquer outra coisa | A captura e a IA não atrasam o vídeo nos navegadores |
| Fotos com a mesma resolução do vídeo (800×600) | O que se vê é exatamente o que a IA analisa |
| O servidor marca o tempo das fotos | Cada foto é o primeiro quadro que chega depois de 2, 4, 6, 8 e 10 s; quadros corrompidos são pulados |
| Cada navegador guarda só o quadro mais novo | Celular lento perde quadros em vez de acumular atraso |
| Sessões em pastas (JPEG + JSON) | Fáceis de abrir e de usar no TCC, sem banco de dados |
| Sem IA não há resultado | O sistema nunca mostra classificação inventada |

## Descoberta do servidor (UDP 50505)

| Quem | Mensagem |
|---|---|
| ESP32, em broadcast | `DERMATOSCOPIO?` |
| Servidor | `DERMATOSCOPIO-SERVIDOR 8000` (a porta HTTP; o IP é o de quem respondeu) |

## Vídeo por UDP (ESP32 → servidor, porta 50505)

Usa a mesma porta da busca automática, que o script de firewall já libera. Cada quadro JPEG é cortado em pedaços de até 1400 bytes, cada um com um cabeçalho de 12 bytes em ordem de rede:

| Bytes | Campo |
|---|---|
| 0–1 | `DV` |
| 2 | versão (1) |
| 3 | reservado (0) |
| 4–7 | número do quadro (começa em valor aleatório e soma 1 a cada quadro) |
| 8–9 | número do pedaço, a partir de 0 |
| 10–11 | total de pedaços do quadro |

O servidor junta os pedaços e descarta o quadro que perder algum pedaço ou que chegar depois de um mais novo. Só aceita o vídeo vindo do mesmo IP do aparelho conectado ao WebSocket abaixo. Enquanto recebe, manda `{"tipo":"video_udp"}` pelo WebSocket no máximo uma vez por segundo. Sem essa confirmação por 3 s, o ESP32 passa a mandar o vídeo pelo WebSocket até a próxima conexão.

## WebSocket `/ws/dispositivo` (ESP32 ↔ servidor)

| Sentido | Mensagem |
|---|---|
| → servidor, binário | um quadro JPEG do vídeo (quando o UDP não passa) |
| → servidor, texto | `{"tipo":"ola","id":"derma-a1b2c3","firmware":"1.0.0","ip":"..."}` |
| → servidor, texto | `{"tipo":"status","rssi":-55,"fps":11.8,"memoria":200000}` a cada 5 s |
| → servidor, texto | `{"tipo":"botao"}` (pede uma captura) |
| → ESP32, texto | `{"tipo":"video_udp"}` (o vídeo por UDP está chegando) |

O servidor não manda comandos ao ESP32.

## HTTP

| Rota | Uso |
|---|---|
| `GET /api/estado` | aparelho, captura em andamento, IA e endereço do site |
| `POST /api/capturar` | inicia uma captura (503 sem aparelho, 409 se já houver uma) |
| `GET /api/sessoes` e `/api/sessoes/{id}` | histórico e detalhe |
| `GET /api/sessoes/{id}/quadros/{n}` | foto |
| `POST /api/sessoes/{id}/analisar` | analisa de novo as fotos salvas |
| `GET /api/qr.svg` | QR Code do endereço |

O site recebe vídeo e eventos em `/ws/visualizador`.

## Estados de uma sessão

```
capturando ──5 fotos──▶ analisando ──▶ concluida
    │                       ├────────▶ sem_ia   (IA não instalada)
    └──vídeo parou──▶ incompleta └───▶ erro     (a IA falhou)
```

`sem_ia`, `erro` e `concluida` podem ser analisadas de novo.

## Configuração do servidor (variáveis de ambiente)

| Variável | Padrão | |
|---|---|---|
| `DERMA_PORTA` | 8000 | porta do site |
| `DERMA_PORTA_DESCOBERTA` | 50505 | precisa ser igual em `config.h` |
| `DERMA_QUADROS` | 5 | fotos por captura |
| `DERMA_INTERVALO` | 2 | segundos entre fotos |
| `DERMA_ESPERA_VIDEO` | 3 | segundos sem vídeo até marcar a captura como incompleta |
| `DERMA_DADOS` | `servidor/dados` | onde ficam o banco (`derma.db`) e as fotos |
| `DERMA_EXEMPLOS` | 1 | `0` cria o banco sem os médicos e pacientes fictícios |

Quantidade e intervalo das fotos são definidos só no servidor, sem precisar regravar o firmware.

## Segurança

O site e a API pedem login (cookie `HttpOnly`, `SameSite=Strict`, válido por 12 horas; senha com hash PBKDF2). Só o WebSocket do ESP32 (`/ws/dispositivo`) dispensa login, porque a placa não tem como entrar. Pedidos feitos por páginas de outros sites são recusados (verificação de `Origin`), e o script de firewall só libera a sub-rede local.

Dados: SQLite em `dados/derma.db` (tabelas `medicos`, `pacientes`, `usuarios`, `acessos`, `exames`) e as fotos em `dados/exames/<id>/quadro_N.jpg`. O laudo em PDF é desenhado pelo Pillow ([servidor/app/laudo.py](../servidor/app/laudo.py)), sem dependência nova.
