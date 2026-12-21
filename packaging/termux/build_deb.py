"""Gera um .deb válido de Termux sem dpkg-deb (que não existe no Windows).

Formato Debian: arquivo 'ar' com três membros, nesta ordem:
    debian-binary    -> "2.0\n"
    control.tar.gz   -> DEBIAN/control, postinst, prerm, md5sums
    data.tar.gz      -> sistema de arquivos do pacote (caminhos a partir de /)

Detalhes que quebram o pacote se ficarem errados:
- scripts em CRLF fazem o Termux falhar com "bad interpreter" -> normalizamos p/ LF;
- postinst/prerm precisam de modo 755;
- o cabeçalho 'ar' exige tamanho em decimal e preenchimento par.
"""
import gzip
import hashlib
import io
import os
import tarfile
import time

RAIZ = os.path.dirname(os.path.abspath(__file__))
PKG = 'stalker-pro'
VERSAO = '0.1.0'
ARQ_META = int(os.environ.get('PKG_MTIME', '1700000000'))
SAIDA = os.path.join(RAIZ, f'{PKG}_{VERSAO}_all.deb')

# (caminho no pacote, caminho local, modo)
ARQUIVOS = [
    ('data/data/com.termux/files/usr/bin/stalker-pro', 'data/data/com.termux/files/usr/bin/stalker-pro', 0o755),
    ('data/data/com.termux/files/usr/bin/stalker-pro-stop', 'data/data/com.termux/files/usr/bin/stalker-pro-stop', 0o755),
    ('data/data/com.termux/files/usr/share/doc/stalker-pro/README', 'data/data/com.termux/files/usr/share/doc/stalker-pro/README', 0o644),
]
SCRIPTS = [('postinst', 0o755), ('prerm', 0o755)]
CONTROL = [('control', 0o644)]


def ler_lf(caminho):
    """Lê normalizando CRLF -> LF (Termux/bash morre com CRLF)."""
    with open(caminho, 'rb') as f:
        return f.read().replace(b'\r\n', b'\n')


def adicionar(tar, nome_no_pacote, dados, modo):
    info = tarfile.TarInfo(name=nome_no_pacote)
    info.size = len(dados)
    info.mode = modo
    info.uid = info.gid = 0
    info.uname = info.gname = 'root'
    info.mtime = ARQ_META
    tar.addfile(info, io.BytesIO(dados))


def tar_gz(membros):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.GNU_FORMAT) as tar:
        for nome, dados, modo in membros:
            adicionar(tar, nome, dados, modo)
    return gzip.compress(buf.getvalue(), mtime=ARQ_META)


def membro_ar(nome, dados):
    if len(nome) > 16:
        raise ValueError(f'nome longo demais para ar: {nome}')
    cabecalho = (
        f'{nome:<16}{ARQ_META:<12}{0:<6}{0:<6}{0o100644:<8o}{len(dados):<10}`\n'
    ).encode('ascii')
    corpo = dados + (b'\n' if len(dados) % 2 else b'')
    return cabecalho + corpo


def main():
    # --- md5sums dos arquivos de dados ---
    md5s = []
    for no_pacote, local, _modo in ARQUIVOS:
        dados = ler_lf(os.path.join(RAIZ, local))
        md5s.append(f'{hashlib.md5(dados).hexdigest()}  {no_pacote}')
    md5sums = ('\n'.join(md5s) + '\n').encode()

    # --- control.tar.gz ---
    control_membros = []
    for nome, modo in CONTROL:
        control_membros.append(('./' + nome, ler_lf(os.path.join(RAIZ, 'DEBIAN', nome)), modo))
    for nome, modo in SCRIPTS:
        control_membros.append(('./' + nome, ler_lf(os.path.join(RAIZ, 'DEBIAN', nome)), modo))
    control_membros.append(('./md5sums', md5sums, 0o644))

    # --- data.tar.gz ---
    data_membros = []
    for no_pacote, local, modo in ARQUIVOS:
        data_membros.append(('./' + no_pacote, ler_lf(os.path.join(RAIZ, local)), modo))

    corpo = (
        b'!<arch>\n'
        + membro_ar('debian-binary', b'2.0\n')
        + membro_ar('control.tar.gz', tar_gz(control_membros))
        + membro_ar('data.tar.gz', tar_gz(data_membros))
    )
    with open(SAIDA, 'wb') as f:
        f.write(corpo)

    print(f'gerado: {SAIDA}')
    print(f'tamanho: {len(corpo)} bytes')
    print(f'sha256: {hashlib.sha256(corpo).hexdigest()}')


if __name__ == '__main__':
    main()
