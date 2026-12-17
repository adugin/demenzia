"""Validated client routing policy. The privileged side never compiles user regexes."""
import fnmatch
import gzip
import ipaddress
import json
from pathlib import Path
import re
from functools import lru_cache

POOL = ipaddress.IPv4Network("198.18.0.0/15")
CATALOG = Path(__file__).resolve().with_name("geosite.json.gz")
GEO = re.compile(r"[a-z0-9_!.-]{1,90}(?:@[a-z0-9_.-]{1,40})?")
MAX_RULES = 2048
MAX_BYTES = 48000
DEFAULT = {"mode": "all", "rules": []}


def domain(value, *, mask=False):
    value = value.removesuffix(".").lower()
    parts = value.split(".")
    if len(parts) < 2 or not parts[-1] or parts[-1].isdigit():
        raise ValueError("Нужно полное доменное имя")
    for i, part in enumerate(parts):
        if not part.isascii():
            import idna
            part = parts[i] = idna.encode(part, uts46=True, std3_rules=True).decode("ascii")
        expr = r"[a-z0-9*?-]{1,63}" if mask and i < len(parts) - 1 else r"[a-z0-9-]{1,63}"
        if not re.fullmatch(expr, part) or part.startswith("-") or part.endswith("-"):
            raise ValueError("Неверная метка домена")
    result = ".".join(parts)
    if len(result) > 253 or result.count("*") + result.count("?") > 8:
        raise ValueError("Слишком длинное имя или сложная маска")
    return result


def rule(text):
    if not isinstance(text, str) or not 0 < len(text) <= 512:
        raise ValueError("Проверьте длину правила")
    text = text.strip().lower()
    if text.startswith("geosite:"):
        group = text[8:]
        if not GEO.fullmatch(group):
            raise ValueError("Неверная группа GeoSite")
        if group.partition("@")[0] == "ru":
            group = "category-ru" + group[2:]
        return "geosite:" + group
    if "/" in text or re.fullmatch(r"[0-9.]+", text):
        try:
            ip = ipaddress.IPv4Network(text, strict=True)
        except ValueError as exc:
            raise ValueError("Проверьте IPv4 или адрес сети с префиксом") from exc
        if ip.prefixlen == 0 or ip.overlaps(POOL):
            raise ValueError("Сеть пересекается с диапазоном адресов маршрутизатора VPN")
        return str(ip.network_address) if ip.prefixlen == 32 else str(ip)
    if text.startswith("full:"):
        return "full:" + domain(text[5:])
    return domain(text.removeprefix("domain:"), mask=True)


def validate(data):
    if not isinstance(data, dict) or set(data) != {"mode", "rules"}:
        raise ValueError("Неверный формат правил")
    mode, rows = data["mode"], data["rules"]
    if mode not in ("all", "exclude", "include") or not isinstance(rows, list):
        raise ValueError("Неверный режим разделения")
    if len(rows) > MAX_RULES:
        raise ValueError(f"Допускается до {MAX_RULES} строк. Используйте группы GeoSite")
    rules = []
    for i, value in enumerate(rows, start=1):
        try:
            rules.append(rule(value))
        except (ValueError, UnicodeError) as exc:
            raise ValueError(f"Правило {i} · {exc}") from exc
    rows = list(dict.fromkeys(rules))
    if mode == "include" and not rows:
        raise ValueError("Добавьте хотя бы один адрес для VPN")
    if len(json.dumps(rows)) > MAX_BYTES:
        raise ValueError("Список больше 48 КБ. Используйте группы GeoSite")
    return {"mode": mode, "rules": rows}


def parse_list(raw):
    """Read a hostlist, native export, or Amnezia's hostname/ips JSON array."""
    if len(raw) > 1048576:
        raise ValueError("Максимальный размер файла 1 МБ")
    raw = raw.lstrip("\ufeff \r\n\t")
    if raw.startswith(("[", "{")):
        data = json.loads(raw)
        if isinstance(data, dict):
            return validate(data)["rules"]
        items = []
        for obj in data:
            if isinstance(obj, str):
                items.append(obj)
            elif isinstance(obj, dict):
                if obj.get("hostname"):
                    # Amnezia stores a cached resolution too. Importing those IPs
                    # would silently bypass other names sharing the same CDN.
                    items.append(obj["hostname"])
                elif obj.get("ips") and isinstance(obj["ips"], list):
                    items.extend(obj["ips"])
                else:
                    items.append(obj.get("ip"))
            else:
                raise ValueError("Нужен список адресов")
    else:
        items = []
        for row in raw.splitlines():
            row = row.split("#", 1)[0].strip()
            if row and not row.startswith("!"):
                items.append(row)
    return validate({"mode": "all", "rules": items})["rules"]


def split(policy):
    nets, domains = [], []
    if policy["mode"] != "all":
        for item in policy["rules"]:
            try:
                nets.append(ipaddress.IPv4Network(item))
            except ValueError:
                domains.append(item)
    return list(ipaddress.collapse_addresses(nets)), domains


@lru_cache(maxsize=2)
def catalog_at(file, mtime):
    with gzip.open(file, "rb") as stream:
        raw = stream.read(16000001)
        if len(raw) > 16000000:
            raise ValueError("Слишком большой каталог GeoSite")
    return json.loads(raw)


def catalog(file=None):
    path = Path(file or CATALOG)
    return catalog_at(path, path.stat().st_mtime_ns)


class Matcher:
    """Index domain suffixes by DNS label. Use RE2 only on curated expressions."""
    def __init__(self, rules, groups=None):
        self.suffix = {}
        self.exact = {}
        self.masks = []
        self.patterns = []
        self.keywords = []
        total = 0
        for item in rules:
            if item.startswith("geosite:"):
                if groups is None:
                    groups = catalog()["groups"]
                name, _, attr = item[8:].partition("@")
                if name not in groups:
                    raise ValueError("Не найдена группа " + name)
                matched = 0
                for row in groups[name]:
                    kind, _, entry = row.partition(":")
                    value, _, tags = entry.partition(":@")
                    if attr and attr not in tags.split(",@"):
                        continue
                    matched += 1
                    total += 1
                    if total > 150000:
                        raise ValueError("Уменьшите количество пересекающихся групп")
                    if kind == "domain":
                        self.suffix.setdefault(value.lower(), item)
                    elif kind == "full":
                        self.exact.setdefault(value.lower(), item)
                    elif kind == "regexp":
                        import re2
                        self.patterns.append((re2.compile(value), item))
                    elif kind == "keyword":
                        self.keywords.append((value.lower(), item))
                    else:
                        raise ValueError("Неизвестный тип в GeoSite")
                if not matched:
                    raise ValueError("Нет правил " + item)
            elif item.startswith("full:"):
                self.exact[item[5:]] = item
            elif "*" in item or "?" in item:
                self.masks.append((re.compile(fnmatch.translate(item)), item))
            else:
                self.suffix[item] = item

    def match(self, name):
        name = name.lower().removesuffix(".")
        if name in self.exact:
            return self.exact[name]
        tail = name
        while tail:
            if tail in self.suffix:
                return self.suffix[tail]
            tail = tail.partition(".")[2]
        for regex, item in self.masks:
            if regex.fullmatch(name):
                return item
        for keyword, item in self.keywords:
            if keyword in name:
                return item
        for regex, item in self.patterns:
            if regex.search(name):
                return item
        return ""


def explain(data, query, lan="", groups=None):
    policy = validate(data)
    nets, domains = split(policy)
    try:
        address = ipaddress.IPv4Address(query.strip())
    except ValueError:
        reason = Matcher(domains, groups).match(domain(query.strip()))
    else:
        if lan and address in ipaddress.IPv4Network(lan):
            return {"vpn": False, "rule": lan}
        reason = next((str(net) for net in nets if address in net), "")
    direct = (policy["mode"] == "exclude" and bool(reason)
              or policy["mode"] == "include" and not reason)
    return {"vpn": not direct, "rule": reason}
