#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ShellCrash user.yaml 提取与适配工具（零依赖 Python 命令行版）

用法：
  python convert.py config.yaml
  python convert.py config.yaml -o user.yaml --port 1053
  python convert.py config.yaml --no-custom-hosts
"""

import argparse
import re
import sys
from pathlib import Path

SHELLCRASH_BASE_HOSTS = [
    ("time.android.com", "203.107.6.88"),
    ("time.facebook.com", "203.107.6.88"),
    ("services.googleapis.cn", "services.googleapis.com"),
    ("localhost", "127.0.0.1"),
]

SHELLCRASH_LAN_FILTERS = [
    ("*.lan", ("*.lan", "+.lan")),
    ("*.local", ("*.local", "+.local")),
    ("*.localdomain", ("*.localdomain", "+.localdomain")),
    ("time.*.com", ("time.*.com",)),
    ("ntp.*.com", ("ntp.*.com",)),
]

DNS_KEY_ORDER = [
    "enable",
    "ipv6",
    "listen",
    "use-hosts",
    "enhanced-mode",
    "fake-ip-filter-mode",
    "fake-ip-range",
    "default-nameserver",
    "direct-nameserver",
    "nameserver",
    "proxy-server-nameserver",
    "fallback",
    "fallback-filter",
    "respect-rules",
    "nameserver-policy",
    "fake-ip-filter",
]


def expand_tabs(line: str) -> str:
    m = re.match(r"^\t+", line)
    if not m:
        return line
    return "  " * len(m.group(0)) + line[len(m.group(0)):]


def get_indent(line: str) -> int:
    expanded = expand_tabs(line)
    return len(expanded) - len(expanded.lstrip(" "))


def strip_inline_comment(val: str):
    in_s = False
    in_d = False
    for i, ch in enumerate(val):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s and (i == 0 or val[i - 1] != "\\"):
            in_d = not in_d
        elif ch == "#" and not in_s and not in_d:
            if i == 0 or val[i - 1].isspace():
                return val[:i].strip(), val[i:].strip()
    return val.strip(), ""


def unquote(s: str) -> str:
    t = (s or "").strip()
    if len(t) >= 2 and ((t[0] == "'" and t[-1] == "'") or (t[0] == '"' and t[-1] == '"')):
        return t[1:-1]
    return t


def is_ip_literal(s: str) -> bool:
    t = unquote(s).strip()
    if re.match(r"^(\d{1,3}\.){3}\d{1,3}$", t):
        return True
    if re.match(r"^\[?[0-9a-fA-F:]+:[0-9a-fA-F:]+\]?$", t):
        return True
    return False


def format_host_key(k: str) -> str:
    raw = unquote(k)
    return "'" + raw.replace("'", "''") + "'"


def format_host_val(v: str) -> str:
    raw = unquote(v)
    if not raw or is_ip_literal(raw) or raw == "services.googleapis.com":
        return raw
    return "'" + raw.replace("'", "''") + "'"


def split_top_level_commas(text: str):
    parts = []
    cur = []
    in_s = False
    in_d = False
    d_curly = 0
    d_square = 0
    for i, ch in enumerate(text):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s and (i == 0 or text[i - 1] != "\\"):
            in_d = not in_d
        elif not in_s and not in_d:
            if ch == "{":
                d_curly += 1
            elif ch == "}":
                d_curly -= 1
            elif ch == "[":
                d_square += 1
            elif ch == "]":
                d_square -= 1
            elif ch == "," and d_curly == 0 and d_square == 0:
                item = "".join(cur).strip()
                if item:
                    parts.append(item)
                cur = []
                continue
        cur.append(ch)
    last = "".join(cur).strip()
    if last:
        parts.append(last)
    return parts


def split_kv(pair: str):
    in_s = False
    in_d = False
    for i, ch in enumerate(pair):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s and (i == 0 or pair[i - 1] != "\\"):
            in_d = not in_d
        elif ch == ":" and not in_s and not in_d:
            return pair[:i].strip(), pair[i + 1:].strip()
    return None


def expand_flow_mapping(flow_str: str, indent: str = "  "):
    t = flow_str.strip()
    if not (t.startswith("{") and t.endswith("}")):
        return []
    inner = t[1:-1].strip()
    if not inner:
        return []
    out = []
    for p in split_top_level_commas(inner):
        kv = split_kv(p)
        if not kv:
            continue
        k, v = kv
        if v.startswith("{") and v.endswith("}"):
            out.append(f"{indent}{k}:")
            out.extend(expand_flow_mapping(v, indent + "  "))
        elif v.startswith("[") and v.endswith("]"):
            items = split_top_level_commas(v[1:-1])
            if not items:
                out.append(f"{indent}{k}: []")
            else:
                out.append(f"{indent}{k}:")
                for it in items:
                    out.append(f"{indent}  - {it}")
        else:
            out.append(f"{indent}{k}: {v}")
    return out


def extract_top_level_block(lines, key_name: str):
    pat = re.compile(rf"^(?:['\"]?){re.escape(key_name)}(?:['\"]?)\s*:(.*)$")
    for i, raw in enumerate(lines):
        if not raw or raw[0] in (" ", "\t", "#"):
            continue
        m = pat.match(raw)
        if not m:
            continue

        raw_inline, _ = strip_inline_comment(m.group(1))
        inline_no_anchor = re.sub(r"^&\S+\s*", "", raw_inline).strip()

        if inline_no_anchor.startswith("{"):
            buf = inline_no_anchor
            depth = buf.count("{") - buf.count("}")
            j = i + 1
            while depth > 0 and j < len(lines):
                nxt, _ = strip_inline_comment(lines[j])
                buf += " " + nxt
                depth += nxt.count("{") - nxt.count("}")
                j += 1
            expanded = expand_flow_mapping(buf, "  ")
            return True, expanded

        if inline_no_anchor in ("null", "~"):
            return True, []

        collected = []
        for j in range(i + 1, len(lines)):
            line = expand_tabs(lines[j])
            trimmed = line.strip()
            if trimmed in ("---", "..."):
                break
            if not trimmed:
                collected.append("")
                continue
            ind = get_indent(line)
            if ind == 0:
                if trimmed.startswith("#"):
                    collected.append(line)
                    continue
                break
            collected.append(line)

        while collected and (not collected[-1].strip() or (get_indent(collected[-1]) == 0 and collected[-1].strip().startswith("#"))):
            collected.pop()
        while collected and not collected[0].strip():
            collected.pop(0)

        return True, collected
    return False, []


def reindent_body(body_lines, target_base: int = 2):
    indents = [get_indent(l) for l in body_lines if l.strip() and not l.strip().startswith("#")]
    if not indents:
        return []
    min_ind = min(indents)
    delta = target_base - min_ind
    out = []
    for l in body_lines:
        if not l.strip():
            out.append("")
        else:
            new_ind = max(target_base, get_indent(l) + delta)
            out.append(" " * new_ind + l.strip())
    return out


def parse_host_entries(body_lines):
    entries = []
    current = None
    for line in body_lines:
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        ind = get_indent(line)
        if ind == 2 and not t.startswith("-"):
            kv = split_kv(t)
            if kv:
                k = unquote(kv[0])
                v, _ = strip_inline_comment(kv[1])
                current = {"key": k, "inlineVal": v, "childLines": []}
                entries.append(current)
                continue
        if current is not None:
            current["childLines"].append("    " + t if (ind == 2 and t.startswith("-")) else line)
    return entries


def load_custom_hosts(path: Path):
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8-sig")
    entries = []
    for line in text.splitlines():
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        kv = split_kv(t)
        if kv:
            k = unquote(kv[0])
            v, _ = strip_inline_comment(kv[1])
            if k and v:
                entries.append({"key": k, "inlineVal": v, "childLines": []})
    return entries


def parse_dns_entries(dns_body_lines):
    entries = []
    pending_comments = []
    current = None
    key_re = re.compile(r"^(['\"]?[A-Za-z0-9_.-]+['\"]?)\s*:(.*)$")

    for line in dns_body_lines:
        trimmed = line.strip()
        if not trimmed:
            if current is not None:
                current["childLines"].append("")
            continue
        ind = get_indent(line)
        if trimmed.startswith("#"):
            if ind <= 2:
                pending_comments.append(line)
            elif current is not None:
                current["childLines"].append(line)
            continue
        if ind == 2 and not trimmed.startswith("-"):
            m = key_re.match(trimmed)
            if m:
                if current is not None:
                    while current["childLines"] and not current["childLines"][-1].strip():
                        current["childLines"].pop()
                key = unquote(m.group(1))
                val, comment = strip_inline_comment(m.group(2))
                current = {
                    "key": key,
                    "inlineVal": val,
                    "comment": comment,
                    "leadingComments": pending_comments,
                    "childLines": [],
                }
                pending_comments = []
                entries.append(current)
                continue
        if current is not None:
            if pending_comments:
                current["childLines"].extend(pending_comments)
                pending_comments = []
            current["childLines"].append("    " + trimmed if (ind == 2 and trimmed.startswith("-")) else line)

    if current is not None:
        while current["childLines"] and not current["childLines"][-1].strip():
            current["childLines"].pop()
    return entries, pending_comments


def extract_list_values(entry):
    if not entry:
        return []
    iv = entry["inlineVal"]
    if iv.startswith("[") and iv.endswith("]"):
        return [unquote(x) for x in split_top_level_commas(iv[1:-1])]
    items = []
    for cl in entry["childLines"]:
        t = cl.strip()
        if t.startswith("-"):
            v, _ = strip_inline_comment(t[1:])
            if v:
                items.append(unquote(v))
    return items


def rewrite_loopback(entry, target_port: str):
    changes = []
    loopback_re = re.compile(r"^((?:[a-z0-9+.-]+://)?(?:127\.0\.0\.1|localhost|\[::1\])):(\d+)(.*)$", re.IGNORECASE)

    def rw(val: str) -> str:
        m = loopback_re.match(val)
        if m and m.group(2) != target_port:
            changes.append(f"{m.group(1)}:{m.group(2)} -> {m.group(1)}:{target_port}")
            return f"{m.group(1)}:{target_port}{m.group(3)}"
        return val

    iv = entry["inlineVal"]
    if iv.startswith("[") and iv.endswith("]"):
        items = split_top_level_commas(iv[1:-1])
        updated = []
        for it in items:
            q = it[0] if len(it) >= 2 and it[0] in ("'", '"') and it[-1] == it[0] else ""
            res = rw(unquote(it))
            updated.append(f"{q}{res}{q}" if q else res)
        entry["inlineVal"] = "[" + ", ".join(updated) + "]"
    else:
        new_lines = []
        for cl in entry["childLines"]:
            m = re.match(r"^(\s*-\s*)(.+)$", cl)
            if not m:
                new_lines.append(cl)
                continue
            v, comment = strip_inline_comment(m.group(2))
            q = v[0] if len(v) >= 2 and v[0] in ("'", '"') and v[-1] == v[0] else ""
            res = rw(unquote(v))
            formatted = f"{q}{res}{q}" if q else res
            new_lines.append(f"{m.group(1)}{formatted}{' ' + comment if comment else ''}")
        entry["childLines"] = new_lines
    return changes


def convert_config(
    raw_text: str,
    dns_port: str = "1053",
    use_system_hosts: bool = True,
    include_base_hosts: bool = True,
    custom_hosts_entries=None,
    detailed_comments: bool = True,
    cn_policy_comment: bool = True,
):
    text = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")

    hosts_found, hosts_body = extract_top_level_block(lines, "hosts")
    dns_found, dns_body = extract_top_level_block(lines, "dns")
    if not hosts_found and not dns_found:
        raise ValueError("未在输入文件中找到顶层 hosts: 或 dns: 配置段。")

    dns_port = dns_port.strip().lstrip(":")
    changes = []
    out = []

    if detailed_comments:
        out.extend([
            "# ================== ShellCrash 自定义覆写配置（DNS 与 Hosts） ==================",
            "#",
            "# 文件路径：$CRASHDIR/yamls/user.yaml",
            "#   常见路径：/etc/ShellCrash/yamls/user.yaml 或 /data/ShellCrash/yamls/user.yaml",
            "#",
            "# 三条要紧的规矩：",
            "#   1. 写了 dns: 段后脚本不再自动生成，必须是一份拿来就能用的完整 dns 配置。",
            "#   2. 写了 dns: 段后，菜单里的“DNS服务器 / fake-ip过滤 / 直连域名”不再生效。",
            "#   3. 代理端口（port/socks-port 等）别写在这里，要改端口去 ShellCrash 脚本里改。",
            "#",
            "# 参考资料：https://docs.metacubex.one/function/general",
            "# ===============================================================================",
            "",
        ])

    if use_system_hosts:
        out.append("use-system-hosts: true")

    # Merge hosts
    merged_hosts = []
    seen = set()
    airport_host_count = 0

    if hosts_found and hosts_body:
        for e in parse_host_entries(reindent_body(hosts_body, 2)):
            lk = e["key"].lower()
            if lk not in seen:
                seen.add(lk)
                airport_host_count += 1
                merged_hosts.append((e, True))

    if include_base_hosts:
        for k, v in SHELLCRASH_BASE_HOSTS:
            if k.lower() not in seen:
                seen.add(k.lower())
                merged_hosts.append(({"key": k, "inlineVal": v, "childLines": []}, False))

    if custom_hosts_entries:
        for e in custom_hosts_entries:
            lk = e["key"].lower()
            if lk not in seen:
                seen.add(lk)
                merged_hosts.append((e, False))

    if merged_hosts:
        out.append("hosts:")
        for e, quote_domain in merged_hosts:
            k_str = format_host_key(e["key"])
            if e["childLines"]:
                out.append(f"  {k_str}:")
                out.extend(e["childLines"])
            else:
                v_str = format_host_val(e["inlineVal"]) if quote_domain else e["inlineVal"]
                out.append(f"  {k_str}: {v_str}")
        out.append("")

    # Process dns
    if dns_found and dns_body:
        entries, trailing_comments = parse_dns_entries(reindent_body(dns_body, 2))

        def find_idx(k):
            for idx, item in enumerate(entries):
                if item["key"] == k:
                    return idx
            return -1

        def upsert(k, v):
            idx = find_idx(k)
            if idx != -1:
                prev = entries[idx]["inlineVal"]
                entries[idx]["inlineVal"] = v
                entries[idx]["childLines"] = []
                return True, prev
            entries.append({"key": k, "inlineVal": v, "comment": "", "leadingComments": [], "childLines": []})
            return False, None

        ex, prev = upsert("enable", "true")
        if not ex:
            changes.append("补充 enable: true")
        elif prev.lower() != "true":
            changes.append(f"enable: {prev} -> true")

        target_listen = f":{dns_port}"
        ex, prev = upsert("listen", target_listen)
        if not ex:
            changes.append(f"补充 listen: {target_listen}")
        elif unquote(prev) != target_listen:
            changes.append(f"listen: {unquote(prev)} -> {target_listen}")

        if merged_hosts:
            ex, prev = upsert("use-hosts", "true")
            if not ex:
                changes.append("开启 use-hosts: true")
            elif prev.lower() != "true":
                changes.append("use-hosts: false -> true")

        em_idx = find_idx("enhanced-mode")
        active_em = unquote(entries[em_idx]["inlineVal"]) if em_idx != -1 else ""
        if not active_em:
            upsert("enhanced-mode", "fake-ip")
            active_em = "fake-ip"
            changes.append("补充 enhanced-mode: fake-ip")

        if active_em == "fake-ip":
            if find_idx("fake-ip-filter-mode") == -1:
                upsert("fake-ip-filter-mode", "blacklist")
                changes.append("补充 fake-ip-filter-mode: blacklist")
            if find_idx("fake-ip-range") == -1:
                upsert("fake-ip-range", "198.18.0.1/15")
                changes.append("补充 fake-ip-range: 198.18.0.1/15")

        psn_idx = find_idx("proxy-server-nameserver")
        if psn_idx != -1:
            for rw in rewrite_loopback(entries[psn_idx], dns_port):
                changes.append(f"proxy-server-nameserver: {rw}")

        if active_em == "fake-ip":
            f_idx = find_idx("fake-ip-filter")
            if f_idx == -1:
                entries.append({
                    "key": "fake-ip-filter",
                    "inlineVal": "",
                    "comment": "",
                    "leadingComments": [],
                    "childLines": [f'    - "{pat}"' for pat, _ in SHELLCRASH_LAN_FILTERS],
                })
                changes.append(f"补充局域网 fake-ip-filter (+{len(SHELLCRASH_LAN_FILTERS)})")
            else:
                e = entries[f_idx]
                existing = extract_list_values(e)
                existing_set = {x.lower() for x in existing}
                missing = [pat for pat, aliases in SHELLCRASH_LAN_FILTERS if not any(a.lower() in existing_set for a in aliases)]
                if missing:
                    if e["inlineVal"].startswith("[") and e["inlineVal"].endswith("]"):
                        e["inlineVal"] = ""
                        e["childLines"] = [f'    - "{x}"' for x in existing + missing]
                    else:
                        for m in missing:
                            e["childLines"].append(f'    - "{m}"')
                    changes.append(f"补全 fake-ip-filter (+{len(missing)})")

        def sort_key(item):
            try:
                return (0, DNS_KEY_ORDER.index(item["key"]))
            except ValueError:
                return (1, 0)

        entries.sort(key=sort_key)

        if detailed_comments:
            out.extend(["# ================== 下面开始写 dns 段（整段接管脚本默认 DNS） ==================", ""])
        out.append("dns:")
        for e in entries:
            if detailed_comments:
                k = e["key"]
                if k == "listen":
                    out.extend([
                        "",
                        f"  # 监听端口：必须与 ShellCrash 的 dns_port 一致（当前设为 {dns_port}），且用全网卡监听 :{dns_port}",
                        "  # （不能写 127.0.0.1，否则局域网和防火墙转发到 1053 的请求无法解析）",
                    ])
                elif k == "use-hosts":
                    out.append("")
                elif k == "enhanced-mode":
                    out.extend(["", "  # fake-ip 模式供 ShellCrash mix/redir 模式使用；显式指定 blacklist 防止后续默认值变更"])
                elif k == "default-nameserver":
                    out.extend(["", "  # 仅用于解析 DoH/DoT 服务器自身域名，须填纯 IP"])
                elif k == "direct-nameserver":
                    out.extend(["", "  # 直连域名解析用的国内 DNS"])
                elif k == "nameserver":
                    out.extend(["", "  # 机场私有加密 DNS（DoH/DoT），保持原始顺序"])
                elif k == "proxy-server-nameserver":
                    out.extend(["", f"  # 节点服务器域名解析 DNS（已同步指向本机 ShellCrash DNS 端口 {dns_port}）"])
                elif k == "fake-ip-filter":
                    out.extend(["", "  # 以下域名不走 fake-ip，直接返回真实 IP（机场节点/DoH 域名 + 局域网/对时/常用服务）"])
            out.extend(e["leadingComments"])
            header = f"  {e['key']}:"
            if e["inlineVal"] != "":
                header += f" {e['inlineVal']}"
            if e["comment"]:
                header += f" {e['comment']}"
            out.append(header)
            out.extend(e["childLines"])

        out.extend(trailing_comments)

        if cn_policy_comment and find_idx("nameserver-policy") == -1:
            out.extend([
                "",
                "  # -------------------------------------------------------------------",
                "  # 可选功能：让国内域名直接问国内 DNS，少绕一圈出国。",
                "  # 想用就把下面 3 行开头的 # 去掉（需内核存在 cn 规则集，mix/route 模式会自动生成）。",
                "  # -------------------------------------------------------------------",
                "  #respect-rules: true",
                "  #nameserver-policy:",
                '  #  "rule-set:cn": [119.28.28.28, 119.29.29.29, 223.5.5.5, 223.6.6.6]',
            ])

    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"
    return result, {
        "airport_hosts": airport_host_count,
        "total_hosts": len(merged_hosts),
        "changes": changes,
    }


def main():
    parser = argparse.ArgumentParser(description="从 Clash config.yaml 提取并生成 ShellCrash user.yaml")
    parser.add_argument("input", help="输入的 Clash.yaml / config.yaml 文件路径")
    parser.add_argument("-o", "--output", help="输出的 user.yaml 路径（默认与输入文件同目录下的 user.yaml）")
    parser.add_argument("--port", default="1053", help="ShellCrash 的 dns_port（默认 1053）")
    parser.add_argument("--custom-hosts", default=str(Path(__file__).resolve().parent / "custom_hosts.txt"), help="自定义固定 hosts 文件路径")
    parser.add_argument("--no-custom-hosts", action="store_true", help="不追加 custom_hosts.txt 中的本机固定 hosts")
    parser.add_argument("--no-base-hosts", action="store_true", help="不合并 ShellCrash 基础校时 hosts")
    parser.add_argument("--no-comments", action="store_true", help="不写入中文说明注释")
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.is_file():
        print(f"[错误] 找不到输入文件：{in_path}", file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output) if args.output else in_path.parent / "user.yaml"
    custom_entries = [] if args.no_custom_hosts else load_custom_hosts(Path(args.custom_hosts))

    raw_text = in_path.read_text(encoding="utf-8-sig")
    result, stats = convert_config(
        raw_text,
        dns_port=args.port,
        include_base_hosts=not args.no_base_hosts,
        custom_hosts_entries=custom_entries,
        detailed_comments=not args.no_comments,
    )

    out_path.write_text(result, encoding="utf-8", newline="\n")
    print(f"[完成] 已生成：{out_path}")
    print(f"  - 提取机场 hosts：{stats['airport_hosts']} 条（合并后合计 {stats['total_hosts']} 条）")
    for ch in stats["changes"]:
        print(f"  - 自动适配：{ch}")


if __name__ == "__main__":
    main()
