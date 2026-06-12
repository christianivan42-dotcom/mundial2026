#!/bin/bash
# Lanzar predictor en vivo con certificados SSL corregidos
# Soluciona error: SSL CERTIFICATE_VERIFY_FAILED en macOS + pyenv
DIR="$(cd "$(dirname "$0")" && pwd)"
CERT=$(python3 -c "import certifi; print(certifi.where())" 2>/dev/null)
if [ -n "$CERT" ]; then
    export SSL_CERT_FILE="$CERT"
fi
cd "$DIR" && python server.py