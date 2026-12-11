#!/usr/bin/env bash
# Certificato HTTPS autofirmato dell'interfaccia (D27): P-256, 825 giorni, per <hostname>.local e gli indirizzi IPv4
# attuali. Lo rigenera se manca, se scade entro 60 giorni o se l'indirizzo è cambiato; poi ricarica nginx.
# La chiave privata non lascia mai il Pi. Ogni rinnovo va riaccettato una volta su ogni telefono.
set -euo pipefail

readonly dir=/etc/quadretto-web/tls
readonly cert=$dir/cert.pem
readonly key=$dir/key.pem
readonly days=825
readonly renew_before=$((60 * 86400))

name="$(hostname).local"
readonly name
mapfile -t addresses < <(ip -4 -o addr show scope global | awk '{split($4, a, "/"); print a[1]}' | sort -u)

needs_new() {
    [[ -s $cert && -s $key ]] || return 0
    openssl x509 -in "$cert" -noout -checkend "$renew_before" > /dev/null || return 0
    openssl x509 -in "$cert" -noout -checkhost "$name" | grep -q "does match" || return 0
    local address
    for address in "${addresses[@]}"; do
        openssl x509 -in "$cert" -noout -checkip "$address" | grep -q "does match" || return 0
    done
    return 1
}

if ! needs_new; then
    echo "certificato valido"
    exit 0
fi

install -d -o root -g root -m 0755 /etc/quadretto-web
install -d -o root -g root -m 0755 "$dir"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

san="DNS:$name"
for address in "${addresses[@]}"; do
    san+=",IP:$address"
done
# Configurazione propria: quella di sistema aggiungerebbe estensioni da autorità di certificazione (CA:TRUE).
cat > "$work/req.cnf" <<CONF
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = $name
[ext]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
subjectAltName = $san
CONF

(
    umask 077
    openssl req -x509 -config "$work/req.cnf" -newkey ec -pkeyopt ec_paramgen_curve:P-256 -sha256 \
        -days "$days" -noenc -keyout "$work/key.pem" -out "$work/cert.pem" 2> /dev/null
)
install -o root -g root -m 0600 "$work/key.pem" "$key.new"
install -o root -g root -m 0644 "$work/cert.pem" "$cert.new"
mv "$key.new" "$key"
mv "$cert.new" "$cert"
echo "nuovo certificato per $san"
openssl x509 -in "$cert" -noout -fingerprint -sha256

if systemctl is-active --quiet nginx; then
    systemctl reload nginx
fi
