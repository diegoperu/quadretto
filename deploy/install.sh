#!/usr/bin/env bash
# Installa o aggiorna il quadretto su Raspberry Pi OS Lite (Trixie). Rieseguibile.
# Utente amministratore personale (facoltativo): in deploy/local/, esclusa da git, il file `admin_user` con il nome e
# `admin.pub` con la sua chiave pubblica SSH.
# Uso, come root, dalla cartella del progetto copiata sul Pi:
#   deploy/install.sh                    installa o aggiorna
#   deploy/install.sh confirm-firewall   rende definitivo il firewall, dopo aver verificato che SSH risponde
set -euo pipefail

deploy=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
readonly deploy
readonly project=${deploy%/*}
readonly files=$deploy/files
readonly app=/opt/quadretto
readonly data=/var/lib/quadretto
readonly web_data=/var/lib/quadretto-web
readonly boot_config=/boot/firmware/config.txt
readonly boot_marker="# quadretto: schermo e-ink"
readonly local_config=$deploy/local
readonly rollback=quadretto-firewall-rollback
reboot_needed=false

die() {
    echo "errore: $*" >&2
    exit 1
}

step() {
    echo
    echo "== $*"
}

install_packages() {
    step "pacchetti"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -q -y --no-install-recommends python3-venv python3-spidev nftables unattended-upgrades \
        nginx openssl
}

create_service_users() {
    step "utenti dei servizi"
    if ! id quadretto > /dev/null 2>&1; then
        useradd --system --user-group --home-dir "$data" --shell /usr/sbin/nologin quadretto
    fi
    usermod --append --groups spi,i2c,gpio quadretto
    # D30: il web ha un utente suo, senza i gruppi dei dispositivi; condivide con il renderer solo i dati.
    if ! id quadretto-web > /dev/null 2>&1; then
        useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin quadretto-web
    fi
    usermod --append --groups quadretto quadretto-web
    # Cartella dei dati condivisa: gruppo quadretto con scrittura, bit setgid perché i file nuovi restino del gruppo.
    install -d -o quadretto -g quadretto -m 2770 "$data" "$data/plugins" "$data/plugins/photos" \
        "$data/preview-requests"
    if [[ ! -e $data/settings.json ]]; then
        install -o quadretto -g quadretto -m 0640 "$files/settings.json" "$data/settings.json"
    fi
    chgrp -R quadretto "$data"
    find "$data" -type d -exec chmod 2770 {} +
    find "$data" -type f -exec chmod u+rw,g+r,o-rwx {} +
    # Dati solo del web (password, sessioni): systemd la crea con StateDirectory; qui solo se esiste già.
    if [[ -d $web_data ]]; then
        chown -R quadretto-web:quadretto-web "$web_data"
        chmod 0700 "$web_data"
    fi
}

install_application() {
    step "programma"
    install -d -o root -g root -m 0755 "$app"
    rm -rf "$app/src.new"
    cp -r "$project/src" "$app/src.new"
    find "$app/src.new" -name __pycache__ -prune -exec rm -rf {} +
    chown -R root:root "$app/src.new"
    chmod -R u=rwX,go=rX "$app/src.new"
    rm -rf "$app/src"
    mv "$app/src.new" "$app/src"
    install -m 0644 "$project/requirements.lock" "$app/requirements.lock"

    # --system-site-packages serve per python3-spidev di Debian; il resto è bloccato con hash, solo pacchetti
    # già compilati (nessuno script di installazione di terzi viene eseguito).
    [[ -x $app/venv/bin/python ]] || python3 -m venv --system-site-packages "$app/venv"
    "$app/venv/bin/pip" install --quiet --require-hashes --no-deps --only-binary :all: -r "$app/requirements.lock"
    if ! "$app/venv/bin/pip" check; then
        echo "attenzione: pip segnala dipendenze incoerenti (vedi sopra)"
    fi
    "$app/venv/bin/python" -m compileall -q "$app/src"
}

# Renderer e anteprime non possono raggiungere la LAN (vedi le loro unità), tranne i server DNS in uso adesso.
renderer_dns() {
    local servers unit
    servers=$(awk '$1 == "nameserver" && $2 ~ /^[0-9A-Fa-f:.]+$/ { print $2 }' /etc/resolv.conf | sort -u | tr '\n' ' ')
    [[ -n $servers ]] || die "nessun server DNS utilizzabile in /etc/resolv.conf"
    for unit in quadretto-render quadretto-preview; do
        install -d -m 0755 "/etc/systemd/system/$unit.service.d"
        printf '[Service]\nIPAddressAllow=%s\n' "${servers% }" > "/etc/systemd/system/$unit.service.d/dns.conf"
        chmod 0644 "/etc/systemd/system/$unit.service.d/dns.conf"
    done
    echo "DNS consentito a renderer e anteprime: $servers"
}

install_units() {
    step "servizi e timer"
    install -m 0644 "$files/quadretto-render.service" "$files/quadretto-render.timer" \
        "$files/quadretto-render.path" "$files/quadretto-web.service" \
        "$files/quadretto-preview.service" "$files/quadretto-preview.path" \
        "$files/quadretto-cert.service" "$files/quadretto-cert.timer" /etc/systemd/system/
    install -m 0755 "$files/quadretto-cert.sh" /usr/local/sbin/quadretto-cert
    renderer_dns
    install -d -m 0755 /etc/systemd/journald.conf.d
    printf '[Journal]\nSystemMaxUse=50M\n' > /etc/systemd/journald.conf.d/quadretto.conf
    systemctl daemon-reload
    systemctl enable --now quadretto-render.timer quadretto-render.path quadretto-preview.path quadretto-cert.timer
    systemctl enable quadretto-web.service
    systemctl restart quadretto-web.service
}

web_server() {
    step "HTTPS (nginx)"
    /usr/local/sbin/quadretto-cert
    install -m 0644 "$files/nginx-quadretto.conf" /etc/nginx/conf.d/quadretto.conf
    rm -f /etc/nginx/sites-enabled/default
    nginx -t
    systemctl enable nginx
    # Protezioni systemd (D56): se nginx non riparte con queste, si torna senza e l'installazione si ferma.
    local hardening=/etc/systemd/system/nginx.service.d/quadretto-hardening.conf
    if ! cmp -s "$files/nginx-hardening.conf" "$hardening"; then
        install -d -m 0755 "${hardening%/*}"
        install -m 0644 "$files/nginx-hardening.conf" "$hardening"
        systemctl daemon-reload
        if ! systemctl restart nginx; then
            rm -f "$hardening"
            systemctl daemon-reload
            systemctl restart nginx
            die "nginx non parte con le protezioni systemd: tolte, interfaccia ripristinata"
        fi
    fi
    systemctl reload-or-restart nginx
    if [[ ! -s $web_data/password ]]; then
        echo "password dell'interfaccia non impostata: eseguire (in un terminale)"
        echo "  sudo -u quadretto-web env PYTHONPATH=$app/src $app/venv/bin/python -m quadretto.web \\"
        echo "      --web-dir $web_data set-password"
    fi
}

enable_display_buses() {
    step "SPI e I2C per lo schermo"
    printf 'i2c-dev\n' > /etc/modules-load.d/quadretto.conf
    if grep -qxF "$boot_marker" "$boot_config"; then
        echo "già configurati"
        return
    fi
    backup_boot_config
    printf '\n%s\n[all]\ndtparam=spi=on\ndtparam=i2c_arm=on\ndtoverlay=spi0-0cs\n' "$boot_marker" >> "$boot_config"
    reboot_needed=true
}

# Conserva il file com'era prima della prima modifica.
backup_boot_config() {
    [[ -e $boot_config.bak-quadretto ]] || cp "$boot_config" "$boot_config.bak-quadretto"
}

replace_boot_line() {
    grep -qxF "$1" "$boot_config" || return 0
    backup_boot_config
    sed -i "s/^$1\$/$2/" "$boot_config"
    reboot_needed=true
}

# D24: alla cornice non servono Bluetooth, gestione dei dischi, audio e fotocamera. L'uscita video resta, per poter
# collegare un monitor in caso di guasto della rete.
slim_system() {
    step "servizi e hardware non necessari"
    systemctl mask --quiet --now bluetooth.service udisks2.service
    replace_boot_line "dtparam=audio=on" "dtparam=audio=off"
    replace_boot_line "camera_auto_detect=1" "camera_auto_detect=0"
    if ! grep -qxF "dtoverlay=disable-bt" "$boot_config"; then
        backup_boot_config
        printf '\n[all]\ndtoverlay=disable-bt\n' >> "$boot_config"
        reboot_needed=true
    fi
}

create_admin() {
    step "utente amministratore"
    if [[ ! -f $local_config/admin_user ]]; then
        echo "nessuno configurato ($local_config/admin_user assente)"
        return
    fi
    local admin
    admin=$(head -n 1 "$local_config/admin_user" | tr -d '[:space:]')
    bash "$deploy/create_user.sh" "$admin" "$local_config/admin.pub"
}

harden_ssh() {
    step "SSH"
    install -m 0644 "$files/sshd-quadretto.conf" /etc/ssh/sshd_config.d/10-quadretto.conf
    sshd -t
    systemctl reload ssh
}

automatic_updates() {
    step "aggiornamenti automatici"
    printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' \
        > /etc/apt/apt.conf.d/20auto-upgrades
    install -m 0644 "$files/unattended-upgrades.conf" /etc/apt/apt.conf.d/52quadretto
}

# Le reti IPv4 private a cui è collegato il Pi (di solito una), per aprire il firewall solo a quelle. Una rete pubblica
# non viene mai aperta: il quadretto non va esposto fuori da casa.
home_networks() {
    local network found=()
    while read -r network; do
        if [[ $network =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)[0-9.]+/([89]|[12][0-9]|30)$ ]]; then
            found+=("$network")
        fi
    done < <(ip -4 route show proto kernel scope link | awk '{print $1}' | sort -u)
    (( ${#found[@]} )) || die "nessuna rete privata di casa trovata: il firewall non viene cambiato"
    if (( ${#found[@]} == 1 )); then
        echo "${found[0]}"
    else
        local IFS=,
        echo "{ ${found[*]} }"
    fi
}

apply_firewall() {
    step "firewall"
    local networks rules
    networks=$(home_networks)
    rules=$(mktemp)
    sed "s|@LAN@|$networks|g" "$files/nftables.conf" > "$rules"
    nft -c -f "$rules"
    echo "rete di casa: $networks"
    if cmp -s "$rules" /etc/nftables.conf && systemctl is-enabled --quiet nftables; then
        rm -f "$rules"
        echo "già attivo"
        return
    fi
    install -m 0755 "$rules" /etc/nftables.conf
    rm -f "$rules"
    # Rete di sicurezza: senza conferma entro 3 minuti le regole vengono tolte. Il caricamento all'avvio resta spento
    # fino alla conferma, così anche un riavvio toglie regole che chiudono fuori.
    systemctl disable --quiet nftables.service
    systemctl stop "$rollback.timer" 2> /dev/null || true
    systemd-run --quiet --on-active=180 --unit="$rollback" /usr/sbin/nft flush ruleset
    nft -f /etc/nftables.conf
    echo "ATTIVO IN PROVA: aprire una nuova sessione SSH ed eseguire 'install.sh confirm-firewall' entro 3 minuti"
}

confirm_firewall() {
    nft list table inet filter > /dev/null 2>&1 || die "il firewall è stato annullato: rieseguire l'installazione"
    systemctl stop "$rollback.timer" 2> /dev/null || true
    systemctl enable nftables.service
    echo "firewall confermato"
}

main() {
    [[ $(id -u) -eq 0 ]] || die "va eseguito come root"
    if [[ ${1:-} == confirm-firewall ]]; then
        confirm_firewall
        return
    fi
    [[ $# -eq 0 ]] || die "argomento non riconosciuto"
    [[ -f $boot_config && -f $project/requirements.lock && -d $project/src ]] \
        || die "eseguire sul Raspberry Pi, dalla cartella del progetto"

    install_packages
    create_service_users
    install_application
    install_units
    web_server
    enable_display_buses
    slim_system
    create_admin
    harden_ssh
    automatic_updates
    apply_firewall

    step "fine"
    if $reboot_needed; then
        echo "serve un riavvio per applicare le impostazioni di avvio (dopo l'eventuale conferma del firewall)"
    fi
}

main "$@"
