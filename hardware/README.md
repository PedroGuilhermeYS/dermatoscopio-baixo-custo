# Carcaça e montagem

Coloque aqui os arquivos da carcaça (`.stl`, `.3mf`, `.step`).

Pontos a prever no modelo 3D:

- **Foco.** As câmeras OV2640 comuns saem focadas para longe. Para imagens da pele a poucos centímetros, é preciso girar a lente (soltando a cola) ou usar uma lente macro. Teste a distância com o vídeo ao vivo antes de fixar a altura da carcaça.
- **Distância fixa e vedação de luz.** Encostar sempre na mesma distância e bloquear a luz externa deixa as fotos comparáveis.
- **Iluminação.** A luz precisa ser branca, difusa e igual em todas as fotos. O firmware ainda não controla LEDs.
- **Calor.** O ESP32-S3 esquenta transmitindo vídeo: deixe furos de ventilação.
- **Antena.** Não cubra a antena da placa com metal.
- **Acesso.** Deixe alcançáveis o USB e o botão BOOT (captura e troca de Wi-Fi).
- **Energia.** Fonte USB de 5 V e pelo menos 1 A; portas fracas causam reinícios.
