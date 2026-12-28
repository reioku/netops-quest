# P6 · 抓包分析器

## 目标

写一个 `pcap_analyze.py`，读取 pcap 文件，重组 TCP 流，提取 TLS ClientHello 的 SNI，输出 JSON。

## 必须实现

用法：`python pcap_analyze.py <pcap>`

输出 JSON：

```json
{"host": "video.cdn.lab", "records": 1, "bytes": 74}
```

技术要点：

- 链路类型是 RAW IP（101），没有以太网头
- 客户端流重组基准：ISN + 1（SYN 的 seq 是 ISN，第一个数据字节在 ISN+1）
- TLS record 头 5 字节，长度字段 2 字节；handshake 长度是 3 字节
- SNI 扩展偏移：`name_len` 在 `[3:5]`，host 从 `[5]` 起
- 解析后必须做字节守恒校验（剩余字节为 0）

## 交付物

- 分析器 + 500 字复盘：你踩过的字节级坑

## 验收

夹具在 `projects/06-pcap-analyzer/fixtures/sample.pcap`，把它复制到你的项目里：

```bash
mkdir -p fixtures
cp ../../projects/06-pcap-analyzer/fixtures/sample.pcap fixtures/
python scripts/accept_project.py projects/06-pcap-analyzer --workspace ./my-analyzer
```

## 加分项

- 支持多条流、跨段握手
- 输出 JA3 摘要
- 给解析器配一个合成 pcap 生成器做自测

## 对应关卡

24（修好抓包解析器）

> 注：部分内容可能由AI生成
