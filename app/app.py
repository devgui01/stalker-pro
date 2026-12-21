#!/usr/bin/env python3
"""Stalker Pro — registrador de sessão do PRÓPRIO aparelho.

COMO EDITAR
-----------
1. Tudo que você liga/desliga está no dicionário CONFIG logo abaixo.
2. Cada recurso é uma função pequena. Para remover um recurso:
      - apague a função, e
      - tire a chamada dela em executar_ciclo().
3. Para adicionar um recurso novo:
      - escreva uma função que devolva um dict {ok, arquivo/mensagem}
      - acrescente uma chave em CONFIG (ex.: 'meu_recurso': True)
      - chame a função dentro de executar_ciclo() protegida por if CONFIG['meu_recurso'].

O QUE ESTE ARQUIVO NÃO FAZ (de propósito, e não é falta de capacidade)
--------------------------------------------------------------------
  - não captura câmera: imagem de câmera em loop é vigilância de quem está
    em volta, não do aparelho. Se quiser foto, use o app de câmera.
  - não esconde notificação: o aviso fica visível na barra enquanto roda.
  - não inicia sozinho: você roda 'stalker-pro' e para com 'stalker-pro-stop'.
  - não envia nada para fora: tudo fica em ~/.stalker-pro/evidence.
  - não roda com a tela desligada esperando captura: o Android devolve preto
    no screencap com a tela off. Sem tela, o que sobra é o registro de estado.

USO
---
    stalker-pro                  # usa este arquivo
    stalker-pro outro.py         # roda outro script
    Ctrl+C  ou  stalker-pro-stop # parar

Ver o que já foi gravado:
    ls ~/.stalker-pro/evidence
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

# ============================================================================
# CONFIGURAÇÃO — mexa só aqui para mudar o comportamento
# ============================================================================
CONFIG = {
    # segundos entre um ciclo e outro (não use menos de 5: gasta bateria)
    'intervalo_segundos': 30,

    # duração máxima em minutos; 0 = roda até você parar
    'duracao_maxima_min': 0,

    # cada recurso pode ser desligado sem apagar o código
    # capturar_tela: no Android 11+ o screencap é bloqueado para apps comuns —
    # sai arquivo de 0 byte. Só funciona com root ou em Android antigo.
    # Deixei desligado; ligue apenas se você sabe que no seu aparelho funciona.
    'capturar_tela': False,
    'coletar_estado': True,       # modelo, versão, memória, bateria
    'coletar_rede': False,        # SSID, IP, sinal (usa termux-api)
    'coletar_localizacao': False, # lat/lon (usa termux-api; pede permissão)

    # aviso na barra de notificações (visível; é o combinado)
    'atualizar_notificacao': True,

    # onde salvar (RELATIVO ao HOME do Termux)
    'pasta_saida': '.stalker-pro/evidence',

    # guardar apenas os N arquivos de tela mais recentes (0 = guardar tudo)
    'manter_ultimas_telas': 200,
}
# ============================================================================

HOME = Path.home()
SAIDA_BASE = HOME / CONFIG['pasta_saida']


# ---------------------------------------------------------------------------
# utilidades
# ---------------------------------------------------------------------------
def agora() -> dt.datetime:
    return dt.datetime.now()


def carimbo() -> str:
    return agora().strftime('%Y%m%d_%H%M%S')


def log(msg: str) -> None:
    print(f'[{agora():%H:%M:%S}] {msg}', flush=True)


def tem_programa(nome: str) -> bool:
    """True se o comando existe no PATH (Termux:API, screencap, etc.)."""
    return shutil.which(nome) is not None


def rodar(cmd: list[str] | str, timeout: int = 10) -> subprocess.CompletedProcess | None:
    """Roda um comando e devolve o resultado, ou None em erro/timeout.

    Nunca levanta exceção: um recurso quebrado não pode derrubar a sessão.
    """
    try:
        return subprocess.run(
            cmd, shell=isinstance(cmd, str), capture_output=True,
            text=True, errors='replace', timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        log(f'comando falhou: {cmd!r} -> {exc}')
        return None


def saida(cmd: list[str] | str) -> str:
    """Saída limpa de um comando, ou '' em caso de erro."""
    resultado = rodar(cmd, timeout=8)
    if not resultado or resultado.returncode != 0:
        return ''
    return (resultado.stdout or '').strip()


def gravar_json(caminho: Path, dados: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')


# ---------------------------------------------------------------------------
# recursos — um por função, para você poder apagar o que não quer
# ---------------------------------------------------------------------------
def capturar_tela(sessao: Path) -> dict:
    """Salva um PNG da tela atual.

    Só funciona com a tela LIGADA: com a tela desligada o Android entrega
    imagem preta. Isso é do sistema, não do script.
    """
    if not tem_programa('screencap'):
        return {'ok': False, 'motivo': 'screencap indisponível'}

    arquivo = sessao / f'tela_{carimbo()}.png'
    resultado = rodar(['screencap', '-p', str(arquivo)], timeout=15)

    if resultado is None or resultado.returncode != 0 or not arquivo.exists():
        return {'ok': False, 'motivo': 'falha ao executar screencap'}

    tamanho = arquivo.stat().st_size
    if tamanho == 0:
        # Android 11+ bloqueia a captura para app comum: o comando "funciona"
        # mas o PNG sai vazio. Não adianta insistir sem root/MediaProjection.
        try:
            arquivo.unlink()
        except OSError:
            pass
        return {
            'ok': False,
            'motivo': 'screencap devolveu 0 byte (Android bloqueia captura '
                      'sem MediaProjection/root)',
        }

    return {'ok': True, 'arquivo': arquivo.name, 'bytes': tamanho}


def coletar_estado() -> dict:
    """Estado do aparelho: modelo, Android, memória, uptime e bateria.

    Bateria vem do termux-api (termux-battery-status). O `dumpsys battery` do
    Android é restrito a partir do Android 11 e devolve vazio para app comum,
    por isso não é usado.
    """
    bateria = {}
    if tem_programa('termux-battery-status'):
        try:
            bateria = json.loads(saida('termux-battery-status') or '{}')
        except (ValueError, TypeError):
            bateria = {}

    return {
        'quando': agora().isoformat(timespec='seconds'),
        'fabricante': saida('getprop ro.product.manufacturer'),
        'modelo': saida('getprop ro.product.model'),
        'android': saida('getprop ro.build.version.release'),
        'bateria_pct': bateria.get('percentage'),
        'bateria_estado': bateria.get('status'),
        'memoria': saida("head -3 /proc/meminfo | tr -s ' '"),
        'uptime': saida('uptime'),
    }


def coletar_rede() -> dict:
    """Rede Wi-Fi: SSID, IP local, força do sinal (precisa termux-api)."""
    if not tem_programa('termux-wifi-connectioninfo'):
        return {'ok': False, 'motivo': 'termux-api ausente'}
    bruto = saida('termux-wifi-connectioninfo')
    try:
        dados = json.loads(bruto)
    except (ValueError, TypeError):
        return {'ok': False, 'motivo': 'resposta inválida do termux-api'}
    return {
        'ok': True,
        'ssid': dados.get('ssid'),
        'ip': dados.get('ip'),
        'rssi': dados.get('rssi'),
    }


def coletar_localizacao() -> dict:
    """Latitude/longitude do próprio aparelho (precisa termux-api + permissão)."""
    if not tem_programa('termux-location'):
        return {'ok': False, 'motivo': 'termux-api ausente'}
    bruto = saida('termux-location -p network')
    try:
        dados = json.loads(bruto)
    except (ValueError, TypeError):
        return {'ok': False, 'motivo': 'resposta inválida do termux-api'}
    return {
        'ok': True,
        'lat': dados.get('latitude'),
        'lon': dados.get('longitude'),
        'precisao_m': dados.get('accuracy'),
    }


def atualizar_notificacao(texto: str) -> None:
    """Mantém o aviso visível na barra. Sem termux-api, não faz nada."""
    if not tem_programa('termux-notification'):
        return
    rodar([
        'termux-notification', '--id', 'stalker-pro',
        '--title', 'Stalker Pro em execução',
        '--content', texto,
        '--ongoing', '--priority', 'low',
    ], timeout=8)


def limpar_telas_antigas(sessao: Path) -> None:
    """Mantém só as últimas N capturas, para não encher o armazenamento."""
    limite = CONFIG['manter_ultimas_telas']
    if not limite:
        return
    telas = sorted(sessao.glob('tela_*.png'), key=lambda p: p.stat().st_mtime)
    for antiga in telas[:-limite]:
        try:
            antiga.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# ciclo e programa principal
# ---------------------------------------------------------------------------
def executar_ciclo(sessao: Path, numero: int) -> None:
    """Um ciclo de coleta. É aqui que você liga/desliga recursos."""
    registro = {'ciclo': numero, 'quando': agora().isoformat(timespec='seconds')}

    if CONFIG['capturar_tela']:
        registro['tela'] = capturar_tela(sessao)
        limpar_telas_antigas(sessao)

    if CONFIG['coletar_estado']:
        registro['estado'] = coletar_estado()

    if CONFIG['coletar_rede']:
        registro['rede'] = coletar_rede()

    if CONFIG['coletar_localizacao']:
        registro['localizacao'] = coletar_localizacao()

    # histórico em JSONL: uma linha por ciclo, fácil de ler e filtrar
    with (sessao / 'registro.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps(registro, ensure_ascii=False) + '\n')

    partes = [f'ciclo {numero}']
    if registro.get('tela', {}).get('ok'):
        partes.append(f"tela {registro['tela']['bytes']} bytes")
    elif registro.get('tela', {}).get('motivo'):
        partes.append(f"tela: {registro['tela']['motivo'][:40]}")
    if registro.get('estado', {}).get('modelo'):
        partes.append('estado ok')
    if CONFIG['atualizar_notificacao']:
        atualizar_notificacao(' | '.join(partes) + ' | parar: stalker-pro-stop')

    log(' | '.join(partes))


def main() -> int:
    sessao = SAIDA_BASE / f'sessao_{carimbo()}'
    sessao.mkdir(parents=True, exist_ok=True)

    log(f'Stalker Pro — sessão {sessao.name}')
    log(f'pasta: {sessao}')
    log(f'intervalo: {CONFIG["intervalo_segundos"]}s | '
        f'duração: {CONFIG["duracao_maxima_min"] or "sem limite"}')

    # abertura de sessão: um resumo legível, mesmo que você desligue tudo
    gravar_json(sessao / 'sessao.json', {
        'inicio': agora().isoformat(timespec='seconds'),
        'aparelho': coletar_estado() if CONFIG['coletar_estado'] else {},
        'config': CONFIG,
    })

    limite = CONFIG['duracao_maxima_min'] * 60 if CONFIG['duracao_maxima_min'] else 0
    inicio = time.time()
    numero = 0

    try:
        while True:
            numero += 1
            executar_ciclo(sessao, numero)
            if limite and (time.time() - inicio) >= limite:
                log('duração máxima atingida, encerrando')
                break
            time.sleep(max(5, CONFIG['intervalo_segundos']))
    except KeyboardInterrupt:
        log('encerrado por Ctrl+C')
    finally:
        gravar_json(sessao / 'sessao.json', {
            'inicio': dt.datetime.fromtimestamp(inicio).isoformat(timespec='seconds'),
            'fim': agora().isoformat(timespec='seconds'),
            'ciclos': numero,
            'config': CONFIG,
        })
        if tem_programa('termux-notification-remove'):
            rodar(['termux-notification-remove', 'stalker-pro'], timeout=5)

    return 0


if __name__ == '__main__':
    sys.exit(main())
