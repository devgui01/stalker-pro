# Stalker Pro

Registrador de sessão para o **próprio aparelho** (Android + Termux). Coleta
estado do sistema em intervalos e grava tudo em arquivos locais. Não envia nada
para fora, não inicia sozinho e não se esconde.

## O que tem aqui

| Arquivo | O que é |
|---|---|
| `app/app.py` | o script, com bloco de configuração no topo |
| `packaging/termux/` | fonte do pacote `.deb` de Termux (control, postinst, builder) |
| `install.sh` | atalho de instalação (stub; use o pacote `.deb`) |

## Instalar

1. Termux (F-Droid ou Google Play) + `pkg install python`
2. Pacote `.deb` (releases) ou cópia manual:

```bash
pkg install ./stalker-pro_0.1.2_all.deb    # instala os comandos
mkdir -p ~/.stalker-pro
cp app.py ~/.stalker-pro/app.py
stalker-pro
```

Parar: `stalker-pro-stop` ou `Ctrl+C`.

## Configuração (é só isto que você mexe)

No topo de `app/app.py`:

```python
CONFIG = {
    'intervalo_segundos': 30,
    'duracao_maxima_min': 0,          # 0 = até você parar
    'capturar_tela': False,
    'coletar_estado': True,
    'coletar_rede': False,
    'coletar_localizacao': False,
    'atualizar_notificacao': True,
    'pasta_saida': '.stalker-pro/evidence',
    'manter_ultimas_telas': 200,
}
```

Para **tirar** um recurso: apague a função e a chamada dela em `executar_ciclo()`.
Para **acrescentar**: escreva uma função que devolva um `dict`, adicione uma
chave no `CONFIG` e chame em `executar_ciclo()` protegida por `if`.

## O que funciona em cada Android

Testado em Galaxy A23 5G, Android 14, Termux `googleplay.2026.10.09`, Python 3.14.11.

| Recurso | Android 14 sem root | Por quê |
|---|---|---|
| `coletar_estado` | ✅ funciona | `getprop`, `/proc/meminfo`, `uptime` são legíveis |
| bateria | ⚠️ precisa `pkg install termux-api` + app Termux:API | `dumpsys battery` é restrito a partir do Android 11 |
| `coletar_rede` / `coletar_localizacao` | ⚠️ termux-api + permissão | API do Termux:API |
| `capturar_tela` | ❌ bloqueado | `screencap` exige MediaProjection (app com consentimento) ou root. Sem isso o Android nega |

Ou seja: **captura de tela em Termux não existe no Android moderno**. Para isso
o caminho é um app com `MediaProjection` (APK), não script.

## Saída

```
~/.stalker-pro/
├── app.py
├── logs/20261221-104856.log        # console da execução
└── evidence/sessao_20261221_104858/
    ├── sessao.json                 # início, fim, ciclos, config usada
    └── registro.jsonl              # uma linha JSON por ciclo
```

## O que este projeto não faz (de propósito)

- não captura câmera;
- não esconde notificação nem processo;
- não inicia sozinho (`.bashrc`, boot);
- não envia dados para servidor nenhum;
- não roda em aparelho de terceiro sem o dono saber.

Essas exclusões não são limitação técnica: são o escopo. Monitoramento de
outra pessoa sem consentimento é crime no Brasil (art. 154-A do CP + LGPD).

## Licença

Uso pessoal no próprio aparelho.

## APK (captura de tela de verdade)

O Termux **não** consegue capturar tela no Android moderno: `screencap` grava
0 byte porque o app não tem permissão de ler o frame (`-d` só escolhe display;
não existe `/dev/graphics` para ler). O caminho oficial é MediaProjection.

`apk/` contém esse app, em Java puro, compilado **sem Gradle**
(`aapt2` → `javac` → `d8` → `zipalign` → `apksigner`):

    apk/app/AndroidManifest.xml
    apk/app/java/com/devgui01/sessao/MainActivity.java
    apk/app/java/com/devgui01/sessao/CaptureService.java
    apk/build.sh          # compila e assina (debug key)

Build (Windows/MSYS ou Linux, com JDK 17 + Android SDK build-tools 34):

    bash apk/build.sh      # gera sessao.apk

Instalar:

    adb install -r sessao.apk

Ao abrir, o app pede a autorização de captura do Android, mostra notificação
fixa e grava PNG + `registro.jsonl` em
`Android/data/com.devgui01.sessao/files/sessoes/`.

Testado em Galaxy A23 5G (Android 14): PNG de 135 KB, 1080x2408, assinatura PNG
válida; notificação `isForeground=true`, tipo `mediaProjection`.
