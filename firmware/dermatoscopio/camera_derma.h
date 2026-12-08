#pragma once

// Liga e configura a camera. Retorna false se ela nao responder.
bool iniciarCamera();

// Acende o LED de flash da placa com FLASH_BRILHO (ou o mantem apagado).
// So faz algo em placas que tem flash; chame depois de iniciarCamera().
void iniciarFlash();
