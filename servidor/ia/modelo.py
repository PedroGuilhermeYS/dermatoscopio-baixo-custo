"""A IA entra AQUI. Enquanto isso, o servidor salva as fotos e avisa que falta a IA.

Quando o treinamento terminar:
  1. Coloque os pesos (.pt, .onnx...) em servidor/ia/pesos/
  2. Preencha `carregar` e `analisar` abaixo
  3. Reinicie o servidor

O passo a passo, com exemplo para YOLO em cascata, está em docs/INTEGRAR_IA.md.
"""

from pathlib import Path

from ia.contrato import IANaoInstalada, Resultado

PASTA_PESOS = Path(__file__).resolve().parent / "pesos"


class Modelo:
    def carregar(self) -> None:
        """Roda uma vez, quando o servidor liga. Carregue os pesos aqui."""
        raise IANaoInstalada("A IA ainda está em treinamento.")

    def analisar(self, imagens: list[Path]) -> Resultado:
        """Recebe os caminhos das 5 fotos (em ordem) e devolve um único Resultado."""
        raise IANaoInstalada("A IA ainda está em treinamento.")
