#!/usr/bin/env python3
import subprocess, re, time, sys, os
from datetime import datetime
from collections import defaultdict

LOG_FILE    = "/var/log/unbound.log"
OUTPUT_FILE = "/var/log/unbound_cache_hits.log"

# (domain, rtype) -> set of IPs
domain_ips = defaultdict(set)

def load_initial_cache(max_retries=12, retry_delay=10):
    for attempt in range(1, max_retries + 1):
        try:
            r = subprocess.run(
                ["/usr/sbin/unbound-control", "dump_cache"],
                capture_output=True, text=True, timeout=15
            )
            count = 0
            for line in r.stdout.splitlines():
                m = re.match(r'^(\S+)\s+\d+\s+IN\s+(A|AAAA)\s+(\S+)$', line)
                if m:
                    domain = m.group(1).rstrip('.').lower()
                    domain_ips[(domain, m.group(2))].add(m.group(3))
                    count += 1
            if count > 0:
                print(f"[startup] {count} entrées A/AAAA chargées depuis le cache", file=sys.stderr, flush=True)
                return
            print(f"[startup] dump_cache vide (tentative {attempt}/{max_retries}), retry dans {retry_delay}s...", file=sys.stderr, flush=True)
        except Exception as e:
            print(f"[warning] dump_cache échoué (tentative {attempt}/{max_retries}) : {e}", file=sys.stderr, flush=True)
        time.sleep(retry_delay)
    print("[warning] dump_cache toujours vide après tous les retries — démarrage sans cache initial", file=sys.stderr, flush=True)

ANSWER_RE = re.compile(r'^(\S+)\s+\d+\s+IN\s+(A|AAAA)\s+(\S+)$')
CACHE_HIT_RE = re.compile(
    r'\] reply: (\S+) (\S+) (A|AAAA) IN NOERROR 0\.000000 1 \d+'
)

def main():
    load_initial_cache()
    with open(OUTPUT_FILE, 'a', buffering=1) as out:
      while True:
        with open(LOG_FILE, 'r') as f:
            f.seek(0, 2)
            current_ino = os.fstat(f.fileno()).st_ino
            while True:
                line = f.readline()
                if not line:
                    time.sleep(0.05)
                    try:
                        if os.stat(LOG_FILE).st_ino != current_ino:
                            break  # log rotaté ou recréé — rouvrir
                    except FileNotFoundError:
                        pass
                    continue
                line = line.rstrip('\n')

                # ANSWER SECTION line (no timestamp) — Quad9 upstream resolution
                m = ANSWER_RE.match(line)
                if m:
                    domain = m.group(1).rstrip('.').lower()
                    domain_ips[(domain, m.group(2))].add(m.group(3))
                    continue

                # Cache hit line
                m = CACHE_HIT_RE.search(line)
                if m:
                    client_ip = m.group(1)
                    domain    = m.group(2).rstrip('.').lower()
                    rtype     = m.group(3)
                    key       = (domain, rtype)
                    if key in domain_ips:
                        ts  = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        ips = ', '.join(sorted(domain_ips[key]))
                        out.write(f"{ts}  {client_ip}  {domain}  [{rtype}]  {ips}\n")

if __name__ == '__main__':
    main()
