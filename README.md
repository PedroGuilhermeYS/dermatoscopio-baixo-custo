# Dermatoscópio de baixo custo

Projeto de TCC: dermatoscópio impresso em 3D com **ESP32-CAM** (ESP32-CAM-V2.0 com USB-C, AI-Thinker ou ESP32-S3-CAM), vídeo ao vivo no celular e análise das imagens por IA em um servidor local.

> Protótipo acadêmico. Não é um dispositivo médico, não fornece diagnóstico e não substitui a avaliação de um dermatologista.

## Como funciona

```
 ┌───────────────┐  vídeo ao vivo (UDP)        ┌─────────────────────────┐  vídeo + resultado  ┌──────────────┐
 │ ESP32-CAM     │ ──────────────────────────▶ │  Servidor local         │ ──────────────────▶ │ Site no      │
 │ (na carcaça)  │                             │  ├─ repassa o vídeo     │                     │ celular / PC │
 │               │                             │  ├─ separa 5 quadros    │ ◀────────────────── │              │
 └───────────────┘                             │  └─ IA analisa          │  "iniciar captura"  └──────────────┘
                                               └─────────────────────────┘
                     tudo dentro da rede Wi-Fi da casa
```

1. O ESP32 entra no Wi-Fi da casa e encontra o servidor sozinho.
2. O ESP32 só transmite vídeo. O servidor repassa cada quadro na hora a todos os celulares e computadores com o site aberto.
3. Ao tocar em **Iniciar captura** (ou no botão BOOT da placa), o servidor separa do próprio vídeo os quadros dos 2, 4, 6, 8 e 10 segundos. O vídeo continua normalmente.
4. Com os 5 quadros, o servidor chama a IA e o resultado aparece no site.
5. O exame fica na ficha do paciente. O médico registra o parecer (concorda, discorda ou inconclusivo) e emite o laudo: imprimir, PDF, e-mail ou WhatsApp.

### Cadastro (CRUD)

| Aba | O que faz |
|---|---|
| Captura | Vídeo ao vivo; escolhe paciente, médico responsável e local da lesão antes de capturar |
| Exames | Todos os exames, com filtro dos que estão sem paciente (capturas pelo botão da placa) |
| Pacientes | Cadastro com nome, CPF e nascimento; busca por nome (com ou sem acento) ou CPF; ficha com o histórico de exames |
| Médicos | Cadastro com nome, CPF, nascimento e CRM (`123456/SP`) |

- **Login**: usuário `demo`, senha `tcc2026`, já preenchidos na tela de entrada. "Criar conta" só avisa que é um protótipo.
- **Banco de dados**: SQLite em `servidor/dados/derma.db` (vem com o Python). As fotos ficam em `servidor/dados/exames/<id>/`.
- **Dados de exemplo**: na primeira vez que o banco é criado entram 2 médicos e 5 pacientes **fictícios** (CPFs inventados). Para começar vazio, apague `servidor/dados/` e ligue com `DERMA_EXEMPLOS=0`.
- **Validação**: CPF com dígito verificador, CPF e CRM sem repetição, data de nascimento real, médico com 18 anos ou mais.
- **O resultado da IA nunca é editado**: o parecer do médico fica ao lado dele.

## Situação

| Parte | Estado |
|---|---|
| Servidor, site e simulador do ESP32 | Testados de ponta a ponta |
| Cadastro, login, ficha, parecer e laudo | Testados (automáticos e no navegador com o simulador) |
| Firmware do ESP32 | Escrito; **ainda não compilado nem testado na placa** |
| IA | Instalada: ConvNeXt-T de 7 classes com pesos por classe, em [servidor/ia/modelo.py](servidor/ia/modelo.py). Os 3 JSON estão em `servidor/ia/pesos/`; o `model.onnx` (111 MB) fica na [Release pesos-v1](https://github.com/PedroGuilhermeYS/dermatoscopio-baixo-custo/releases/tag/pesos-v1) e é baixado sozinho na primeira execução. **Ainda não avaliada com imagens do ESP32** |
| Carcaça | Em desenvolvimento |

Sem a IA, o sistema salva as fotos e informa que falta o modelo. Ele nunca mostra um resultado inventado, e as fotos salvas podem ser analisadas depois.

## Começar

### 0. Baixar o projeto

```powershell
git clone https://github.com/PedroGuilhermeYS/dermatoscopio-baixo-custo.git
```

Sem Git: botão **Code → Download ZIP** nesta página e extraia a pasta.

Para imprimir a carcaça, os arquivos `.stl` estão em [hardware](hardware).

### 1. Servidor (computador Windows, Python 3.11+)

Libere o firewall uma vez, com o PowerShell **como Administrador**, dentro da pasta `servidor`:

```powershell
powershell -ExecutionPolicy Bypass -File configurar_firewall.ps1
```

Depois, dê dois cliques em `servidor\iniciar_servidor.bat`. Na primeira vez ele prepara o ambiente e baixa o modelo da IA (111 MB, precisa de internet). A janela mostra o endereço e um QR Code para abrir no celular.

Se o download falhar, baixe o `model.onnx` da [Release pesos-v1](https://github.com/PedroGuilhermeYS/dermatoscopio-baixo-custo/releases/tag/pesos-v1) e salve em `servidor\ia\pesos\`.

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
| [firmware/dermatoscopio](firmware/dermatoscopio) | Código do ESP32 (Arduino) |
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

Fotos e cadastros ficam só no computador, em `servidor/dados/` (banco `derma.db` e pasta `exames/`), e o Git ignora essa pasta. Cuidados seguindo a LGPD (dados de saúde são dados sensíveis, art. 11):

- O site e a API pedem login; a senha é guardada com hash (PBKDF2) e o acesso vale por 12 horas.
- O CPF aparece mascarado (`***.456.789-**`) nas listas, na ficha, no laudo e nas mensagens; o número inteiro só aparece no formulário de edição.
- Excluir um paciente apaga o cadastro, os exames e as fotos dele (direito de eliminação).
- As respostas da API não ficam no cache do navegador.

O login de teste é só para a demonstração: não exponha a porta 8000 à internet. Coletar imagens da pele de outras pessoas para o TCC pode exigir aprovação do Comitê de Ética em Pesquisa (Plataforma Brasil) e termo de consentimento: confirme com o orientador antes da coleta.

## Licença

Projeto aberto: qualquer pessoa pode usar, copiar, modificar e redistribuir.

- **Código, firmware, site, modelos 3D e documentação**: [MIT](LICENSE).
- **Pesos da IA** (`model.onnx` e os JSON de `servidor/ia/pesos/`, ver [LICENCA_PESOS.md](servidor/ia/LICENCA_PESOS.md)): treinados com o [HAM10000](https://doi.org/10.1038/sdata.2018.161) (Tschandl et al., 2018), que tem licença CC BY-NC 4.0. Por isso os pesos são só para uso **não comercial**, citando o HAM10000.

Contribuições e melhorias são bem-vindas por *issues* e *pull requests*.
