"""Pembuat konfigurasi virtual host Nginx, Apache, dan pool PHP-FPM.

Pemanggil wajib memvalidasi input lewat ``core.validate`` terlebih dahulu.
"""
from __future__ import annotations

MARK = "# Dikelola oleh xmkti-panel. Perubahan manual akan tertimpa.\n"


def pma_domain(domain: str) -> str:
    return "pma." + domain


def host_names(sites) -> list:
    """Semua nama yang harus mengarah ke 127.0.0.1."""
    names = []
    for site in sites:
        if site["enabled"]:
            names.append(site["domain"])
            if site["pma"]:
                names.append(pma_domain(site["domain"]))
    return names


def _indent(text: str, by: str) -> str:
    return "".join(by + line + "\n" if line else "\n" for line in text.strip("\n").split("\n"))


def nginx(domain, root, kind, socket="", port=0, cert=None, log_dir="/var/log/nginx",
          local_only=False) -> str:
    out = ["listen 80;"]
    if cert:
        out += ["listen 443 ssl;", 'ssl_certificate "%s";' % cert[0], 'ssl_certificate_key "%s";' % cert[1]]
    out += [
        "server_name %s;" % domain,
        'root "%s";' % root,
        "index index.php index.html index.htm;" if kind == "php" else "index index.html index.htm;",
        "client_max_body_size 512m;",
        'access_log "%s/xmkti-%s.access.log";' % (log_dir, domain),
        'error_log "%s/xmkti-%s.error.log";' % (log_dir, domain),
    ]
    if local_only:
        out += ["allow 127.0.0.1;", "deny all;"]
    body = "\n".join(out) + "\n\n"
    if kind == "proxy":
        body += """location / {
    proxy_pass http://127.0.0.1:%d;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_read_timeout 300s;
}
""" % port
    else:
        fallback = "/index.php?$query_string" if kind == "php" else "=404"
        body += """location / {
    try_files $uri $uri/ %s;
}

location ~ /\\.(?!well-known) {
    deny all;
}
""" % fallback
        if kind == "php":
            body += """
location ~ \\.php(/|$) {
    fastcgi_split_path_info ^(.+?\\.php)(/.*)$;
    try_files $fastcgi_script_name =404;
    set $path_info $fastcgi_path_info;
    include fastcgi_params;
    fastcgi_param PATH_INFO $path_info;
    fastcgi_param SCRIPT_FILENAME $realpath_root$fastcgi_script_name;
    fastcgi_param DOCUMENT_ROOT $realpath_root;
    fastcgi_index index.php;
    fastcgi_read_timeout 300s;
    fastcgi_pass unix:%s;
}
""" % socket
    return MARK + "server {\n" + _indent(body, "    ") + "}\n"


def apache(domain, root, kind, socket="", port=0, cert=None, log_dir="/var/log/apache2",
           local_only=False, http_port=80, https_port=443) -> str:
    """``socket`` kosong berarti PHP ditangani mod_php (XAMPP)."""
    body = 'ServerName %s\nDocumentRoot "%s"\n' % (domain, root)
    body += 'ErrorLog "%s/xmkti-%s.error.log"\n' % (log_dir, domain)
    body += 'CustomLog "%s/xmkti-%s.access.log" combined\n\n' % (log_dir, domain)
    if kind == "proxy":
        body += "ProxyPreserveHost On\nProxyTimeout 300\n"
        body += "ProxyPass / http://127.0.0.1:%d/\nProxyPassReverse / http://127.0.0.1:%d/\n" % (port, port)
    else:
        body += '<Directory "%s">\n' % root
        body += "    Options FollowSymLinks\n    AllowOverride All\n"
        body += "    Require %s\n" % ("local" if local_only else "all granted")
        index = "index.php index.html index.htm" if kind == "php" else "index.html index.htm"
        body += "    DirectoryIndex %s\n</Directory>\n" % index
        if kind == "php" and socket:
            body += '\n<FilesMatch "\\.php$">\n    SetHandler "proxy:unix:%s|fcgi://localhost"\n</FilesMatch>\n' % socket
            # Apache mengirim spasi pada path sebagai %20 ke PHP-FPM, sehingga file tidak ditemukan.
            body += """ProxyFCGISetEnvIf "reqenv('SCRIPT_FILENAME') =~ /%/ && reqenv('CONTEXT_PREFIX') == ''" \\
    SCRIPT_FILENAME "%{DOCUMENT_ROOT}%{reqenv:SCRIPT_NAME}"
"""
        body += '\n<DirectoryMatch "/\\.(?!well-known)">\n    Require all denied\n</DirectoryMatch>\n'
        body += '<FilesMatch "^\\.">\n    Require all denied\n</FilesMatch>\n'
    text = MARK + "<VirtualHost *:%d>\n%s</VirtualHost>\n" % (http_port, _indent(body, "    "))
    if cert:
        secure = body + '\nSSLEngine on\nSSLCertificateFile "%s"\nSSLCertificateKeyFile "%s"\n' % cert
        text += "\n<VirtualHost *:%d>\n%s</VirtualHost>\n" % (https_port, _indent(secure, "    "))
    return text


def fpm_pool(user: str, group: str, socket: str) -> str:
    """Pool yang berjalan sebagai pemilik file, sehingga upload/cache bisa ditulis."""
    return MARK.replace("#", ";", 1) + """[xmkti-%s]
user = %s
group = %s
listen = %s
listen.owner = www-data
listen.group = www-data
listen.mode = 0660
pm = ondemand
pm.max_children = 10
pm.process_idle_timeout = 20s
pm.max_requests = 500
""" % (user, user, group, socket)
