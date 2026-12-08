"""
Carcaça do dermatoscópio para ESP32-CAM-CH340 (câmera OV3660, conector USB-C).

Peças (3 arquivos STL):
  - BASE: fundo com a câmara de luz, a lente, os LEDs e o berço da ESP32-CAM;
  - TAMPA: encaixa por cima da base (aba + frisos de trava);
  - ANEL DA CÂMERA: entra no tubo da lente, segura a lente por cima (a face de
    baixo tem o formato da lente) e recebe a parte redonda da câmera.

Embaixo da lente fica a CÂMARA DE LUZ, aberta para a pele (como a "saia" do
Acoplamento lente do modelo original): a lente fica a LENTE_PELE (10 mm) da
pele e os 4 LEDs, em volta da lente, iluminam a pele por dentro da câmara.

Montagem (nesta ordem):
  1. LEDs: cada um entra por cima no seu tubinho, com a cúpula para baixo.
  2. Lente: cai por cima no tubo da lente e assenta na borda do furo do apoio.
  3. Anel da câmera: empurre por cima até encostar na lente (entra justo).
  4. ESP32-CAM: com a câmera para baixo, encoste o USB-C na parede da ponta
     e abaixe a placa: a parte redonda da câmera entra no anel, a placa
     assenta nos 4 apoios e as 2 travas da ponta da antena estalam por cima.
  5. Tampa: encaixe por cima. Os 4 pinos da tampa seguram a placa por cima.

Como a placa fica presa:
  - para trás (empurrando o cabo): batente na ponta da antena + nervuras de aperto;
  - para frente (puxando o cabo): a borda da placa encosta na parede do USB;
  - para os lados: guias nas 4 quinas + nervuras de aperto;
  - para baixo: 4 apoios nas quinas da placa;
  - para cima: 2 travas na ponta da antena + 4 pinos da tampa nas quinas;
  - e a parte redonda da câmera fica dentro do anel, centrada na lente.

Eixos: X = comprimento (0 = ponta do cabo, cresce para a cabeça),
       Y = largura (0 = centro da lente), Z = altura (0 = face que encosta na pele).

Uso:
    python -m pip install numpy trimesh manifold3d
    python dermatoscopio_esp32cam.py       # gera os STL e confere os encaixes
Mude os parâmetros abaixo e rode de novo. Todas as medidas em mm.
"""
import os
import sys

import numpy as np
import trimesh
from manifold3d import Manifold

# ============================================================ parâmetros
# ---------- ESP32-CAM-CH340 (medido com paquímetro: 48,08 x 27,12 x 16,70)
ESP_C = 48.08          # comprimento da placa
ESP_L = 27.12          # largura da placa
ESP_ALT_TOTAL = 16.70  # da ponta da câmera até a ponta dos pinos
PCB_E = 1.6            # espessura da placa

# Câmera OV3660 (medido com paquímetro em 06/12)
CAM_CORPO_L = 8.0      # lado do quadrado preto da câmera
CAM_CORPO_A = 2.25     # altura do quadrado preto (da placa até onde começa a parte redonda)
CAM_U = 6.40 + CAM_CORPO_L / 2   # borda do USB-C até o quadrado (6,40) + meio quadrado
CAM_V = 9.50 + CAM_CORPO_L / 2   # borda D-/D+/VBUS até o quadrado (9,50) + meio quadrado
CAM_TUBO_D = 6.90      # diâmetro da parte redonda na base (a mais larga)
CAM_PONTA_D = 5.10     # diâmetro da parte redonda na ponta
CAM_ALTURA = 5.80      # da face da placa até a ponta da câmera

# Conector USB-C (fica no lado da placa OPOSTO ao da câmera)
USB_V = 13.95          # da borda dos furos D-/D+ até o centro do conector
USB_L = 8.94           # largura do conector
USB_A = 3.2            # altura do conector
USB_C = 7.35           # profundidade do conector
USB_SALIENCIA = 0.5    # quanto o conector passa da borda da placa
USB_FURO_L = 13.5      # furo na parede: largura (passa a capa do plugue)
USB_FURO_A = 8.0       # furo na parede: altura

# Barras de pinos (lado oposto ao da câmera, 10 pinos em cada borda comprida)
PINO_U0, PINO_U1 = 19.4, 43.0   # posição do primeiro e do último pino (a partir da borda do USB)
PINO_V = 1.8           # distância do centro dos pinos até a borda comprida
PINO_PONTA_TRAS = 1.5  # quanto a solda dos pinos sai do lado da câmera
ESPACO_FIOS = 11.0     # espaço acima da ponta dos pinos (jumper fêmea + curva do fio).
                       # Se for soldar os fios direto, pode baixar para ~3.

# ---------- Lente biconvexa (medida: 20,20 de diâmetro, 11,20 no centro, 1,00 na borda)
LENTE_D = 20.2
LENTE_E = 11.2         # espessura no centro
LENTE_E_BORDA = 1.0    # espessura na borda (considerada igual dos dois lados)
LENTE_FOLGA = 0.3      # folga no diâmetro do tubo da lente
LENTE_PELE = 10.0      # da face de baixo da lente (o ponto mais baixo) até a pele
R_APOIO = 9.6          # raio do furo do apoio: a lente assenta na borda desse furo
APOIO_E = 1.2          # espessura da placa do apoio (teto da câmara de luz)
FOLGA_LENTE_CAM = 1.0  # do topo da lente até a ponta da câmera

# ---------- Câmara de luz: espaço aberto entre a lente e a pele, onde os LEDs
# iluminam (como a "saia" do Acoplamento lente do modelo original)
R_CAV = 20.0           # raio da câmara (corta reto na parede da ponta)
PAREDE_CAV = 1.6       # parede da câmara

# ---------- Carcaça (formato do dermatoscopio.3mf)
PAREDE = 2.4
FUNDO = 2.4
TETO = 2.0
RAIO = 3.0
LARG_CABECA = 62.0
LARG_CABO = 52.6
COMP_CABO = 78.0
COMP_CABECA = 75.0
DEGRAU = 11.3

# ---------- LEDs de 5 mm (4 LEDs em volta da lente, apontando para a pele
# dentro da câmara de luz)
LED_D = 5.2            # furo do corpo do LED
LED_ABA_D = 6.1        # aba (flange) do LED
LED_CORPO = 7.6        # da aba até a ponta da cúpula
LED_SAI = 0.0          # quanto a ponta do LED passa do teto da câmara (0 = rente)
LED_TUBO_E = 1.2       # parede do tubinho do LED
LED_DX = 4.5           # posição dos LEDs: +-LED_DX no comprimento e +-LED_DY na largura,
LED_DY = 14.0          # medidos a partir do centro da lente (14,7 mm do centro)

# ---------- Botão dos LEDs e ventilação
BOTAO_D = 12.0
BOTAO_X = COMP_CABO / 2
VENT_D = 2.5
VENT_PASSO = 5.0

# ---------- Encaixes
FOLGA_PLACA = 0.1      # folga da placa nas guias (as nervuras tiram a folga)
APERTO_NERVURA = 0.25  # quanto as nervuras de aperto entram na borda da placa
FOLGA_NERV = 0.3       # folga das guias do lado das nervuras
APOIO_CANTO = 2.5      # quanto o apoio entra embaixo da placa em cada quina
GUIA_E = 1.6           # espessura das guias
GUIA_ACIMA = 1.2       # quanto as guias passam acima da placa
TRAVA_LARG = 3.0       # largura de cada trava (ponta da antena)
TRAVA_E = 1.2          # espessura da haste da trava
TRAVA_DENTE = 0.6      # quanto o dente da trava passa por cima da placa
TRAVA_Y = 7.0          # posição das travas (+-) a partir do centro da placa
PINO_TAMPA = 3.0       # lado dos pinos da tampa que seguram a placa
FOLGA_PINO_TAMPA = 0.2 # folga entre o pino da tampa e a placa
ANEL_FOLGA = 0.1       # folga do anel da câmera no tubo da lente (as nervuras apertam)
ANEL_FOLGA_CAM = 0.3   # folga (por lado) da parte redonda da câmera no anel
ABA_ALT = 3.0
ABA_E = 1.2
ABA_FOLGA = 0.2
TRAVA_R = 0.6

SEG = 64

# ============================================================ medidas derivadas
COMP_TOTAL = COMP_CABO + COMP_CABECA
R_FURO_LENTE = (LENTE_D + LENTE_FOLGA) / 2
R_TUBO_LENTE = R_FURO_LENTE + 1.6
R_TUBO_LED = LED_ABA_D / 2 + LED_TUBO_E

# distância do centro da lente até a face externa da ponta: o maior entre
# tubo da lente, tubos dos LEDs e a placa
DIST_EIXO_PONTA = max(R_TUBO_LENTE,
                      LED_DX + LED_ABA_D / 2 + 0.8 + PAREDE,
                      CAM_U + FOLGA_PLACA + 0.8 + PAREDE)
DIST_EIXO_PONTA = float(np.ceil(DIST_EIXO_PONTA * 10) / 10)
X_EIXO = COMP_TOTAL - DIST_EIXO_PONTA
X_PAREDE_PONTA = COMP_TOTAL - PAREDE          # face interna da parede da ponta

# placa
X_USB = X_EIXO + CAM_U                        # borda da placa do lado do USB
X_ANT = X_USB - ESP_C                         # borda do lado da antena
Y_D = -CAM_V                                  # borda dos furos D-/D+
Y_O = Y_D + ESP_L                             # borda oposta
Y_B = (Y_D + Y_O) / 2                         # centro da placa
Y_USB = Y_D + USB_V

# lente biconvexa: raio das faces (iguais) e altura de cada face em função do raio
_FLECHA = (LENTE_E - LENTE_E_BORDA) / 2
LENTE_R = ((LENTE_D / 2) ** 2 + _FLECHA ** 2) / (2 * _FLECHA)


def altura_face_lente(r):
    """Quanto a face da lente fica acima (ou abaixo) do plano do meio, a um raio r."""
    return LENTE_E / 2 - (LENTE_R - np.sqrt(LENTE_R ** 2 - r ** 2))


# alturas
Z_LB = LENTE_PELE                             # ponto mais baixo da lente
Z_LC = LENTE_PELE + LENTE_E / 2               # plano do meio da lente
Z_LT = LENTE_PELE + LENTE_E                   # ponto mais alto da lente
Z_APOIO = Z_LC - altura_face_lente(R_APOIO) - 0.02   # topo do apoio (onde a lente assenta)
Z_TETO_CAV = Z_APOIO - APOIO_E                # teto da câmara de luz
Z_CAM = Z_LT + FOLGA_LENTE_CAM                # ponta da câmera
Z_PCB = Z_CAM + CAM_ALTURA                    # face da placa do lado da câmera
Z_PCB2 = Z_PCB + PCB_E                        # face do lado do USB / pinos
ALT_PINOS = ESP_ALT_TOTAL - CAM_ALTURA - PCB_E
Z_PINOS = Z_PCB2 + ALT_PINOS                  # ponta dos pinos
ALTURA = Z_PINOS + ESPACO_FIOS + TETO
Z_USB = Z_PCB2 + USB_A / 2
Z_DIVISAO = Z_USB + 0.4                       # base/tampa
Z_ANEL_TOPO = Z_PCB - CAM_CORPO_A - 0.4       # topo do anel e do tubo da lente
Z_ANEL_BASE = Z_LC + LENTE_E_BORDA / 2        # anel desce até a borda da lente
Z_LED_PONTA = Z_TETO_CAV - LED_SAI
Z_LED_ABA = Z_LED_PONTA + LED_CORPO


# ============================================================ utilitários
def caixa(x0, x1, y0, y1, z0, z1):
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    z0, z1 = sorted((z0, z1))
    return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def caixa_uv(u0, u1, v0, v1, z0, z1):
    """Caixa em coordenadas da placa: u a partir da borda do USB, v a partir da borda D-/D+."""
    return caixa(X_USB - u1, X_USB - u0, Y_D + v0, Y_D + v1, z0, z1)


def caixa_arredondada(x0, x1, y0, y1, z0, z1, r):
    r = max(0.4, min(r, (x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2))
    esf = Manifold.sphere(r, SEG // 2)
    pts = [esf.translate([x, y, z]) for x in (x0 + r, x1 - r)
           for y in (y0 + r, y1 - r) for z in (z0 + r, z1 - r)]
    return Manifold.batch_hull(pts)


def cil(d, z0, z1, x=0.0, y=0.0, d_topo=None):
    d_topo = d if d_topo is None else d_topo
    return Manifold.cylinder(z1 - z0, d / 2, d_topo / 2, SEG).translate([x, y, z0])


def cil_eixo(d, comp, eixo, centro):
    c = Manifold.cylinder(comp, d / 2, d / 2, 24, True)
    c = c.rotate([0, 90, 0]) if eixo == "x" else c.rotate([90, 0, 0])
    return c.translate(centro)


def _soma(lst):
    out = lst[0]
    for m in lst[1:]:
        out = out + m
    return out


def cunha(x_ponta, x_parede, y0, y1, z_topo, alt_topo):
    """Bloco preso numa parede em X, com a face de baixo inclinada a 45 graus
    (imprime sem suporte). Na ponta tem altura alt_topo."""
    sx = 1 if x_parede > x_ponta else -1
    comp = abs(x_parede - x_ponta)
    topo = caixa(x_ponta, x_parede, y0, y1, z_topo - alt_topo, z_topo)
    raiz = caixa(x_parede - sx * 0.01, x_parede, y0, y1, z_topo - alt_topo - comp, z_topo)
    return Manifold.batch_hull([topo, raiz])


# ============================================================ casca
def volume_externo():
    cabeca = caixa_arredondada(COMP_CABO, COMP_TOTAL, -LARG_CABECA / 2, LARG_CABECA / 2,
                               0, ALTURA, RAIO)
    cabo = caixa_arredondada(0, COMP_CABO + RAIO * 2, -LARG_CABO / 2, LARG_CABO / 2,
                             DEGRAU, ALTURA, RAIO)
    return cabeca + cabo


def volume_interno(recuo=0.0, z0_extra=0.0, z1_extra=0.0):
    r_in = max(RAIO - PAREDE - recuo, 0.4)
    p = PAREDE + recuo
    cabeca = caixa_arredondada(COMP_CABO + p, COMP_TOTAL - p,
                               -LARG_CABECA / 2 + p, LARG_CABECA / 2 - p,
                               FUNDO - z0_extra, ALTURA - TETO + z1_extra, r_in)
    cabo = caixa_arredondada(p, COMP_CABO + PAREDE + RAIO + 2,
                             -LARG_CABO / 2 + p, LARG_CABO / 2 - p,
                             DEGRAU + FUNDO - z0_extra, ALTURA - TETO + z1_extra, r_in)
    return cabeca + cabo


# ============================================================ lente e LEDs
def pos_leds():
    for sx in (-1, 1):
        for sy in (-1, 1):
            yield X_EIXO + sx * LED_DX, sy * LED_DY


def lente_solida():
    """A lente biconvexa no lugar (para conferir encaixes e moldar o anel)."""
    esf = Manifold.sphere(LENTE_R, 256)
    cima = esf.translate([X_EIXO, 0, Z_LT - LENTE_R])
    baixo = esf.translate([X_EIXO, 0, Z_LB + LENTE_R])
    return cima ^ baixo ^ cil(LENTE_D, Z_LB - 1, Z_LT + 1, X_EIXO, 0)


def tubo_lente():
    return cil(2 * R_TUBO_LENTE, Z_TETO_CAV, Z_ANEL_TOPO, X_EIXO, 0)


def furo_lente():
    """Furo do apoio (a lente assenta na borda dele e a parte de baixo dela fica
    para dentro da câmara) + furo da lente, que sobe livre até o topo da base
    (a lente e o anel entram por cima)."""
    return (cil(2 * R_APOIO, Z_TETO_CAV - 1, Z_APOIO + 0.01, X_EIXO, 0) +
            cil(2 * R_FURO_LENTE, Z_APOIO, ALTURA + 1, X_EIXO, 0))


def bloco_camara():
    """Paredes e teto da câmara de luz (preso nas paredes da carcaça)."""
    return (cil(2 * (R_CAV + PAREDE_CAV), FUNDO - 0.01, Z_APOIO, X_EIXO, 0) ^
            volume_interno(-0.01, z0_extra=FUNDO))


def camara():
    """Espaço aberto entre a lente e a pele, onde os LEDs iluminam."""
    return (cil(2 * R_CAV, -1, Z_TETO_CAV, X_EIXO, 0) ^
            volume_interno(z0_extra=FUNDO + 2))


def tubos_led():
    return _soma([cil(2 * R_TUBO_LED, Z_TETO_CAV, Z_LED_ABA + 1.5, x, y) for x, y in pos_leds()])


def furos_led():
    out = []
    for x, y in pos_leds():
        out.append(cil(LED_D, Z_TETO_CAV - 1, Z_LED_ABA + 0.01, x, y))
        out.append(cil(LED_ABA_D, Z_LED_ABA, Z_LED_ABA + 5, x, y))
    return _soma(out)


# ============================================================ berço da ESP32-CAM
def nervura(x, y, z0, z1):
    """Nervura de aperto vertical (meio cilindro), com a ponta afinada para entrar."""
    r = 0.5
    corpo = cil(2 * r, z0, z1 - 1.0, x, y)
    ponta = cil(2 * r, z1 - 1.0, z1, x, y, d_topo=0.2)
    return corpo + ponta


def berco_esp():
    """Apoios, guias e batentes da placa. Devolve (berco, nervuras, travas).

    Lados de referência (a placa encosta): parede do USB (+X) e borda dos furos
    D-/D+ (-Y), com folga FOLGA_PLACA. Do outro lado (antena e borda oposta) as
    guias ficam a FOLGA_NERV da placa e as nervuras de aperto empurram a placa
    contra os lados de referência, tirando toda a folga."""
    pecas, nervuras = [], []
    f = FOLGA_PLACA
    z_guia = Z_PCB2 + GUIA_ACIMA
    x_par = X_PAREDE_PONTA + 0.01

    for lado in (-1, 1):
        y_borda = Y_D if lado < 0 else Y_O              # borda comprida deste lado
        y_in = y_borda + lado * (f if lado < 0 else FOLGA_NERV)   # face da guia
        y_out = y_in + lado * GUIA_E
        y_apoio = y_borda - lado * APOIO_CANTO          # até onde o apoio entra sob a placa

        # ---- ponta da antena: coluna do fundo até a placa (apoio + guias em L)
        x_in = X_ANT - FOLGA_NERV
        x_out = x_in - GUIA_E
        pecas.append(caixa(x_out, X_ANT + APOIO_CANTO, y_apoio, y_out, FUNDO - 0.01, Z_PCB))
        pecas.append(caixa(x_out, x_in, y_apoio, y_out, FUNDO - 0.01, z_guia))
        pecas.append(caixa(x_out, X_ANT + 5.0, y_in, y_out, FUNDO - 0.01, z_guia))
        # nervura que empurra a placa para a parede do USB
        nervuras.append(nervura(X_ANT + APERTO_NERVURA - 0.5, y_borda - lado * 1.5, Z_PCB - 1.0, z_guia))

        # ---- ponta do USB: peças presas na parede da ponta (cunha por baixo)
        pecas.append(cunha(X_USB - 2.0, x_par, y_apoio, y_out, Z_PCB, 1.6))        # apoio
        y_furo = Y_USB + lado * (USB_FURO_L / 2 + 0.3)
        pecas.append(cunha(X_USB + f, x_par, y_furo, y_out, z_guia, z_guia - Z_PCB + 1.6))  # batente
        pecas.append(cunha(X_USB - 2.0, x_par, y_in, y_out, z_guia, z_guia - Z_PCB + 1.6))  # guia

        if lado > 0:   # nervuras que empurram a placa para o lado D-/D+
            for x in (X_ANT + 3.5, X_USB - 1.0):
                nervuras.append(nervura(x, y_borda - APERTO_NERVURA + 0.5, Z_PCB - 1.0, z_guia))

    # ---- travas da ponta da antena: hastes flexíveis do fundo até acima da placa
    travas = []
    x_face = X_ANT - f
    z_dente = Z_PCB2 + 0.1
    for s in (-1, 1):
        y0 = Y_B + s * TRAVA_Y - TRAVA_LARG / 2
        y1 = y0 + TRAVA_LARG
        haste = caixa(x_face - TRAVA_E, x_face, y0, y1, FUNDO - 0.01, z_dente + 0.8)
        dente = caixa(x_face - 0.01, X_ANT + TRAVA_DENTE, y0, y1, z_dente, z_dente + 0.8)
        rampa = caixa(x_face - 0.01, x_face, y0, y1, z_dente, z_dente + 0.8 + TRAVA_DENTE + f + 0.2)
        travas.append(haste + Manifold.batch_hull([dente, rampa]))
    return _soma(pecas), _soma(nervuras), _soma(travas)


def pinos_tampa():
    """Pinos que descem da tampa e encostam nas quinas da placa (fora das barras de pinos)."""
    out = []
    a = PINO_TAMPA
    for u0 in (0.3, ESP_C - 0.3 - a):
        for v0 in (0.3, ESP_L - 0.3 - a):
            out.append(caixa_uv(u0, u0 + a, v0, v0 + a, Z_PCB2 + FOLGA_PINO_TAMPA, ALTURA - TETO + 0.01))
    return _soma(out)


# ============================================================ anel da câmera
def molde_lente():
    """A lente e tudo abaixo dela: o anel é recortado por isso e fica com a face
    de baixo no formato da lente."""
    lente = lente_solida()
    return Manifold.batch_hull([lente, lente.translate([0, 0, -30])])


def anel_camera(nervuras=True):
    """Anel que entra no tubo da lente, segura a lente por cima (encosta na face
    curva dela) e recebe a parte redonda da câmera."""
    r_ext = R_FURO_LENTE - ANEL_FOLGA
    d_int = CAM_TUBO_D + 2 * ANEL_FOLGA_CAM
    z0, z1 = Z_ANEL_BASE, Z_ANEL_TOPO
    anel = cil(2 * r_ext, z0, z1)
    if nervuras:
        # 3 nervuras de aperto (afinadas embaixo para entrar)
        for i in range(3):
            a = np.radians(90 + 120 * i)
            rc = r_ext + ANEL_FOLGA + 0.15 - 0.5      # aperto de 0,15 mm no raio
            x, y = rc * np.cos(a), rc * np.sin(a)
            anel += cil(0.2, z0, z0 + 0.8, x, y, d_topo=1.0) + cil(1.0, z0 + 0.8, z1, x, y)
    anel -= cil(d_int, z0 - 1, z1 + 1)
    anel -= cil(d_int, z1 - 0.6, z1 + 0.01, d_topo=d_int + 1.2)        # chanfro de entrada
    return anel.translate([X_EIXO, 0, 0]) - molde_lente()


# ============================================================ encaixe base/tampa
def aba_tampa():
    """Aba que desce da tampa por dentro da parede da base. Acima da divisão ela
    continua encostada na parede da tampa até o teto, para ficar presa à tampa
    (e imprimir sem balanço com a tampa virada)."""
    dentro = volume_interno(ABA_FOLGA + ABA_E, z0_extra=5, z1_extra=5)
    limite = lambda z0, z1: caixa(-1, COMP_TOTAL - PAREDE - 6, -50, 50, z0, z1)
    aba = (volume_interno(ABA_FOLGA) - dentro) ^ limite(Z_DIVISAO - ABA_ALT, Z_DIVISAO + 0.01)
    reforco = (volume_interno(-0.01) - dentro) ^ limite(Z_DIVISAO, ALTURA - TETO + 0.01)
    return aba + reforco


def frisos_trava(r):
    z = Z_DIVISAO - ABA_ALT / 2
    out = []
    for xc, meia_larg, comp in ((COMP_CABO + COMP_CABECA / 2 - 6, LARG_CABECA / 2, 22),
                                (COMP_CABO / 2, LARG_CABO / 2, 22)):
        y = meia_larg - PAREDE - ABA_FOLGA
        for s in (-1, 1):
            out.append(cil_eixo(2 * r, comp, "x", [xc, s * y, z]))
    return _soma(out)


# ============================================================ furações
def furo_usb():
    return caixa(X_PAREDE_PONTA - 0.5, COMP_TOTAL + 1,
                 Y_USB - USB_FURO_L / 2, Y_USB + USB_FURO_L / 2,
                 Z_USB - USB_FURO_A / 2, Z_USB + USB_FURO_A / 2)


def furos_ventilacao():
    out = []
    xa, xb = X_ANT + 6, X_EIXO - R_TUBO_LENTE - 4
    xs = np.arange(xa, xb, VENT_PASSO)
    # entrada: duas fileiras nas laterais da cabeça, embaixo (só atravessam a parede)
    for z in (FUNDO + 4.0, FUNDO + 4.0 + VENT_PASSO):
        for x in xs:
            for s in (-1, 1):
                out.append(cil_eixo(VENT_D, PAREDE + 2, "y", [x, s * (LARG_CABECA / 2 - PAREDE / 2), z]))
    # saída: grade no teto, sobre a placa
    for x in np.arange(X_ANT + 8, X_USB - 6, VENT_PASSO):
        for y in np.arange(Y_B - ESP_L / 2 + 6, Y_B + ESP_L / 2 - 5.9, VENT_PASSO):
            out.append(cil(VENT_D, ALTURA - TETO - 1, ALTURA + 1, x, y))
    return _soma(out)


def furo_botao():
    return cil(BOTAO_D, ALTURA - TETO - 1, ALTURA + 1, BOTAO_X, 0)


# ============================================================ montagem
def gerar():
    casca = volume_externo() - volume_interno()
    abaixo = caixa(-5, COMP_TOTAL + 5, -50, 50, -5, Z_DIVISAO)
    acima = caixa(-5, COMP_TOTAL + 5, -50, 50, Z_DIVISAO, ALTURA + 5)

    berco, nervuras, travas = berco_esp()
    base = (casca + bloco_camara() + tubo_lente() + tubos_led() + berco + nervuras + travas) ^ abaixo
    base = (base - furo_usb() - furos_ventilacao() - furos_led() - furo_lente() - camara()
            - frisos_trava(TRAVA_R + 0.1))
    tampa = (casca ^ acima) + aba_tampa() + frisos_trava(TRAVA_R) + pinos_tampa()
    tampa = tampa - furo_usb() - furos_ventilacao() - furo_botao()
    return base, tampa, anel_camera(), nervuras, travas


# ============================================================ modelos para conferência
def modelo_esp(alt_extra=0.0):
    """Volume da ESP32-CAM na posição de uso. alt_extra > 0 estica tudo para cima
    (caminho da placa ao ser colocada de cima para baixo)."""
    z_sobe = lambda z: z + alt_extra
    pecas = {
        "placa": caixa_uv(0, ESP_C, 0, ESP_L, Z_PCB, z_sobe(Z_PCB2)),
        "corpo da câmera": caixa(X_EIXO - CAM_CORPO_L / 2, X_EIXO + CAM_CORPO_L / 2,
                                 -CAM_CORPO_L / 2, CAM_CORPO_L / 2, Z_PCB - CAM_CORPO_A, z_sobe(Z_PCB)),
        "parte redonda da câmera": cil(CAM_TUBO_D, Z_CAM, z_sobe(Z_PCB - CAM_CORPO_A + 0.01), X_EIXO, 0),
        "conector USB-C": caixa(X_USB - USB_C + USB_SALIENCIA, X_USB + USB_SALIENCIA,
                                Y_USB - USB_L / 2, Y_USB + USB_L / 2, Z_PCB2, z_sobe(Z_PCB2 + USB_A)),
        "barras de pinos": (caixa_uv(PINO_U0 - 1.27, PINO_U1 + 1.27, PINO_V - 1.27, PINO_V + 1.27,
                                     Z_PCB - PINO_PONTA_TRAS, z_sobe(Z_PINOS)) +
                            caixa_uv(PINO_U0 - 1.27, PINO_U1 + 1.27, ESP_L - PINO_V - 1.27,
                                     ESP_L - PINO_V + 1.27, Z_PCB - PINO_PONTA_TRAS, z_sobe(Z_PINOS))),
        # componentes baixos dos dois lados (tudo menos as quinas)
        "componentes lado câmera": (caixa_uv(2.6, ESP_C - 2.6, 0.0, ESP_L, Z_PCB - 1.5, z_sobe(Z_PCB)) +
                                    caixa_uv(0.0, ESP_C, 2.6, ESP_L - 2.6, Z_PCB - 1.5, z_sobe(Z_PCB))),
        "componentes lado USB": (caixa_uv(3.6, ESP_C - 3.6, 0.8, ESP_L - 0.8, Z_PCB2, z_sobe(Z_PCB2 + 3.0)) +
                                 caixa_uv(0.8, ESP_C - 0.8, 3.6, ESP_L - 3.6, Z_PCB2, z_sobe(Z_PCB2 + 3.0))),
    }
    return pecas


def para_trimesh(m):
    mesh = m.to_mesh()
    return trimesh.Trimesh(np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts))


def vol(m):
    return 0.0 if m.is_empty() else m.volume()


def conferir(base, tampa, anel, nervuras, travas):
    """Confere encaixes e caminhos de montagem. Devolve a lista de problemas."""
    problemas = []

    def checa(nome, a, b, limite=0.01):
        v = vol(a ^ b)
        ok = v <= limite
        print(f"  [{'ok' if ok else 'ERRO'}] {nome}: sobreposição {v:.3f} mm3")
        if not ok:
            problemas.append(nome)

    print("\nConferência de colisões (peças montadas):")
    esp = modelo_esp()
    base_fixa = base - nervuras - travas          # sem as partes que cedem (nervuras e travas)
    for nome, m in esp.items():
        checa(f"base x {nome}", base - nervuras, m)
        checa(f"tampa x {nome}", tampa, m)
        checa(f"anel x {nome}", anel, m)
    lente = lente_solida()
    leds = _soma([cil(5.0, Z_LED_PONTA, Z_LED_ABA, x, y) + cil(5.8, Z_LED_ABA, Z_LED_ABA + 1.0, x, y)
                  for x, y in pos_leds()])
    checa("base x lente", base, lente)
    checa("anel x lente", anel, lente)
    checa("base x LEDs", base, leds)
    checa("anel x LEDs", anel, leds)
    checa("base x tampa", base, tampa)
    checa("base x anel (sem as nervuras de aperto)", base, anel_camera(nervuras=False))
    v_aperto = vol(base ^ anel)
    print(f"  [info] aperto das nervuras do anel no tubo: {v_aperto:.3f} mm3 (esperado > 0)")
    # a lente fica presa: o apoio embaixo e o anel em cima encostam nela
    toque_apoio = vol(base ^ lente.translate([0, 0, -0.1]))
    toque_anel = vol(anel ^ lente.translate([0, 0, 0.1]))
    for nome, v in (("lente assenta no apoio", toque_apoio), ("anel encosta na lente", toque_anel)):
        print(f"  [{'ok' if v > 0 else 'ERRO'}] {nome}")
        if v <= 0:
            problemas.append(nome)

    print("\nLuz e visão (câmara de luz entre a lente e a pele):")
    for i, (x, y) in enumerate(pos_leds()):
        checa(f"LED {i + 1} ilumina a pele sem obstáculo", base, cil(5.0, -1, Z_LED_PONTA, x, y))
    checa("câmera vê a pele pela lente sem obstáculo", base, cil(2 * R_APOIO - 0.2, -1, Z_TETO_CAV, X_EIXO, 0))

    print("\nCaminhos de montagem (tudo entra de cima para baixo):")
    checa("lente descendo até o lugar", base, Manifold.batch_hull([lente, lente.translate([0, 0, ALTURA])]))
    checa("anel descendo até o lugar", base,
          cil(2 * (R_FURO_LENTE - ANEL_FOLGA), Z_ANEL_BASE, ALTURA + 10, X_EIXO, 0))
    for i, (x, y) in enumerate(pos_leds()):
        caminho = cil(5.0, Z_LED_PONTA, ALTURA + 10, x, y) + cil(5.8, Z_LED_ABA, ALTURA + 10, x, y)
        checa(f"LED {i + 1} descendo até o lugar", base, caminho)
    for nome, m in modelo_esp(alt_extra=40).items():
        checa(f"ESP descendo: {nome} (sem as travas e nervuras, que cedem)", base_fixa, m)
    for dz in (0.5, 2, 5, 10, 20):
        checa(f"tampa descendo (a {dz} mm do fim, sem os frisos)",
              base, (tampa - frisos_trava(TRAVA_R + 0.3)).translate([0, 0, dz]))

    print("\nCabo USB-C (plugue com capa de 12,2 x 6,6 mm):")
    plugue = caixa(X_USB + USB_SALIENCIA, COMP_TOTAL + 30, Y_USB - 6.1, Y_USB + 6.1, Z_USB - 3.3, Z_USB + 3.3)
    checa("base x capa do plugue", base, plugue)
    checa("tampa x capa do plugue", tampa, plugue)
    prof = COMP_TOTAL - (X_USB + USB_SALIENCIA)
    print(f"  [info] a boca do conector fica {prof:.1f} mm para dentro da face externa")

    print("\nFixação da placa:")
    f = FOLGA_PLACA
    placa = esp["placa"].translate([f, -f, 0])     # já empurrada pelas nervuras
    aperto = vol(nervuras ^ placa)
    print(f"  [{'ok' if aperto > 0 else 'ERRO'}] nervuras apertando a placa ({aperto:.3f} mm3 de aperto)")
    if aperto <= 0:
        problemas.append("nervuras sem aperto")
    testes = (
        ("para baixo (apoios)", base_fixa, [0, 0, -0.05]),
        ("puxando o cabo (+X, parede do USB)", base_fixa, [0.05, 0, 0]),
        ("empurrando o cabo (-X, nervuras)", nervuras, [-0.05, 0, 0]),
        ("empurrando o cabo (-X, batente da antena)", base_fixa, [-(FOLGA_NERV + f + 0.05), 0, 0]),
        ("para o lado -Y (guias)", base_fixa, [0, -0.05, 0]),
        ("para o lado +Y (nervuras)", nervuras, [0, 0.05, 0]),
        ("para o lado +Y (guias)", base_fixa, [0, FOLGA_NERV + f + 0.05, 0]),
        ("para cima sem a tampa (travas)", travas, [0, 0, 0.15]),
        ("para cima com a tampa (pinos da tampa)", tampa, [0, 0, FOLGA_PINO_TAMPA + 0.05]),
    )
    for nome, alvo, d in testes:
        ok = vol(alvo ^ placa.translate(d)) > 0
        print(f"  [{'ok' if ok else 'ERRO'}] {nome}: {'bloqueada' if ok else 'LIVRE'}")
        if not ok:
            problemas.append(f"fixação {nome}")
    cam = esp["parte redonda da câmera"].translate([f, -f, 0])
    m = ANEL_FOLGA_CAM + FOLGA_PLACA + 0.05
    for nome, d in (("+X", [m, 0, 0]), ("-X", [-m, 0, 0]), ("+Y", [0, m, 0]), ("-Y", [0, -m, 0])):
        ok = vol(anel ^ cam.translate(d)) > 0
        print(f"  [{'ok' if ok else 'ERRO'}] parte redonda da câmera presa no anel ({nome})")
        if not ok:
            problemas.append(f"câmera no anel {nome}")
    return problemas


def main(pasta):
    base, tampa, anel, nervuras, travas = gerar()
    tb, tt, ta = para_trimesh(base), para_trimesh(tampa), para_trimesh(anel)

    tb.export(os.path.join(pasta, "dermatoscopio_esp32_base.stl"))
    tp = tt.copy()   # tampa virada: topo na mesa
    tp.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
    tp.apply_translation(-tp.bounds[0])
    tp.export(os.path.join(pasta, "dermatoscopio_esp32_tampa.stl"))
    tap = ta.copy()  # anel: virado, face reta (do lado da câmera) na mesa
    tap.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0]))
    tap.apply_translation(-tap.bounds[0])
    tap.export(os.path.join(pasta, "dermatoscopio_esp32_anel_camera.stl"))
    trimesh.util.concatenate([tb, tt, ta]).export(os.path.join(pasta, "dermatoscopio_esp32_montado.stl"))

    print(f"Tamanho total: {COMP_TOTAL:.1f} x {LARG_CABECA:.1f} x {ALTURA:.1f} mm")
    print(f"Base com {Z_DIVISAO:.1f} mm de altura, tampa com {ALTURA - Z_DIVISAO:.1f} mm")
    print(f"Centro da lente a {DIST_EIXO_PONTA:.1f} mm da ponta")
    print(f"Lente: raio das faces {LENTE_R:.2f} mm; de Z={Z_LB:.1f} (ponto mais baixo, distância até a pele) "
          f"a {Z_LT:.1f}; borda de Z={Z_LC - LENTE_E_BORDA / 2:.1f} a {Z_LC + LENTE_E_BORDA / 2:.1f}")
    print(f"Apoio da lente: furo de {2 * R_APOIO:.1f} mm com topo em Z={Z_APOIO:.2f}; "
          f"câmara de luz de Z=0 a {Z_TETO_CAV:.2f} ({2 * R_CAV:.0f} mm, corta reto na parede da ponta)")
    print(f"LEDs: ponta em Z={Z_LED_PONTA:.2f} ({Z_LED_PONTA:.1f} mm da pele), aba em Z={Z_LED_ABA:.2f}, "
          f"a {np.hypot(LED_DX, LED_DY):.1f} mm do centro da lente")
    print(f"Ponta da câmera em Z={Z_CAM:.1f}; placa de Z={Z_PCB:.1f} a {Z_PCB2:.1f}; pinos até Z={Z_PINOS:.1f}")
    print(f"Anel da câmera: {2 * (R_FURO_LENTE - ANEL_FOLGA):.1f} mm por fora, "
          f"{CAM_TUBO_D + 2 * ANEL_FOLGA_CAM:.1f} mm por dentro, de Z={Z_ANEL_BASE:.1f} a {Z_ANEL_TOPO:.1f}")
    corpos_ok = True
    for nome, t, m in (("base", tb, base), ("tampa", tt, tampa), ("anel", ta, anel)):
        n_corpos = len(m.decompose())
        corpos_ok &= n_corpos == 1 and t.is_watertight
        print(f"{nome}: sólido fechado={t.is_watertight}  peças soltas={n_corpos - 1}  "
              f"volume={t.volume / 1000:.1f} cm3")

    problemas = conferir(base, tampa, anel, nervuras, travas)
    if not corpos_ok:
        problemas.append("alguma peça não é um sólido único")
    print("\nRESULTADO:", "tudo certo" if not problemas else f"{len(problemas)} problema(s): {problemas}")
    return base, tampa, anel


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
