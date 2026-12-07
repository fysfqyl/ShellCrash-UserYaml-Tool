# ShellCrash `user.yaml` 提取与适配工具

专为使用**私有 DNS / 自定义 DoH / 自定义 hosts** 的机场设计，快速从完整 `Clash.yaml` / `config.yaml` 中提取 `hosts` 与 `dns` 段，并按 [ShellCrash](https://github.com/juewuy/ShellCrash) 路由器环境自动完成覆写适配，生成可直接放入 `$CRASHDIR/yamls/user.yaml` 的配置文件。

---

## 包含文件

| 文件 | 说明 |
| :--- | :--- |
| `ShellCrash-UserYaml-Tool.html` | **离线单文件网页版（推荐）**：零依赖、不联网也能用，双击任意浏览器打开即可拖拽/粘贴转换，自动记忆自定义设置与固定 hosts |
| `拖拽config.yaml到此生成user.yaml.bat` | **Windows 一键拖拽版**：直接把 `config.yaml` 拖到 `.bat` 图标上，自动在同目录生成 `user.yaml` |
| `convert.py` | **零依赖 Python 3 命令行版**：适合终端/脚本批量转换 |
| `custom_hosts.txt` | `convert.py` 使用的本机固定 hosts 列表（默认预置中兴/努比亚遥测屏蔽列表，换设备可直接编辑或清空） |

---

## 快速使用

### 方式一：双击离线网页版（最省心）
1. 双击打开 `ShellCrash-UserYaml-Tool.html`。
2. 把机场的 `config.yaml` 拖入左侧框（支持 10 万行以上的超大订阅文件，秒级解析不卡顿）。
3. 点击右侧 **复制内容** 或 **下载 user.yaml**。

### 方式二：Windows 拖拽一键生成
1. 将机场 `config.yaml` 直接拖到 `拖拽config.yaml到此生成user.yaml.bat` 上。
2. 会在 `config.yaml` 所在目录直接生成 `user.yaml`。

### 方式三：命令行运行
```bash
# 默认生成到同目录 user.yaml（dns_port 默认 1053）
python convert.py config.yaml

# 指定输出路径与自定义 ShellCrash dns_port
python convert.py config.yaml -o user.yaml --port 1053

# 不追加 custom_hosts.txt 中的本机固定 hosts
python convert.py config.yaml --no-custom-hosts
```

---

## 自动执行的 ShellCrash 适配规则

1. **只保留 `hosts` 与 `dns`**，自动剔除 `port` / `socks-port` / `proxies` / `proxy-groups` / `rules` 等无关段。
2. **开启 `use-system-hosts: true` 与 `dns.use-hosts: true`**，确保机场 CNAME/私有 DNS 静态映射与设备 `/etc/hosts` 同时生效。
3. **合并 `hosts`**：机场原 `hosts` 置顶 + ShellCrash 校时基础 hosts + 本机固定 hosts（自动去重）。
4. **双端口联动改写**：
   - 将 `dns.listen`（如 `127.0.0.1:7874` / `127.0.0.1:53`）改为全网卡监听 **`:1053`**。
   - 同步将 `proxy-server-nameserver` 中的本地回环端口（如 `udp://127.0.0.1:7874`）改写为 **`udp://127.0.0.1:1053`**。
5. **显式加固 fake-ip**：自动补充 `fake-ip-filter-mode: blacklist`，保留或补充 `fake-ip-range: 198.18.0.1/15`，完整保留机场私有 `nameserver`、`default-nameserver`、`direct-nameserver` 和 `fake-ip-filter`。
6. **统一标准 LF 换行**，并附带可选注释化的 `rule-set:cn` 国内分流片段。

---

## 部署到 ShellCrash

将生成的 `user.yaml` 上传到路由器 ShellCrash 目录的 `yamls/user.yaml`（常见路径为 `/etc/ShellCrash/yamls/user.yaml` 或 `/data/ShellCrash/yamls/user.yaml`），然后 SSH 执行 `crash` 重启服务即可生效。
