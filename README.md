# Dermatoscópio de baixo custo

Projeto de TCC: dermatoscópio impresso em 3D com **ESP32-S3-CAM**, vídeo ao vivo no celular e análise das imagens por IA em um servidor local.

> Protótipo acadêmico. Não é um dispositivo médico, não fornece diagnóstico e não substitui a avaliação de um dermatologista.

## Como funciona

```
 ┌───────────────┐   vídeo ao vivo (WebSocket)    ┌───────────────────┐   vídeo + resultado   ┌──────────────┐
 │ ESP32-S3-CAM  │ ─────────────────────────────▶ │  Servidor local   │ ────────────────────▶ │ Site no      │
 │ (na carcaça)  │   5 fotos: 1 a cada 2 s (HTTP) │  (computador)     │                       │ celular / PC │
 │               │ ─────────────────────────────▶ │  └─ IA            │ ◀──────────────────── │              │
 └───────────────┘ ◀───────────────────────────── └───────────────────┘   "iniciar captura"   └──────────────┘
                        "tire as fotos"
                     tudo dentro da rede Wi-Fi da casa
```

1. O ESP32 entra no Wi-Fi da casa e encontra o servidor sozinho.
2. O vídeo vai para o servidor, que o repassa a todos os celulares e computadores com o site aberto.
3. Ao tocar em **Iniciar captura** (ou no botão BOOT da placa), o ESP32 tira fotos aos 2, 4, 6, 8 e 10 segundos. O vídeo continua durante a captura.
4. Com as 5 fotos recebidas, o servidor chama a IA e o resultado aparece no site.

## Situação

| Parte | Estado |
|---|---|
| Servidor, site e simulador do ESP32 | Testados de ponta a ponta |
| Firmware do ESP32-S3 | Escrito; **ainda não compilado nem testado na placa** |
| IA | Aguardando o fim do treinamento. O encaixe está em [servidor/ia/modelo.py](servidor/ia/modelo.py) |
| Carcaça | Em desenvolvimento |

Sem a IA, o sistema salva as fotos e informa que falta o modelo. Ele nunca mostra um resultado inventado, e as fotos salvas podem ser analisadas depois.

## Começar

### 1. Servidor (computador Windows, Python 3.11+)

Libere o firewall uma vez, com o PowerShell **como Administrador**, dentro da pasta `servidor`:

```powershell
powershell -ExecutionPolicy Bypass -File configurar_firewall.ps1
```

Depois, dê dois cliques em `servidor\iniciar_servidor.bat`. A janela mostra o endereço e um QR Code para abrir no celular.

### 2. ESP32

Grave o firmware ([docs/GRAVAR_FIRMWARE.md](docs/GRAVAR_FIRMWARE.md)) e conecte o aparelho ao Wi-Fi ([docs/CONEXAO_WIFI.md](docs/CONEXAO_WIFI.md)).

### 3. Sem a placa em mãos

Com o servidor ligado, em outro terminal na pasta `servidor`:

```powershell
.venv\Scripts\python ferramentas\simulador_esp32.py
```

## Pastas

| Pasta | Conteúdo |
|---|---|
| [firmware/dermatoscopio](firmware/dermatoscopio) | Código do ESP32-S3 (Arduino) |
| [servidor/app](servidor/app) | Servidor local (Python, FastAPI) |
| [servidor/ia](servidor/ia) | Onde a IA é instalada |
| [servidor/web](servidor/web) | Site |
| [hardware](hardware) | Carcaça e montagem |
| [docs](docs) | Documentação |

## Documentação

- [Conectar ao Wi-Fi e abrir no celular](docs/CONEXAO_WIFI.md)
- [Gravar o firmware](docs/GRAVAR_FIRMWARE.md)
- [Instalar a IA](docs/INTEGRAR_IA.md)
- [Arquitetura e protocolo](docs/ARQUITETURA.md)

## Testes

```powershell
cd servidor
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Dados e privacidade

As fotos ficam só no computador, em `servidor/dados/`, e o Git ignora essa pasta. Qualquer aparelho conectado à mesma rede pode abrir o site, que não tem senha; não exponha a porta 8000 à internet. Coletar imagens da pele de outras pessoas para o TCC pode exigir aprovação do Comitê de Ética em Pesquisa (Plataforma Brasil) e termo de consentimento: confirme com o orientador antes da coleta.
