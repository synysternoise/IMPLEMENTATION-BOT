"""Os testes nunca usam a raiz de verdade (raiz padrao ou CICLOPN_RAIZ): la ficam o config, os logs e a memoria do robo
(robo_memoria.json) do PC. Teste de 2026-12-11: os testes do robo gravavam e liam a memoria do robo da raiz real, e uma
linha lembrada de outro teste mudava o resultado (no PC da empresa, apagaria a linha que o robo aprendeu)."""
import os
import tempfile

os.environ["CICLOPN_RAIZ"] = tempfile.mkdtemp(prefix="ciclopn_testes_")
