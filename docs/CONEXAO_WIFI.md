# Conectar ao Wi-Fi da casa

O computador do servidor, o ESP32 e o celular precisam estar na **mesma rede**. O computador pode estar no cabo, desde que seja o mesmo roteador.

## Primeiro uso do ESP32

1. Ligue o servidor (`iniciar_servidor.bat`).
2. Ligue o ESP32. Sem rede salva, ele cria a própria rede Wi-Fi.
3. No celular, conecte-se a:
   - Rede: **Dermatoscopio-Config**
   - Senha: **dermato123**
4. A página de configuração costuma abrir sozinha. Se não abrir, acesse **http://192.168.4.1**. Se o celular avisar que a rede não tem internet, escolha continuar conectado.
5. Toque em **Configure WiFi**, escolha a rede da casa, digite a senha, deixe **Servidor** em branco e toque em **Save**.
6. O ESP32 fecha a rede de configuração, entra na rede da casa e procura o servidor sozinho.
7. Volte o celular para a rede da casa.

A configuração fica gravada. Nas próximas vezes basta ligar na energia.

> O ESP32 só usa redes de **2,4 GHz**. Se a da casa for só 5 GHz, ative a de 2,4 GHz no roteador.

## Abrir o site no celular

Aponte a câmera para o QR Code da janela do servidor, ou digite o endereço mostrado nela (por exemplo `http://192.168.100.124:8000`). Use **http**, não https.

O endereço pode mudar quando o roteador reinicia. Para fixá-lo, reserve o IP do computador no roteador (opção "Reserva de DHCP"). O ESP32 não depende disso, porque procura o servidor toda vez.

## Trocar de rede

Com o ESP32 **já ligado**, segure o botão **BOOT** por 5 segundos. Ele apaga a rede salva e volta ao primeiro uso. Segurar o BOOT enquanto a placa liga faz outra coisa: entra no modo de gravação.

Na **ESP32-CAM** (V2.0 ou AI-Thinker) o botão IO0 não funciona para isso. Conecte-a ao computador, abra o **Monitor Serial** (115200, final de linha "Nova linha"), digite `esquecer` e tecle Enter. O comando `ip` mostra o IP e o sinal.

Se a rede salva não responder (roteador desligado, senha trocada), o ESP32 abre o portal por 5 minutos e depois reinicia e tenta de novo.

## Se não conectar

| Sintoma | O que verificar |
|---|---|
| O site não abre no celular | Rode `configurar_firewall.ps1` como Administrador. Confira se o celular não está em dados móveis nem na rede de visitantes. |
| Site abre, mas "Dermatoscópio desligado" | Veja o Monitor Serial (115200). Se aparecer "Nao encontrado", o roteador pode estar isolando os aparelhos (opção "isolamento de AP" ou "rede de visitantes"). |
| A busca automática não funciona | Refaça a configuração e preencha **Servidor** com o IP e a porta, por exemplo `192.168.100.124:8000`. |
| A rede da casa não aparece na lista | É 5 GHz, ou o sinal está fraco. |
| Vídeo travando | Aproxime do roteador, ou use `FRAMESIZE_VGA` em `config.h`. |
| Firewall liberado e mesmo assim bloqueia | Alguém clicou em Cancelar no aviso do Windows e criou um bloqueio para o Python. O script lista essas regras para você apagar. |
