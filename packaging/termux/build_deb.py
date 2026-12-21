"""Gera um .deb de Termux sem dpkg-deb, no formato canônico do Debian.

O que mudou em relação à primeira versão (que falhou no celular):
1. data.tar.xz / control.tar.xz: mesmo formato dos pacotes oficiais. O apt do
   Termux não localizava o control.tar.gz.
2. ENTRADAS DE DIRETÓRIO no data.tar. O dpkg não cria diretório
   intermediário: sem "./.../usr/share/doc/stalker-pro/", ele falha com
   "unable to create ... (No such file or directory)".
3. LF nos scripts (CRLF quebra o bash do Termux) e modo 755 nos executáveis.
"""
import hashlib
import io
import lzma
import os
import tarfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
PKG = 'stalker-pro'
VERSAO = '0.1.2'
MTIME = int(os.environ.get('PKG_MTIME', '1700000000'))
SAIDA = os.path.join(RAIZ, f'{PKG}_{VERSAO}_all.deb')

ARQUIVOS = [
    ('data/data/com.termux/files/usr/bin/stalker-pro', 0o755),
    ('data/data/com.termux/files/usr/bin/stalker-pro-stop', 0o755),
    ('data/data/com.termux/files/usr/share/doc/stalker-pro/README', 0o644),
]
DIRETORIOS = [
    'data',
    'data/data',
    'data/data/com.termux',
    'data/data/com.termux/files',
    'data/data/com.termux/files/usr',
    'data/data/com.termux/files/usr/bin',
    'data/data/com.termux/files/usr/share',
    'data/data/com.termux/files/usr/share/doc',
    'data/data/com.termux/files/usr/share/doc/stalker-pro',
]
SCRIPTS = [('postinst', 0o755), ('prerm', 0o755)]


def ler_lf(caminho):
    with open(caminho, 'rb') as f:
        return f.read().replace(b'\r\n', b'\n')


def adicionar(tar, nome, dados, modo, eh_dir=False):
    info = tarfile.TarInfo(name=nome)
    info.mode = modo
    info.uid = info.gid = 0
    info.uname = info.gname = 'root'
    info.mtime = MTIME
    if eh_dir:
        info.type = tarfile.DIRTYPE
        info.size = 0
        tar.addfile(info)
    else:
        info.size = len(dados)
        tar.addfile(info, io.BytesIO(dados))


def tar_xz(membros):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w', format=tarfile.GNU_FORMAT) as tar:
        for nome, dados, modo, eh_dir in membros:
            adicionar(tar, nome, dados, modo, eh_dir)
    return lzma.compress(buf.getvalue(), format=lzma.FORMAT_XZ, preset=6)


def membro_ar(nome, dados):
    if len(nome) > 16:
        raise ValueError(f'nome longo demais para ar: {nome}')
    cabecalho = (
        f'{nome:<16}{MTIME:<12}{0:<6}{0:<6}{0o100644:<8o}{len(dados):<10}`\n'
    ).encode('ascii')
    return cabecalho + dados + (b'\n' if len(dados) % 2 else b'')


def main():
    linhas = []
    for caminho, _modo in ARQUIVOS:
        linhas.append(f'{hashlib.md5(ler_lf(os.path.join(RAIZ, caminho))).hexdigest()}  {caminho}')
    md5sums = ('\n'.join(linhas) + '\n').encode()

    control_membros = [('./', b'', 0o755, True)]
    control_membros.append(('./control', ler_lf(os.path.join(RAIZ, 'DEBIAN', 'control')), 0o644, False))
    for nome, modo in SCRIPTS:
        control_membros.append(('./' + nome, ler_lf(os.path.join(RAIZ, 'DEBIAN', nome)), modo, False))
    control_membros.append(('./md5sums', md5sums, 0o644, False))

    data_membros = [('./', b'', 0o755, True)]
    for d in DIRETORIOS:
        data_membros.append(('./' + d + '/', b'', 0o755, True))
    for caminho, modo in ARQUIVOS:
        data_membros.append(('./' + caminho, ler_lf(os.path.join(RAIZ, caminho)), modo, False))

    corpo = (
        b'!<arch>\n'
        + membro_ar('debian-binary', b'2.0\n')
        + membro_ar('control.tar.xz', tar_xz(control_membros))
        + membro_ar('data.tar.xz', tar_xz(data_membros))
    )
    with open(SAIDA, 'wb') as f:
        f.write(corpo)

    print(f'gerado: {SAIDA}')
    print(f'tamanho: {len(corpo)} bytes')
    print(f'sha256: {hashlib.sha256(corpo).hexdigest()}')


if __name__ == '__main__':
    main()
