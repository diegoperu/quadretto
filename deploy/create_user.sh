#!/usr/bin/env bash
# Crea (o completa) un utente amministratore che accede in SSH con la propria chiave.
# Uso, come root:  create_user.sh <nome> <file-chiave-pubblica>
# Rieseguibile: non duplica la chiave e non tocca la password.
# La password (serve per sudo) NON viene impostata qui: la sceglie l'interessato con `sudo passwd <nome>`.
set -euo pipefail

die() {
    echo "errore: $*" >&2
    exit 1
}

[[ $# -eq 2 ]] || die "uso: create_user.sh <nome> <file-chiave-pubblica>"
name=$1
keyfile=$2

[[ $(id -u) -eq 0 ]] || die "va eseguito come root"
[[ $name =~ ^[a-z][a-z0-9_-]{0,31}$ && $name != root ]] || die "nome utente non valido"
[[ -f $keyfile ]] || die "file della chiave non trovato"

# Esattamente una chiave, senza opzioni davanti: il primo campo deve essere un tipo ammesso.
mapfile -t lines < <(tr -d '\r' < "$keyfile" | grep -vE '^[[:space:]]*(#|$)' || true)
[[ ${#lines[@]} -eq 1 ]] || die "il file deve contenere una sola chiave pubblica"
read -r keytype keydata _ <<< "${lines[0]}"
case $keytype in
    ssh-ed25519 | sk-ssh-ed25519@openssh.com | ssh-mldsa44-ed25519) algorithms=$keytype ;;
    # Una chiave RSA si usa con le firme SHA-2: il vecchio algoritmo "ssh-rsa" (SHA-1) non conta.
    ssh-rsa) algorithms="rsa-sha2-512 rsa-sha2-256" ;;
    *) die "tipo di chiave non ammesso (ammesse: Ed25519, ML-DSA-44 ibrida o RSA)" ;;
esac
[[ $keydata =~ ^[A-Za-z0-9+/]+=*$ ]] || die "chiave illeggibile"

# Una chiave che il server SSH installato non accetta lascerebbe l'utente fuori: meglio fermarsi.
sshd_bin=$(command -v sshd) || die "server SSH non installato"
accepted=$("$sshd_bin" -T | awk '$1 == "pubkeyacceptedalgorithms" { print $2 }')
supported=false
for algorithm in $algorithms; do
    [[ ",$accepted," == *",$algorithm,"* ]] && supported=true
done
$supported || die "il server SSH installato non accetta chiavi $keytype"

description=$(printf '%s %s\n' "$keytype" "$keydata" | ssh-keygen -l -f - 2> /dev/null) || die "chiave illeggibile"
if [[ $keytype == ssh-rsa && ${description%% *} -lt 3072 ]]; then
    die "chiave RSA troppo corta: servono almeno 3072 bit"
fi

if uid=$(id -u "$name" 2> /dev/null); then
    [[ $uid -ge 1000 ]] || die "$name è un account di sistema"
else
    useradd --create-home --shell /bin/bash "$name"
fi
usermod --append --groups sudo "$name"

home=$(getent passwd "$name" | cut -d: -f6)
[[ -n $home ]] || die "cartella personale di $name sconosciuta"

# I file nella cartella personale si scrivono con i permessi dell'utente, non di root: un collegamento
# simbolico messo lì non può far modificare file di sistema.
printf '%s %s %s\n' "$keytype" "$keydata" "$name" | runuser -u "$name" -- env HOME="$home" sh -c '
    set -eu
    umask 077
    mkdir -p "$HOME/.ssh"
    file="$HOME/.ssh/authorized_keys"
    touch "$file"
    IFS= read -r entry
    grep -qxF -- "$entry" "$file" || printf "%s\n" "$entry" >> "$file"
    chmod 700 "$HOME/.ssh"
    chmod 600 "$file"
'

echo "utente $name pronto (gruppo sudo, accesso con chiave $keytype)"
if [[ $(passwd --status "$name" | awk '{ print $2 }') != P ]]; then
    echo "per usare sudo serve una password: sudo passwd $name"
fi
