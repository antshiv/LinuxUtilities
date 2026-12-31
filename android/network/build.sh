#!/bin/bash
# Set ANDROID_SDK_ROOT, JAVA_HOME, LU_KEYSTORE and LU_STOREPASS outside Git.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"
sdk=${ANDROID_PLATFORM:-${ANDROID_SDK_ROOT:-}/platforms/android-35}/android.jar
tools=${ANDROID_BUILD_TOOLS:-${ANDROID_SDK_ROOT:-}/build-tools/35.0.0}
export PATH="${JAVA_HOME:?}/bin:$tools:$PATH"
out=$(realpath -m ../../build/android)
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
brand=../../assets/antshiv
cp -R res "$tmp/res"
mkdir -p "$tmp/res/drawable-nodpi" "$tmp/assets" "$tmp/gen"
cp "$brand/antshiv-circle.png" "$tmp/res/drawable-nodpi/antshiv_circle.png"
cp "$brand/antshiv-logo-yellow.png" "$tmp/res/drawable-nodpi/wordmark.png"
cp "$brand"/oswald*.ttf "$brand/OFL.txt" "$tmp/assets/"
aapt2 compile --dir "$tmp/res" -o "$tmp/res.zip"
aapt2 link -o "$tmp/base.apk" --manifest AndroidManifest.xml -I "$sdk" -A "$tmp/assets" --java "$tmp/gen" "$tmp/res.zip"
javac -encoding UTF-8 --release 8 -classpath "$sdk" -d "$tmp/classes" MainActivity.java "$tmp/gen/com/antshiv/network/R.java"
jar cf "$tmp/code.jar" -C "$tmp/classes" .
d8 --min-api 26 --lib "$sdk" --output "$tmp" "$tmp/code.jar"
(cd "$tmp"; zip -q base.apk classes.dex)
zipalign -f 4 "$tmp/base.apk" "$tmp/aligned.apk"
apksigner sign --ks "${LU_KEYSTORE:?}" --ks-key-alias network --ks-pass env:LU_STOREPASS --out "$out/AntshivNetwork.apk" "$tmp/aligned.apk"
apksigner verify --verbose "$out/AntshivNetwork.apk"
sha256sum "$out/AntshivNetwork.apk"
