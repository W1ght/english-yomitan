# 音频库清理（2026-12-14 对 english_audio_us_uk.db 做过一遍）

按顺序跑，路径写死为 `D:/smb/english_audio_us_uk.db`：

1. `audit2.py`：结构审查，包括来源统计、孤立条目、重复、词头异常。
2. `fix_text.py`：修 OALD 粘连词头（`thea·bove` → `the above`）、剑桥 `Googl|e`；给弯引号、™、昵称引号的词头补普通写法。
3. `fix_num.py`：给 `essay(1)`、`?savour(1)`、`AAA, the`、`outward(s)` 这类词头补可查到的写法。
4. `fullscan.py`：把每个音频都解码一遍，记下静音、过短、超过 12 秒的文件，写入 `fullscan.tsv`。
5. `del_bad.py`：删除峰值 < 500、短于 0.1 秒、长度 ≥ 12 秒的音频（多为五合一里混入的例句录音），以及引用它们的条目。
