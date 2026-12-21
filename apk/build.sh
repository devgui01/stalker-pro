#!/usr/bin/env bash
# Compila o APK sem Gradle: aapt2 -> javac -> d8 -> zip -> zipalign -> apksigner
# Detalhe de Windows/MSYS: as ferramentas nativas (aapt2.exe, d8.bat...) não
# entendem /c/... — tudo que vai como argumento passa por cygpath -m.
set -euo pipefail

RAIZ="$(cd "$(dirname "$0")" && pwd)"
APP="$RAIZ/app"
SAIDA="$RAIZ/build"
SDK="$HOME/tools/sdk"
JDK="$HOME/tools/jdk"
BT="$SDK/build-tools/34.0.0"
ANDROID_JAR="$SDK/platforms/android-34/android.jar"

W() { cygpath -m "$1"; }

export JAVA_HOME="$(W "$JDK")"
export PATH="$JDK/bin:$BT:$PATH"

rm -rf "$SAIDA"
mkdir -p "$SAIDA/classes" "$SAIDA/gen" "$SAIDA/dex"

echo "== 1/7 aapt2 compile =="
aapt2 compile --dir "$(W "$APP/res")" -o "$(W "$SAIDA/res.zip")"

echo "== 2/7 aapt2 link =="
aapt2 link -o "$(W "$SAIDA/base.apk")" \
  -I "$(W "$ANDROID_JAR")" \
  --manifest "$(W "$APP/AndroidManifest.xml")" \
  -R "$(W "$SAIDA/res.zip")" \
  --java "$(W "$SAIDA/gen")" \
  --min-sdk-version 26 --target-sdk-version 34 \
  --version-code 1 --version-name 1.0 \
  --auto-add-overlay

echo "== 3/7 javac =="
find "$APP/java" "$SAIDA/gen" -name '*.java' | while read -r f; do W "$f"; done > "$SAIDA/fontes.txt"
if ! javac -encoding UTF-8 --release 8 -classpath "$(W "$ANDROID_JAR")" \
      -d "$(W "$SAIDA/classes")" @"$(W "$SAIDA/fontes.txt")" > "$SAIDA/javac.log" 2>&1; then
  echo "--- ERRO no javac ---"
  grep -v "^Note:" "$SAIDA/javac.log" | head -30
  exit 1
fi
echo "   javac OK"

echo "== 4/7 d8 =="
find "$SAIDA/classes" -name '*.class' | while read -r f; do W "$f"; done > "$SAIDA/classes.txt"
d8.bat --lib "$(W "$ANDROID_JAR")" --min-api 26 --output "$(W "$SAIDA/dex")" \
   @"$(W "$SAIDA/classes.txt")"

echo "== 5/7 empacota classes.dex =="
python - "$(W "$SAIDA/base.apk")" "$(W "$SAIDA/dex/classes.dex")" "$(W "$SAIDA/app-unsigned.apk")" <<'PY'
import sys, zipfile, shutil
base, dex, saida = sys.argv[1:4]
shutil.copy(base, saida)
with zipfile.ZipFile(saida, 'a', zipfile.ZIP_DEFLATED) as z:
    z.write(dex, 'classes.dex')
print('   classes.dex adicionado')
PY

echo "== 6/7 zipalign =="
zipalign -f 4 "$(W "$SAIDA/app-unsigned.apk")" "$(W "$SAIDA/app-aligned.apk")"

echo "== 7/7 assinatura (debug keystore) =="
KS="$RAIZ/debug.keystore"
if [ ! -f "$KS" ]; then
  keytool -genkeypair -keystore "$(W "$KS")" -alias androiddebugkey \
    -storepass android -keypass android -keyalg RSA -keysize 2048 \
    -validity 10000 -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
  echo "   keystore criado"
fi
apksigner.bat sign --ks "$(W "$KS")" --ks-pass pass:android --key-pass pass:android \
  --out "$(W "$RAIZ/sessao.apk")" "$(W "$SAIDA/app-aligned.apk")"

apksigner.bat verify --print-certs "$(W "$RAIZ/sessao.apk")" | head -4
ls -l "$RAIZ/sessao.apk"
echo "OK: $RAIZ/sessao.apk"
