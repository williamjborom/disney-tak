OpenTAKServer on Oracle Cloud Infrastructure
A public deployment and troubleshooting guide for an Ubuntu-based TAK server using DuckDNS, Let's Encrypt, Nginx and mutual TLS (mTLS). Includes ATAK/iTAK enrollment and an optional theme-park CoT publisher.
All deployment identifiers are examples. Replace example-tak.duckdns.org, 203.0.113.10 (a documentation-only IP), usernames and certificate paths with your own values. Never commit credentials or private keys. This guide combines a previously used deployment approach with upstream documentation; it is not a fresh end-to-end installation test.

Contents
1. Architecture
2. OCI provisioning
3. Network and firewall
4. Install OpenTAKServer
5. DuckDNS
6. Let's Encrypt
7. Nginx configuration
8. Client enrollment
9. Python client integration
10. Troubleshooting
11. Maintenance and security
12. References
Architecture
```mermaid
flowchart TD
    DNS[DuckDNS hostname] --> IP[OCI public IP]
    LE[Let's Encrypt public CA] --> NG[Nginx: 443 and 8446]
    IP --> NG
    IP --> STREAM[OTS CoT listener: 8089]
    NG --> API[OTS API: loopback 8081]
    CA[OTS private CA] --> STREAM
    CA --> CLIENT[ATAK / iTAK client certificates]
    CLIENT <-->|mTLS CoT| STREAM
    CLIENT <-->|mTLS API: 8443| API8443[Nginx: 8443]
    API8443 --> API
    PARK[ThemeParks.wiki] --> BOT[Python publisher]
    BOT -->|CoT over mTLS| STREAM
```
DuckDNS maps a hostname to a public IP; it does not proxy TAK traffic. Let's Encrypt authenticates the public-facing HTTPS and enrollment endpoints. The OTS-generated private CA remains responsible for TAK client certificates and the default streaming TLS endpoint. Do not replace the private CA with Let's Encrypt or assume the public web certificate automatically secures every port.
OCI provisioning
1. In the OCI console, select a region and compartment; create a VCN with a public subnet, internet gateway and route 0.0.0.0/0 through that gateway.
2. Create a compute instance using an Ubuntu LTS image supported by the current OTS installer. A small x86 flexible shape with 1 OCPU and 4–8 GB RAM is an illustrative starting point for a few clients; monitor resource use before resizing. Free-tier eligibility and capacity vary; paid shapes incur charges even when idle.
3. Assign a public IPv4 address; consider a reserved public IP for stability. Associate a network security group (NSG) with the VNIC.
4. Upload an SSH public key. Keep the private key on the administrator workstation. Use an encrypted boot volume and configure backups and budget alerts.
5. Connect using the image's default SSH user (typically ubuntu for Ubuntu images).
ssh -i ~/.ssh/your_private_key ubuntu@203.0.113.10
sudo apt update
sudo apt upgrade -y
sudo apt install -y curl ca-certificates openssl dnsutils tcpdump netcat-openbsd certbot
cat /etc/os-release
uname -m
free -h
df -h
Reboot if required by updates. Never publish the actual public IP, SSH key, OCI OCID or tenancy details.
Network and firewall
Configure both OCI NSG/security-list rules and the Ubuntu host firewall. Use stateful ingress rules with TCP destination ports below; restrict source CIDRs wherever practical. OCI security lists and NSGs can grant access additively, so review both.
TCP port	Purpose	Exposure
22	SSH administration	Administrator IP/CIDR only
443	HTTPS web UI	Authorized networks
8446	HTTPS certificate enrollment	Authorized clients
8443	Authenticated TAK HTTPS API	Authorized clients
8089	TLS CoT streaming	Authorized clients
8081	Internal OTS HTTP API	Loopback only
80	HTTP-01 challenge (optional)	Temporary, not needed for DNS-01
8080, 8088	Unencrypted API/CoT	Do not expose


Allow required outbound DNS, HTTPS and package repository access. No multicast ingress port is required for this server-based CoT architecture.

OCI Ubuntu images may have preexisting iptables rules. Inspect before changing anything:
sudo iptables -L INPUT -n -v --line-numbers
sudo iptables -S
sudo nft list ruleset
sudo ufw status verbose
sudo ss -lntp
If iptables is the active firewall, insert permits before any terminal REJECT/DROP. Example for a trusted client network (replace the documentation CIDR):
sudo iptables -I INPUT 1 -p tcp -s 198.51.100.0/24 \
  -m multiport --dports 443,8443,8446,8089 -j ACCEPT
If using UFW instead, configure equivalent rules with ufw allow from <TRUSTED_CIDR> to any port <PORT> proto tcp. Do not mix firewall managers blindly. Preserve SSH and OCI platform rules; keep a second SSH session or console access during changes. Persist validated rules using the existing firewall manager (for netfilter-persistent, sudo netfilter-persistent save). Never flush all rules to troubleshoot.
Install OpenTAKServer
Use the upstream Ubuntu installer as a normal user with sudo privileges, not root. Review the downloaded script before executing it.
curl -fL https://i.opentakserver.io/ubuntu_installer -o /tmp/ots-installer.sh
less /tmp/ots-installer.sh
bash /tmp/ots-installer.sh
Follow the prompts, create a strong administrator credential, and omit optional video, voice or overlay networking components unless needed. The installer provisions the internal CA and supporting services. Record the installed version and protect the generated PKI.
systemctl list-units --type=service --all | grep -Ei 'tak|nginx|rabbitmq'
sudo systemctl status nginx rabbitmq-server --no-pager
sudo ss -lntp | grep -E ':(443|8081|8089|8443|8446)\b'
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8081/
An HTTP response (including 404 on an undefined route) indicates the API listener is reachable, not necessarily healthy. Use the discovered OTS unit name for service commands.
DuckDNS
Create an account at https://www.duckdns.org and register a unique subdomain. Set its IPv4 address to the instance's public IP from the OCI console, not its private VNIC address. Keep the account token private.
export TAK_FQDN=example-tak.duckdns.org
dig +short A "$TAK_FQDN" @1.1.1.1
dig +short A "$TAK_FQDN" @8.8.8.8
dig +short AAAA "$TAK_FQDN"
The A record should match the OCI public IPv4 address. Remove incorrect AAAA records if IPv6 is not configured. For dynamic addresses, use DuckDNS's documented update mechanism with a protected token file or secret store and a scheduled task; do not put the token in a repository, shell history or logs. A reserved public IP reduces the need for updates.
Let's Encrypt
DNS-01 challenge (manual)
This approach does not require inbound TCP 80 or stopping Nginx. It proves domain control through a DNS TXT record.
sudo certbot certonly --manual --preferred-challenges dns -d "$TAK_FQDN"
Provide an administrative email privately. Certbot displays a challenge value for _acme-challenge.example-tak.duckdns.org. Set the TXT value using DuckDNS's TXT update API (see its specification). For example, in Bash, enter the token and challenge interactively rather than hardcoding them:
read -r -s -p 'DuckDNS token: ' DUCKDNS_TOKEN; echo
read -r -p 'DuckDNS subdomain (without suffix): ' DUCKDNS_SUBDOMAIN
read -r -p 'Certbot TXT challenge: ' ACME_TXT
# Pass secret-bearing parameters through stdin rather than process arguments.
printf 'url = "https://www.duckdns.org/update"\nget\ndata-urlencode = "domains=%s"\ndata-urlencode = "token=%s"\ndata-urlencode = "txt=%s"\n' \
  "$DUCKDNS_SUBDOMAIN" "$DUCKDNS_TOKEN" "$ACME_TXT" | curl -fsS --config -
unset DUCKDNS_TOKEN ACME_TXT
Expect OK. Verify propagation in another terminal before continuing Certbot:
dig +short TXT "_acme-challenge.$TAK_FQDN" @1.1.1.1
dig +short TXT "_acme-challenge.$TAK_FQDN" @8.8.8.8
Once the exact challenge appears, continue Certbot. Remove the TXT challenge afterward using DuckDNS's documented clear operation if no other validation is in progress.
sudo certbot certificates
sudo openssl x509 -in "/etc/letsencrypt/live/$TAK_FQDN/fullchain.pem" \
  -noout -subject -issuer -dates -ext subjectAltName
Use the actual certificate directory reported by Certbot; duplicate certificate lineages may have a numeric suffix. fullchain.pem contains the leaf and intermediate chain; privkey.pem is secret. Certbot generates the server key and CSR automatically; a separate manual OpenSSL CSR is unnecessary.
Alternative: HTTP-01
If TCP 80 is publicly reachable and available, the upstream OTS guide also supports Certbot standalone HTTP validation. This may require briefly stopping Nginx. Restore the service and close port 80 afterward if not needed. DNS-01 is the preferred method in this guide.
Nginx configuration
Inspect the installed configuration and back up the files before editing. The upstream Ubuntu installer uses ots_https and ots_certificate_enrollment; verify names on your release.
sudo ls -l /etc/nginx/sites-enabled/
sudo nginx -T 2>&1 | grep -E 'listen |server_name |ssl_certificate|ssl_verify_client'
sudo install -d -m 700 /root/ots-nginx-backup
sudo cp -L /etc/nginx/sites-enabled/ots_https /root/ots-nginx-backup/
sudo cp -L /etc/nginx/sites-enabled/ots_certificate_enrollment /root/ots-nginx-backup/
sudoedit /etc/nginx/sites-enabled/ots_certificate_enrollment
sudoedit /etc/nginx/sites-enabled/ots_https
Change the existing certificate directives in the 8446 enrollment and 443 HTTPS server blocks only (substitute your actual certificate directory):
ssl_certificate /etc/letsencrypt/live/example-tak.duckdns.org/fullchain.pem;
ssl_certificate_key /etc/letsencrypt/live/example-tak.duckdns.org/privkey.pem;
Keep the existing proxy locations and authentication directives. Preserve the OTS certificate configuration for port 8443 and the native 8089 streaming listener. Do not change ssl_client_certificate or disable client certificate verification.
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl status nginx --no-pager
Validate public HTTPS from an external machine:
for port in 443 8446; do
  openssl s_client -connect "$TAK_FQDN:$port" -servername "$TAK_FQDN" \
    -verify_hostname "$TAK_FQDN" -verify_return_error -brief </dev/null
done
curl -I "https://$TAK_FQDN/"
Expect successful certificate verification. HTTP 401/403/404 may be normal on protected or undefined routes. TLS success alone does not prove enrollment or CoT forwarding works.
Client enrollment
Create a separate authorized OTS account per user or application. Use the FQDN rather than the IP for enrollment so the public certificate hostname matches.
- ATAK: Network Preferences → TAK Servers → Add. Enter the hostname, SSL streaming port 8089, authentication credentials and enable client certificate enrollment. Enrollment uses 8446. Use the OTS web UI's enrollment QR code if available.
- iTAK: Use the OTS-generated iTAK enrollment QR code or the app's server enrollment interface. Publicly trusted HTTPS on 8446 is particularly important for QR enrollment. UI labels vary by release.
- Manual enrollment: Export the authorized client's PKCS#12 bundle and OTS truststore through the supported administration interface. Transfer securely and import into the client. Do not share one client identity across devices.
Verify two clients can connect and exchange a harmless test marker. A successful login or TLS handshake is not sufficient to demonstrate end-to-end CoT distribution.
Python client integration
Create a dedicated application account and client certificate using the OTS administration interface. Download the PKCS#12 bundle and CA certificate securely. Example paths below are generic, not deployment paths.
umask 077
mkdir -p ~/tak-app/certs
cd ~/tak-app/certs
# Place client.p12 and ca.pem here using a secure transfer.
openssl pkcs12 -in client.p12 -clcerts -nokeys -out client.pem
openssl pkcs12 -in client.p12 -nocerts -nodes -out client.key
chmod 600 client.key client.p12
openssl verify -purpose sslclient -CAfile ca.pem client.pem
The extracted key is unencrypted for unattended use; restrict access to the service account. Prefer encrypted keys when operationally feasible. If extraction fails with RC2-40-CBC unsupported on OpenSSL 3, remove any incomplete output files and repeat both extraction commands with openssl pkcs12 -legacy .... This is a compatibility measure for reading legacy bundles, not a reason to enable weak network TLS.

Verify the streaming server certificate against the OTS CA and the actual DNS identity in its SAN (which may differ from the public enrollment hostname):
openssl s_client -connect "$TAK_FQDN:8089" -servername "$TAK_FQDN" \
  -cert client.pem -key client.key -CAfile ca.pem -verify_return_error \
  -verify_hostname "$TAK_FQDN" </dev/null
If hostname validation fails, inspect the streaming certificate and configure a matching server identity or use its valid DNS name; do not disable verification. A local publisher can connect to loopback while passing the certificate-matching DNS identity separately as Python's server_hostname.

Optional theme-park publisher:
cd ~/tak-app
sudo apt install -y python3-venv
python3 -m venv .venv
.venv/bin/pip install requests
# Place the sanitized disney_tak.py here and configure its certificate paths.
.venv/bin/python -u disney_tak.py
The application queries ThemeParks.wiki for Disneyland Park and Disney California Adventure, merges live data with attraction coordinates, generates CoT XML with stable attraction UIDs and sends updates via mTLS every 60 seconds. A missing wait time is not equivalent to a zero-minute wait. Test a single marker before enabling continuous publishing.
Troubleshooting
1. DNS and network reachability
Run externally, not only on the server:
dig +short A "$TAK_FQDN"
for port in 443 8443 8446 8089; do nc -vz -w 5 "$TAK_FQDN" "$port"; done
On the VM:
ip -br addr
ip route
sudo ss -lntp
sudo iptables -L INPUT -n -v --line-numbers
sudo tcpdump -ni any 'tcp port 8446 or tcp port 8089'
No inbound SYN: check public IP, internet gateway, subnet route, OCI rules and client network. SYN without successful handshake: check host firewall, listener and return routing. Connection refused: check service binding or an explicit reject. Stop packet capture with Ctrl+C; do not publish captures containing user traffic.
2. TLS and certificate errors
openssl s_client -connect "$TAK_FQDN:8446" -servername "$TAK_FQDN" \
  -showcerts -verify_hostname "$TAK_FQDN" -verify_return_error </dev/null
openssl version
timedatectl status
sudo certbot certificates
Symptom	Check / corrective action
Self-signed certificate in chain	Check endpoint and correct trust anchor; 8089 may legitimately use OTS CA
Hostname mismatch	Use matching SAN/FQDN; check DNS and correct Nginx server block
Unable to get local issuer	Serve fullchain on public endpoints; import correct OTS CA for streaming
Certificate expired / not yet valid	Check clock and certificate dates; renew or re-enroll
TLS alert certificate required / bad certificate	Verify client bundle, CA, validity and client authentication configuration
RC2-40-CBC unsupported	Use OpenSSL 3 legacy provider for PKCS#12 extraction only
Empty PEM/key file	Check extraction exit status, password and file size; retry safely
Verify return code: 0 (ok) / read R BLOCK	Server chain verification succeeded; open streaming socket may simply be waiting for data


Check key/certificate pairing without printing the private key:
openssl x509 -in client.pem -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256
openssl pkey -in client.key -pubout -outform DER | openssl dgst -sha256
The hashes should match. A successful TLS handshake is distinct from application authorization and marker delivery.
3. Nginx and OTS services
sudo nginx -t
sudo journalctl -u nginx -n 100 --no-pager
sudo tail -n 100 /var/log/nginx/error.log
systemctl --failed
systemctl list-units --type=service --all | grep -Ei 'tak|rabbitmq'
# Replace YOUR_OTS_UNIT with the actual unit discovered above.
sudo journalctl -u YOUR_OTS_UNIT -n 100 --no-pager
sudo journalctl -u rabbitmq-server -n 100 --no-pager
For 502 errors, verify the loopback API on 8081 and the upstream proxy address. If Nginx configuration validation fails, restore the backed-up configuration before reloading. Avoid reinstalling OTS or regenerating its CA as a first troubleshooting step.
4. API or map markers not updating
curl -fsS https://api.themeparks.wiki/v1/destinations | python3 -m json.tool
pgrep -af disney_tak.py
free -h
df -h
top
Check both park IDs, API status and timestamps, coordinate availability, CoT UID stability, UTC event/stale timestamps, group permissions and client filters. Closed attractions may be expected outside operating hours; check the park schedule and API freshness. Confirm that a known test marker reaches a second client. An API outage should not be represented as a zero-minute wait.
5. SSH disconnect / background process
A foreground script may terminate when SSH disconnects. Check before starting a duplicate:
pgrep -af disney_tak.py
cd ~/tak-app
nohup .venv/bin/python -u disney_tak.py > publisher.log 2>&1 &
tail -f publisher.log
Use kill <PID> to stop the identified process. For unattended operation use a dedicated systemd service with Restart=on-failure, User= set to an unprivileged service account, absolute WorkingDirectory= and ExecStart= paths, and protected certificate files. Do not run both nohup and systemd instances simultaneously.
Maintenance and security
- Manual DNS-01 certificates do not renew unattended without authentication hooks or a compatible DNS plugin. Monitor expiry and repeat the manual challenge before expiration, or implement and test secure automated DNS renewal.
- After successful renewal, run sudo nginx -t && sudo systemctl reload nginx. For automated renewal use a Certbot deploy hook with those commands; test automated renewal with sudo certbot renew --dry-run only after configuring automation.
- Check the certificate served remotely after renewal. Maintain independent OTS CA and client certificate expiry/revocation procedures.
- Keep the OS and OTS updated; back up application data, configuration and PKI securely before upgrades. Protect CA private keys especially carefully.
- Disable unused plaintext listeners and restrict optional services. Use individual accounts and revoke lost client certificates. Monitor CPU, RAM, disk, logs and OCI billing.
- Redact hostnames, IPs, personal locations, callsigns, QR codes, passwords, tokens, session cookies and certificate/key contents before publishing screenshots or logs.
Example repository .gitignore:
.env
.env.*
!.env.example
certs/
*.pem
*.key
*.p12
*.pfx
*.crt
*.csr
*.log
*session*.txt
.venv/
__pycache__/
Review git status and staged changes before pushing. Ignore rules do not remove secrets already committed; revoke/rotate exposed credentials and remediate repository history if necessary.
References
- OCI documentation
- OCI pricing
- OpenTAKServer installation
- OpenTAKServer architecture and ports
- OpenTAKServer Let's Encrypt configuration
- OpenTAKServer certificate enrollment
- OpenTAKServer security
- DuckDNS API specification
- Certbot documentation
- Let's Encrypt challenge types
- ThemeParks.wiki API
