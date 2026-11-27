# 专项口径首轮建网

本包实现国家无向投影，包含两份 20 字段的样例 CSV、国家别名表、可执行脚本及已生成的结果。

## 复现

在本目录执行。已验证 Python 3.12.14 和 NetworkX 3.6.1。

```sh
python -m pip install -r requirements.txt
python scripts/build_network.py --input data/synthetic-20.csv --countries data/sample-countries.csv --weights data/synthetic-weights.csv --output output/synthetic
python scripts/build_network.py --input data/real-20.csv --countries data/sample-countries.csv --output output/real
```

各结果目录含节点表、三套权重边表、无向 GEXF（默认边权为 count）和《网络结构指标》。其中指标报告第 2 节含结构指标，第 2.2 节含三套边权对照。

## 样例与正式数据

- `synthetic-20.csv` 是 5 国 20 条自造记录，用来测试同作品同年重复记录、跨年拆分、孤立点和三套不同边权。
- `real-20.csv` 从上传的真实样例工作簿直接转换，保留原始空字段。用它验证建网公式，尚未经过数据组的正式导入和体检。
- `sample-countries.csv` 仅覆盖样例中的国家及示例别名。正式运行时应用数据组确认的 BRI 名单和国名映射替换此文件，保持 `alias,country` 两列。
- 正式输入用数据组体检交接后的 20 字段 CSV。若有核实过的作品显著度，传入 `--weights` 指定 `work_title,salience` 文件，显著度范围 1–5。未提供的作品按 1.0 处理。
- 真实样例的最大分量占 63.64%，低于专项验收线 80%。保留孤立点并按作品名与年份分组，埃及与尼泊尔的《山海情》记录跨年，二者在投影中各自孤立。

## 函数清单

| 函数 | 用途 |
|---|---|
| `read_csv` | 检查字段并读取 CSV |
| `project` | 筛选输入，归一化国家，保留孤立点，生成无向边及 count、frac、sal |
| `summarize` | 查找连通分量，计算路径、接近中心性、聚类、模块度及社区数 |
| `export` | 计算度排名和密度，保存节点表、边表、GEXF 和指标报告 |
