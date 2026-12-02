"""ARES-DEP-003 (PLAN-007 T1): cadeia de suprimentos da API.

`requirements.txt` fixa só os pins diretos. As transitivas eram resolvidas em cada instalação, sem fixação.
`requirements-lock.txt` fixa (==) tudo que a produção instala a partir de `requirements.txt` (extras incluídos).

Estes testes usam só a biblioteca padrão e o `packaging` (que já vem com o pytest; nenhuma dependência nova).
Os pins vêm de `importlib.metadata` (só lê METADATA; não chama o pip, não usa a rede, não constrói nada).
"""
from __future__ import annotations

import importlib.metadata as md
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from packaging.requirements import Requirement

API = Path(__file__).resolve().parent.parent
REQUIREMENTS = API / "requirements.txt"
LOCKFILE = API / "requirements-lock.txt"

# Ferramentas de bootstrap do ambiente: não são dependência de produção e não entram no lockfile.
BOOTSTRAP = {"pip", "setuptools", "wheel", "distribute", "pkg-resources"}
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9][A-Za-z0-9.!+_-]*)$")
_LINUX = {"sys_platform": "linux", "os_name": "posix", "platform_system": "Linux", "platform_machine": "x86_64"}
NAO_FIXADA = re.compile(r"^#\s*NAO-FIXADA[^:]*:\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _canon(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome).lower()


def _linhas_de_requisitos(caminho: Path) -> list[str]:
    saida = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.split(" #")[0].strip()
        if linha and not linha.startswith(("#", "-")):
            saida.append(linha)
    return saida


def _pins_do_lockfile() -> dict[str, str]:
    """nome canônico -> versão, a partir das linhas que não são comentário."""
    if not LOCKFILE.is_file():
        pytest.fail(f"{LOCKFILE.name} não existe: as dependências transitivas da API não estão fixadas (ARES-DEP-003)")
    pins: dict[str, str] = {}
    for linha in LOCKFILE.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        m = PIN.match(linha)
        assert m, f"linha do lockfile que não é um pin exato nome==versão: {linha!r}"
        pins[_canon(m.group(1))] = m.group(2)
    return pins


def _nao_fixadas_do_cabecalho() -> set[str]:
    if not LOCKFILE.is_file():
        pytest.fail(f"{LOCKFILE.name} não existe")
    achadas = set()
    for linha in LOCKFILE.read_text(encoding="utf-8").splitlines():
        m = NAO_FIXADA.match(linha.strip())
        if m:
            achadas.add(_canon(m.group(1)))
    return achadas


def _fechamento_de_producao() -> tuple[dict[str, str], dict[str, str]]:
    """Percorre o grafo Requires-Dist a partir de requirements.txt, só pelos metadados instalados.

    Devolve (instalados: nome -> versão, puladas: nome -> marcador falso nesta plataforma e sem instalação)."""
    instalados: dict[str, str] = {}
    extras_vistos: dict[str, set[str]] = {}
    puladas: dict[str, str] = {}
    fila: list[tuple[Requirement, str | None]] = [(Requirement(r), None) for r in _linhas_de_requisitos(REQUIREMENTS)]
    while fila:
        req, pai_extras = fila.pop()
        nome = _canon(req.name)
        # O marcador de um filho vale se for verdadeiro para algum dos extras pedidos ao pai (ou sem extra).
        extras_do_pai = pai_extras.split(",") if pai_extras else [""]
        if req.marker is not None and not any(req.marker.evaluate({"extra": e}) for e in extras_do_pai):
            # "Outra plataforma" = falso aqui e verdadeiro num Linux hipotético (ex.: uvloop). Extra opcional não pedido
            # e dependência de Python antigo (falso também em Linux) não contam.
            if nome not in instalados and any(req.marker.evaluate({"extra": e, **_LINUX}) for e in extras_do_pai):
                puladas[nome] = str(req.marker)
            continue
        puladas.pop(nome, None)
        try:
            dist = md.distribution(req.name)
        except md.PackageNotFoundError:
            pytest.fail(f"{req.name} é exigido (marcador verdadeiro) e não está instalado: o ambiente não fecha o grafo")
        instalados[nome] = dist.version
        pedidos = {_canon(e) for e in req.extras}
        novos = pedidos - extras_vistos.get(nome, set())
        primeira_vez = nome not in extras_vistos
        if not primeira_vez and not novos:
            continue
        extras_vistos.setdefault(nome, set()).update(pedidos)
        todos = ",".join(sorted(extras_vistos[nome]))
        for linha in dist.requires or []:
            filho = Requirement(linha)
            fila.append((filho, todos))
    return instalados, puladas


def test_lockfile_existe_e_so_tem_pins_exatos():
    pins = _pins_do_lockfile()
    assert pins, "lockfile vazio"
    texto = LOCKFILE.read_text(encoding="utf-8").lower()
    for proibido in ("--index-url", "--extra-index-url", "--find-links", "git+", "http://", "https://", " @ "):
        # só vale para linhas de pin: o cabeçalho pode citar o assunto em comentário
        for linha in texto.splitlines():
            if linha.strip().startswith("#"):
                continue
            assert proibido not in linha, f"{proibido!r} não pode aparecer em linha de pin: {linha!r}"
    for linha in texto.splitlines():
        assert not linha.strip().startswith(("-e ", "-r ", "-c ", "--")), f"opção não permitida no lockfile: {linha!r}"


def test_lockfile_contem_os_pins_diretos_com_a_mesma_versao():
    pins = _pins_do_lockfile()
    diretos = _linhas_de_requisitos(REQUIREMENTS)
    assert diretos, "requirements.txt sem dependências?"
    for linha in diretos:
        req = Requirement(linha)
        especificadores = list(req.specifier)
        assert len(especificadores) == 1 and especificadores[0].operator == "==", f"{linha}: pin direto precisa ser =="
        nome = _canon(req.name)
        assert nome in pins, f"{req.name} (pin direto) falta no lockfile"
        assert pins[nome] == especificadores[0].version, (
            f"{req.name}: requirements.txt diz {especificadores[0].version}, lockfile diz {pins[nome]}"
        )


def test_lockfile_bate_com_as_versoes_instaladas():
    """Detecta drift: o lockfile precisa ser o retrato do ambiente em que os testes rodam."""
    pins = _pins_do_lockfile()
    for nome, versao in pins.items():
        try:
            instalada = md.version(nome)
        except md.PackageNotFoundError:
            pytest.fail(f"{nome}=={versao} está no lockfile e não está instalado")
        assert instalada == versao, f"{nome}: lockfile {versao}, instalado {instalada} (drift)"


def test_lockfile_fecha_o_grafo_de_producao():
    """Todo Requires-Dist alcançável (marcador verdadeiro aqui, extras pedidos) está no lockfile; o que o
    marcador exclui nesta plataforma só vale se estiver declarado no cabeçalho como NAO-FIXADA."""
    pins = _pins_do_lockfile()
    instalados, puladas = _fechamento_de_producao()
    faltando = sorted(set(instalados) - set(pins))
    assert not faltando, f"dependências de produção sem pin no lockfile: {faltando}"
    nao_fixadas = _nao_fixadas_do_cabecalho()
    sem_declaracao = sorted(set(puladas) - nao_fixadas - set(pins))
    assert not sem_declaracao, f"dependências de outra plataforma sem declaração NAO-FIXADA no cabeçalho: {sem_declaracao}"
    contraditorias = sorted(nao_fixadas & set(pins))
    assert not contraditorias, f"declaradas NAO-FIXADA e fixadas ao mesmo tempo: {contraditorias}"


def test_lockfile_nao_tem_pacotes_so_de_desenvolvimento():
    """pytest e as transitivas dele (requirements-dev.txt) não entram no lockfile de produção."""
    pins = _pins_do_lockfile()
    instalados, _ = _fechamento_de_producao()
    de_mais = sorted(set(pins) - set(instalados))
    assert not de_mais, f"pacotes no lockfile que a produção não instala a partir de requirements.txt: {de_mais}"
    assert "pytest" not in pins


def test_lockfile_nao_fixa_ferramentas_de_bootstrap():
    pins = _pins_do_lockfile()
    assert not (BOOTSTRAP & set(pins)), f"ferramentas de bootstrap no lockfile: {sorted(BOOTSTRAP & set(pins))}"


def test_api_em_execucao_nao_carrega_pip_nem_setuptools(tmp_path):
    """Prova de alcance (ARES-DEP-006): subir a aplicação FastAPI num processo novo NÃO importa pip, setuptools
    nem pkg_resources. As vulnerabilidades desses pacotes (ferramentas de instalação) não ficam no caminho de
    execução da API. O `_distutils_hack` (carregado pelo distutils-precedence.pth do setuptools) é só informado."""
    codigo = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(API)!r})\n"
        "from app.main import create_app\n"
        "create_app()\n"
        "alvo = ('pip', 'setuptools', 'pkg_resources', 'distutils', '_distutils_hack')\n"
        "carregados = sorted(m for m in sys.modules if m.split('.')[0] in alvo)\n"
        "print(json.dumps({'carregados': carregados}))\n"
    )
    env = dict(os.environ)
    env.update({
        "ASAAS_SIM_ENABLED": "true",
        "ORBITA_ENV": "development",
        "DATABASE_PATH": str(tmp_path / "alcance.db"),
    })
    # cwd fora de api/: o pydantic-settings procura .env no diretório corrente (a LGPD proíbe ler o real).
    proc = subprocess.run(
        [sys.executable, "-I", "-c", codigo], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, f"a aplicação não subiu no subprocesso:\n{proc.stderr[-2000:]}"
    carregados = json.loads(proc.stdout.strip().splitlines()[-1])["carregados"]
    print(f"INFO módulos de instalação/empacotamento carregados no subprocesso: {carregados}")
    proibidos = [m for m in carregados if m.split(".")[0] in {"pip", "setuptools", "pkg_resources"}]
    assert not proibidos, f"a API em execução carregou ferramentas de instalação: {proibidos}"
