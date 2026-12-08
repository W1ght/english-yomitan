# English Yomitan 词典包

给中文母语者学英语用的 Yomitan 词典：词频、学习分级、IPA 读音，以及两本开源释义词典的整理版。[Yomitan](https://github.com/yomidevs/yomitan) 和 [Fushi](https://fushi.moe/zh-cn/) 都能直接导入。

**下载：[Releases](../../releases/latest)**，导入要用的 zip 即可，不用解压。

## 词典一览

### 释义

| 文件 | 词典 | 条目 | 说明 |
| --- | --- | --- | --- |
| `ecdict-en-zh.zip` | ECDICT 简明英汉 | 78 万 | 来自 [ECDICT](https://github.com/skywind3000/ECDICT)：有音标、分词性的中文释义和词形变化；柯林斯星级、牛津 3000、中考～GRE 考试范围做成标签。人名、地名、缩写这类没有英文释义的条目只在原样输入时命中，查 taken 时不会冒出 tak（泰国城市） |
| `wty-en-zh-cleaned.zip` | wty-en-zh | 12.6 万 | 维基词典英汉（[wiktionary-to-yomitan](https://github.com/yomidevs/wiktionary-to-yomitan)）**清理版**，见下文「wty 清理了什么」 |
| `wty-en-en-cleaned.zip` | wty-en-en | 158 万 | 维基词典英英**清理版**，同上 |

### 词频

数字是**排名，越小越常见**。所有词频表都补了弯撇号（’）写法，并尽量还原了 can't、I'm 这类缩约形。

| 文件 | 显示名 | 语料 | 适合看 |
| --- | --- | --- | --- |
| `freq-wordfreq.zip` | wordfreq | [wordfreq 3.1](https://github.com/rspeer/wordfreq)：维基、Reddit、Twitter、新闻、字幕、图书等多源合成 | **综合常用度，只留一本就选它** |
| `freq-opensubtitles2018.zip` | OpenSubtitles2018 | 影视字幕，约 7.5 亿词（[FrequencyWords](https://github.com/hermitdave/FrequencyWords)） | 口语 |
| `freq-subtlexuk.zip` | SUBTLEXuk | 英剧字幕 | 英式口语 |
| `freq-subtlexus.zip` | SUBTLEXus | 美剧字幕（Ken 原版，未修改） | 美式口语 |
| `freq-bnc.zip` | BNC | 英国国家语料库，1 亿词，含 in spite of 这类多词单位（[Kilgarriff 词表](https://www.kilgarriff.co.uk/bnc-readme.html)） | 英式书面 |
| `freq-google-books.zip` | Ngram | Google 图书 | 书面 |
| `freq-google-web.zip` | Web | Google 网页语料（⅓ Million Most Frequent English Words on the Web） | 网络 |
| `freq-brown.zip` | Brown | Brown 语料库（1961 年美国文本，100 万词） | 体量小、偏旧，只作参考 |
| `freq-phrases.zip` | Ngram 短语 | 8.7 万个习语、固定搭配、短语动词在 Google 图书里的频率，换算成和 Ngram 单词词频同一标尺的「≈排名」 | 短语（只在查到短语时出现） |

SUBTLEXuk、Brown、Ngram、Web 四本原版来自 Ken（Yomitan 社区流传的版本），这里是修正版：删掉被 Excel 转成日期的词、截断的残片和只在该表出现的噪声词，补上缩约形。每本具体改了什么写在词典简介里。

### 学习分级与读音

| 文件 | 显示名 | 说明 |
| --- | --- | --- |
| `level-exam.zip` | 考试分级 | 该词属于哪些考试词表：中考、高考、四级、六级、考研、雅思、托福、GRE（数据来自 ECDICT）。按最低一级排序，显示全部 |
| `level-ngsl.zip` | NGSL 分级 | [NGSL](https://www.newgeneralservicelist.com/) 核心约 2800 词（覆盖一般文本约 92%）及学术（NAWL）、托业（TSL）、商务（BSL）词表；屈折形标出原形 |
| `ipa-en.zip` | 英语 IPA 读音 | 英音约 6.5 万词、美音约 12.6 万词（[ipa-dict](https://github.com/open-dict-data/ipa-dict)，美音源自 CMUdict），英美读音不同时都列出 |

## 推荐组合

词频不用全装，各取一本就够：

- **综合：** wordfreq
- **口语：** OpenSubtitles2018
- **书面：** BNC（英式）或 Google 图书
- **学习等级：** 考试分级
- **短语：** Ngram 短语

释义按「英英学习型词典 → ECDICT / wty-en-zh → wty-en-en」排列：wty-en-en 收词最全但释义最啰嗦，放最后兜底。

Fushi 里可以给词典改中文显示名（如「综合」「口语」「书面」），再建一个英语专用配置，把日语词典全部隐藏，并把「扫描窗口长度」调到 32。默认的 16 个字符查不全 `looked forward to` 这类长短语。

## wty 清理了什么

维基词典里有大量「A 是 B 的某种形式」的跳转条目。Yomitan 和 Fushi 去变形命中 A 之后会顺着跳到 B，于是查常见词会冒出一堆不相干的结果（running → rin，better → bettor / we'll，lying → light year）。清理版删掉了这几类跳转：

- 标成古旧、拼错、网络用语、方言、罕见、非标准的；
- 跳转目标比源词罕见得多的（按 wordfreq 判断）；
- 数据错误，如把 we'll 当成 better 的比较级；
- 单个常用词跳到包含它的长短语的（go → go jump in the lake）；
- 2～3 个字母的缩写跳到全称、而该词本身已有释义的（ly → light year）。

另外，约 1.4 万个极生僻的 2～5 字母词（runn、lowp、crin 等）改成只在原样输入时命中，不会被常见词变形后撞上。正常的屈折形（went → go、children → child、mice → mouse）都保留。

## 不在这里的词典

下面这些是商业词典，版权不允许再分发，这里不提供，只列出来源：

- 牛津高阶 OALD 10：[OALD10-Yomitan-Converter](https://github.com/shoujocyber/OALD10-Yomitan-Converter)
- 朗文 LDOCE5++：[LDOCE5pp-EnCn-for-Yomitan](https://github.com/zitons/LDOCE5pp-EnCn-for-Yomitan)
- 柯林斯 COBUILD、Collins English Dictionary、Oxford Collocations Dictionary、COCA 词频：见 [MarvNC/yomitan-dictionaries](https://github.com/MarvNC/yomitan-dictionaries#english-english)
- 英和类（ライトハウス、新英和、オックスフォード英語類語辞典）：正版见[物书堂](https://www.monokakido.jp/ja/dictionaries/)

学英语用的词典怎么选，见[英语沉浸学习指南 · 辞典与语料库](https://w1ght.github.io/immersion-english/)。

## 自己重新构建

脚本在 `scripts/`，需要 Python 3.10+，并安装 `pip install wordfreq lemminflect`。

| 脚本 | 作用 |
| --- | --- |
| `build.py <词典目录> <下载目录> <输出目录>` | 修正 Ken 的四本词频，并生成 OpenSubtitles2018、BNC、wordfreq 词频 |
| `fix2.py <词典目录> <输出目录>` | 第二轮修正：缩约形、尾部噪声 |
| `phrases.py <词典目录> <输出目录> <cache.jsonl>` | 用 Google Ngram 生成短语词频（需要 OALD10 提供短语词头，联网查询，有缓存） |
| `redirect_keys.py <短语词频.zip> <释义词典.zip>...` | 给短语词频补上释义词典的跳转目标写法 |
| `apos_twins.py <zip>...` | 给词频表补弯撇号写法 |
| `build_extra.py <下载目录> <输出目录>` | 生成 ECDICT、考试分级、NGSL 分级、IPA 读音 |
| `clean_wty.py <in.zip> <out.zip>` | 清理 wty-en-en / wty-en-zh |
| `optimize.py`、`fix_heads.py`、`headparse.py` | 给已有的释义词典补词性 rules、修词头（OALD、LDOCE、COBUILD、ライトハウス、新英和等，需自备词典） |

下载目录要放的原始数据：ECDICT 的 `ecdict.csv`，ipa-dict 的 `en_UK.txt` / `en_US.txt`，NGSL 系列 csv，FrequencyWords 的 `en_full.txt`，BNC 的 `all.num.gz`，wty 的原版 zip。

## 许可

- 脚本：MIT（见 `LICENSE`）。
- 词典数据沿用各自来源的许可：
  - ECDICT、考试分级、IPA 读音：MIT；
  - wordfreq、OpenSubtitles2018（FrequencyWords）、NGSL 分级：CC BY-SA 4.0；
  - wty 清理版：维基词典内容，CC BY-SA 4.0；
  - Google 图书 Ngram 相关：CC BY 3.0；
  - BNC 词表、Ken 的四本修正版：沿用原作者的分发方式。

如果你是某份数据的权利人、不希望在这里分发，请开 issue，会尽快移除。
