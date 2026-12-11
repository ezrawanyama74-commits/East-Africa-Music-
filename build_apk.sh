#!/data/data/com.termux/files/usr/bin/bash
set -e

ANDROID_JAR=$(find /data/data/com.termux/files/usr -name "android.jar" | head -n 1)
if [ -z "$ANDROID_JAR" ]; then
  echo "Installing android.jar stub..."
  pkg install -y android-tools || true
fi

mkdir -p build/gen build/res build/classes build/dex

# 1. Compile Android resources with aapt2
aapt2 compile --dir res -o build/res/resources.zip
aapt2 link -o build/unsigned.apk \
  -I "$ANDROID_JAR" \
  --manifest AndroidManifest.xml \
  --java build/gen \
  -A assets \
  build/res/resources.zip

# 2. Compile Java source to .class and convert to classes.dex with d8
javac -source 1.8 -target 1.8 \
  -bootclasspath "$ANDROID_JAR" \
  -d build/classes \
  build/gen/com/eam/music/R.java \
  src/com/eam/music/MainActivity.java

d8 --output build/dex build/classes/com/eam/music/*.class

# 3. Add classes.dex into the APK
cd build/dex && zip -u ../unsigned.apk classes.dex && cd ../..

# 4. Generate a debug keystore (first time only) and sign the APK
if [ ! -f debug.keystore ]; then
  keytool -genkeypair -v -keystore debug.keystore -storepass android \
    -alias androiddebugkey -keypass android -keyalg RSA -keysize 2048 \
    -validity 10000 -dname "CN=EAM,O=EastAfricaMusic,C=KE"
fi

apksigner sign --ks debug.keystore --ks-pass pass:android \
  --key-pass pass:android --out EastAfricaMusic.apk build/unsigned.apk

echo "SUCCESS: Built $(pwd)/EastAfricaMusic.apk"
cp -f EastAfricaMusic.apk /sdcard/Download/EastAfricaMusic.apk 2>/dev/null || true
echo "Copied to /sdcard/Download/EastAfricaMusic.apk (run termux-setup-storage if needed)"
